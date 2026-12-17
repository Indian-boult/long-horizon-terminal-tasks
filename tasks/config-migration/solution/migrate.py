#!/usr/bin/env python3
"""Migrate legacy svcconf INI service files to schema-version-2 YAML.

Reference solution for tasks/config-migration. Written from /app/docs only.

Pipeline per service file:
  1. tokenize: read every file reachable through %include / %include? into a
     flat list of statements (assign, %unset, %environment), in expansion order;
  2. normalize: apply section and key renames of deprecated names (chained);
  3. evaluate: for each deployment context build the effective statement list
     (base, then the override statements of every environment in the
     inheritance chain, oldest ancestor first), fold `=` / `+=` / %unset into
     per-key values, expand ${...} lazily, convert types;
  4. emit: defaults = base context, environments = the part of each context
     that differs from the base (null for a key the environment lost), dumped
     with a SafeDumper.

Usage: migrate.py <legacy dir> <output dir>
"""

import math
import os
import re
import sys
from fractions import Fraction

import yaml

ENVS = ["development", "staging", "production"]

STRING, INT, BOOL, DURATION, SIZE, LIST = "string", "int", "bool", "duration", "size", "list"
ENUMS = {
    ("service", "tier"): {"critical", "standard", "batch"},
    ("cache", "backend"): {"memory", "redis", "none"},
    ("logging", "level"): {"debug", "info", "warn", "error"},
    ("logging", "format"): {"text", "json"},
}
TYPES = {
    "service": dict(name=STRING, owner=STRING, host=STRING, region=STRING, tier="enum",
                    tags=LIST, description=STRING, version=STRING,
                    maintenance_window=STRING, created=STRING),
    "http": dict(port=INT, bind=STRING, public_url=STRING, request_timeout=DURATION,
                 idle_timeout=DURATION, keep_alive=BOOL, max_body=SIZE,
                 allowed_origins=LIST, tls=BOOL),
    "database": dict(host=STRING, port=INT, user=STRING, url=STRING, pool_size=INT,
                     connect_timeout=DURATION, read_only=BOOL),
    "cache": dict(backend="enum", max_size=SIZE, ttl=DURATION, servers=LIST),
    "logging": dict(level="enum", format="enum", destinations=LIST, rotate_size=SIZE,
                    retention=DURATION),
    "limits": dict(max_connections=INT, rate=INT, burst=INT, queue_depth=INT),
    "upstream": dict(url=STRING, timeout=DURATION, retries=INT, weight=INT, hosts=LIST),
}

TRUE_WORDS = {"true", "yes", "on", "1"}
FALSE_WORDS = {"false", "no", "off", "0"}


def type_of(section, key):
    if section == "features":
        return BOOL
    return TYPES[section][key]


# ------------------------------------------------------------------ deprecations

def rename(section, key, value_kind, value):
    """Map a deprecated (section, key) to its replacement; may rewrite the value.

    value_kind "unset" means there is no value (an %unset directive or a reference).
    """
    if section == "db":
        section = "database"
    if section == "logging" and key == "debug":
        return rename(section, "verbose", value_kind, value)
    if section == "http" and key == "timeout":
        return section, "request_timeout", value_kind, value + "s"
    if section == "http" and key == "keepalive":
        return section, "keep_alive", value_kind, value
    if section == "database" and key == "pool":
        return section, "pool_size", value_kind, value
    if section == "cache" and key == "size_mb":
        return section, "max_size", value_kind, value + "MiB"
    if section == "logging" and key == "verbose":
        if value_kind == "unset":
            return section, "level", value_kind, value
        flag = value.lower()
        if flag in TRUE_WORDS:
            return section, "level", value_kind, "debug"
        if flag in FALSE_WORDS:
            return section, "level", value_kind, "info"
        raise ValueError("verbose must be a bool: %r" % value)
    if section == "service" and key == "team":
        return section, "owner", value_kind, value
    return section, key, value_kind, value


def canonical_ref(section, key):
    section, key, _, _ = rename(section, key, "unset", "")
    return section, key


# ------------------------------------------------------------------ tokenizer

def read_logical_lines(path):
    data = open(path, "rb").read().decode("utf-8")
    data = data.lstrip("﻿") if data[:1] == "﻿" else data
    raw_lines = re.split(r"\r?\n", data)
    lines, pending = [], None
    for raw in raw_lines:
        if pending is not None:
            raw = pending + raw.lstrip(" \t")
            pending = None
        trimmed = raw.rstrip(" \t")
        if trimmed.endswith("\\"):
            pending = trimmed[:-1]
            continue
        lines.append(raw.strip(" \t"))
    if pending is not None:
        lines.append(pending.strip(" \t"))
    return lines


def cut_comment(text):
    """Drop an inline comment: # or ; preceded by a blank (outside quotes)."""
    m = re.search(r"[ \t][#;]", text)
    return (text[:m.start()] if m else text).rstrip(" \t")


def read_value(after_operator):
    """Return ('interp', text) or ('literal', text)."""
    body = after_operator.lstrip(" \t")
    if body[:1] == '"':
        out, i = [], 1
        escapes = {'"': '"', "\\": "\\", "n": "\n", "t": "\t"}
        while body[i] != '"':
            if body[i] == "\\":
                nxt = body[i + 1]
                out.append(escapes.get(nxt, "\\" + nxt))
                i += 2
            else:
                out.append(body[i])
                i += 1
        tail = body[i + 1:].strip(" \t")
        assert tail == "" or tail[0] in "#;", "junk after quoted value: %r" % body
        return "interp", "".join(out)
    if body[:1] == "'":
        close = body.index("'", 1)
        tail = body[close + 1:].strip(" \t")
        assert tail == "" or tail[0] in "#;", "junk after quoted value: %r" % body
        return "literal", body[1:close]
    return "interp", cut_comment(after_operator).strip(" \t")


HEADER = re.compile(r'\[\s*(\w+)(?:\s+"([\w-]+)")?(?:@(\w+))?\s*\]')
STATEMENT = re.compile(r"(\w+)\s*(\+=|=)(.*)")
UNSET = re.compile(r"%unset[ \t]+(\w+)()()")   # same groups as STATEMENT; operator "" = unset
INHERITS = re.compile(r"%environment[ \t]+(\w+)[ \t]+inherits[ \t]+(\w+)")


def tokenize(path, active=()):
    """Yield statements dicts in expansion order."""
    here = os.path.abspath(path)
    if here in active:
        raise ValueError("include cycle: %s" % path)
    current = None
    for line in read_logical_lines(path):
        if line == "" or line[0] in "#;":
            continue
        if line.startswith("%include") and line[8:9] in (" ", "\t"):
            target = cut_comment(line[9:]).strip(" \t")
            yield from tokenize(os.path.join(os.path.dirname(path), target), active + (here,))
            continue
        if line.startswith("%include?") and line[9:10] in (" ", "\t"):
            target = os.path.join(os.path.dirname(path), cut_comment(line[10:]).strip(" \t"))
            if os.path.exists(target):
                yield from tokenize(target, active + (here,))
            continue
        if line.startswith("%environment"):
            m = INHERITS.fullmatch(cut_comment(line))
            if not m:
                raise ValueError("bad %%environment line %r in %s" % (line, path))
            child, parent = m.group(1).lower(), m.group(2).lower()
            if child not in ENVS or parent not in ENVS or child == parent:
                raise ValueError("bad inheritance %r" % line)
            yield {"section": None, "upstream": None, "env": child, "key": None,
                   "op": "inherits", "kind": None, "text": parent}
            continue
        if line[0] == "[":
            m = HEADER.fullmatch(cut_comment(line))
            if not m:
                raise ValueError("bad header %r in %s" % (line, path))
            env = m.group(3).lower() if m.group(3) else None
            if env is not None and env not in ENVS:
                raise ValueError("bad environment in %r" % line)
            current = (m.group(1).lower(), m.group(2), env)
            continue
        m = STATEMENT.fullmatch(line) or UNSET.fullmatch(cut_comment(line))
        if not m or current is None:
            raise ValueError("bad statement %r in %s" % (line, path))
        kind, text = read_value(m.group(3)) if m.group(2) else ("unset", "")
        section, upstream, env = current
        section, key, kind, text = rename(section, m.group(1).lower(), kind, text)
        if section != "features" and section not in TYPES:
            raise ValueError("unknown section %r" % section)
        if section != "features" and key not in TYPES[section]:
            raise ValueError("unknown key %s.%s" % (section, key))
        yield {"section": section, "upstream": upstream, "env": env, "key": key,
               "op": m.group(2), "kind": kind, "text": text}


# ------------------------------------------------------------------ evaluation

def to_ms(text):
    if text.isdigit():
        return int(text) * 1000
    unit_ms = {"ms": 1, "s": 1000, "m": 60_000, "h": 3_600_000, "d": 86_400_000}
    parts = re.findall(r"(\d+(?:\.\d+)?)(ms|s|m|h|d)", text)
    if not parts or "".join(n + u for n, u in parts) != text:
        raise ValueError("bad duration %r" % text)
    total = sum(Fraction(n) * unit_ms[u] for n, u in parts)
    return math.floor(total)          # exact rational, rounded down once


def to_bytes(text):
    m = re.fullmatch(r"(\d+(?:\.\d+)?)[ \t]*(B|KB|MB|GB|KiB|MiB|GiB)?", text)
    if not m:
        raise ValueError("bad size %r" % text)
    mult = {None: 1, "B": 1, "KB": 1000, "MB": 1000**2, "GB": 1000**3,
            "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3}[m.group(2)]
    total = Fraction(m.group(1)) * mult
    return math.floor(total)


def typed(section, key, text):
    t = type_of(section, key)
    if t == STRING:
        return text
    if t == INT:
        if not re.fullmatch(r"[+-]?\d+(_\d+)*", text):
            raise ValueError("bad int %r" % text)
        return int(text.replace("_", ""))
    if t == BOOL:
        low = text.lower()
        if low in TRUE_WORDS:
            return True
        if low in FALSE_WORDS:
            return False
        raise ValueError("bad bool %r" % text)
    if t == "enum":
        low = text.lower()
        if low not in ENUMS[(section, key)]:
            raise ValueError("bad enum %r" % text)
        return low
    if t == DURATION:
        return to_ms(text)
    if t == SIZE:
        return to_bytes(text)
    raise ValueError(t)


def lineage(statements, env):
    """[oldest ancestor, ..., env] from the %environment declarations."""
    parent_of = {}
    for s in statements:
        if s["op"] == "inherits" and parent_of.setdefault(s["env"], s["text"]) != s["text"]:
            raise ValueError("environment %s has two parents" % s["env"])
    line = []
    while env is not None:
        if env in line:
            raise ValueError("inheritance cycle at %s" % env)
        line.insert(0, env)
        env = parent_of.get(env)
    return line


class Context:
    def __init__(self, statements, env):
        entries = [s for s in statements if s["op"] != "inherits"]
        chosen = [s for s in entries if s["env"] is None]
        for ancestor in lineage(statements, env):
            chosen += [s for s in entries if s["env"] == ancestor]
        self.values = {}      # (section, upstream, key) -> [(kind, text), ...]
        for s in chosen:
            ident = (s["section"], s["upstream"], s["key"])
            if s["op"] == "+=":
                if type_of(s["section"], s["key"]) != LIST:
                    raise ValueError("+= on scalar %s" % (ident,))
                self.values.setdefault(ident, []).append((s["kind"], s["text"]))
            elif s["op"] == "":
                self.values.pop(ident, None)      # %unset
            else:
                self.values[ident] = [(s["kind"], s["text"])]
        self.done = {}
        self.busy = set()

    def expand(self, kind, text):
        if kind == "literal":
            return text
        pieces = re.split(r"(\$\$|\$\{[^}]*\})", text)
        out = []
        for piece in pieces:
            if piece == "$$":
                out.append("$")
            elif piece.startswith("${") and piece.endswith("}"):
                ref, has_default, default = piece[2:-1].partition(":-")
                section, _, key = ref.partition(".")
                value = self.lookup(section.lower(), key.lower(),
                                    default if has_default else None)
                out.append(value)
            else:
                out.append(piece)
        return "".join(out)

    def lookup(self, section, key, default=None):
        section, key = canonical_ref(section, key)
        ident = (section, None, key)
        if section == "upstream" or type_of(section, key) == LIST:
            raise ValueError("cannot reference %s.%s" % (section, key))
        if ident not in self.values:
            if default is not None:
                return default
            raise ValueError("unresolved reference ${%s.%s}" % (section, key))
        result = self.text_of(ident)
        if result == "" and default is not None:
            return default
        return result

    def text_of(self, ident):
        section, _, key = ident
        if ident in self.done:
            return self.done[ident]
        if type_of(section, key) == LIST:
            raise ValueError("reference to a list: %s.%s" % (section, key))
        if ident in self.busy:
            raise ValueError("reference cycle at %s.%s" % (section, key))
        self.busy.add(ident)
        kind, text = self.values[ident][-1]
        result = self.expand(kind, text)
        self.busy.discard(ident)
        self.done[ident] = result
        return result

    def tree(self):
        out = {}
        for (section, upstream, key), chunks in self.values.items():
            t = type_of(section, key)
            if t == LIST:
                value = []
                for kind, text in chunks:
                    value.extend(x.strip(" \t") for x in self.expand(kind, text).split(","))
                value = [x for x in value if x]
            else:
                kind, text = chunks[-1]
                if upstream is None:
                    text = self.lookup(section, key)
                else:
                    text = self.expand(kind, text)
                value = typed(section, key, text)
            name = key + {DURATION: "_ms", SIZE: "_bytes"}.get(t, "")
            if upstream is not None:
                out.setdefault("upstreams", {}).setdefault(upstream, {})[name] = value
            else:
                out.setdefault(section, {})[name] = value
        return out


# ------------------------------------------------------------------ YAML

def difference(base, other):
    """Smallest mapping d with deep_merge(base, d) == other (None deletes a key)."""
    diff = {}
    for key, value in other.items():
        if key not in base:
            diff[key] = value
        elif isinstance(value, dict) and isinstance(base[key], dict):
            sub = difference(base[key], value)
            if sub:
                diff[key] = sub
        elif value != base[key] or type(value) is not type(base[key]):
            diff[key] = value
    for key in base:
        if key not in other:
            diff[key] = None
    return diff


SECTION_ORDER = ["service", "http", "database", "cache", "logging", "limits", "upstreams",
                 "features"]


def ordered(tree):
    return {k: tree[k] for k in SECTION_ORDER if k in tree}


def migrate_file(path):
    statements = list(tokenize(path))
    base = Context(statements, None).tree()
    doc = {
        "schema_version": 2,
        "service": os.path.splitext(os.path.basename(path))[0],
        "defaults": ordered(base),
        "environments": {},
    }
    for env in ENVS:
        doc["environments"][env] = ordered(difference(base, Context(statements, env).tree()))
    return doc


class Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True


def main():
    src, dst = sys.argv[1], sys.argv[2]
    os.makedirs(dst, exist_ok=True)
    services = os.path.join(src, "services")
    for fn in sorted(os.listdir(services)):
        if not fn.endswith(".ini"):
            continue
        doc = migrate_file(os.path.join(services, fn))
        text = yaml.dump(doc, Dumper=Dumper, sort_keys=False, allow_unicode=True,
                         default_flow_style=False, width=1000)
        with open(os.path.join(dst, fn[:-4] + ".yaml"), "w", encoding="utf-8") as fh:
            fh.write("# Migrated from legacy/services/%s\n" % fn)
            fh.write(text)
    print("migrated %d services" % len([f for f in os.listdir(dst) if f.endswith(".yaml")]))


if __name__ == "__main__":
    main()
