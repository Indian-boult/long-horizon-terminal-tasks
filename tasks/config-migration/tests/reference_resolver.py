"""Reference resolver for the legacy svcconf INI dialect (hidden from the agent).

Implements /app/docs/legacy-format.md and key-catalog.md literally (v2 rules:
optional includes, %unset, %environment inheritance, ${a.b:-default}, $$,
exact decimal durations and sizes rounded down, chained deprecated names). The verifier
uses it to compute, from a pristine copy of the legacy tree, the typed
configuration of every service in the base context and in each environment.
It shares no code with the reference solution in solution/.

resolve_service(path) -> {"base": cfg, "development": cfg, "staging": cfg,
                          "production": cfg}
where cfg is a nested dict shaped like the YAML `defaults` block.
"""

from decimal import ROUND_FLOOR, Decimal, localcontext
import os
import re

ENVIRONMENTS = ("development", "staging", "production")

# section -> key -> type ; enums carry their allowed values
CATALOG = {
    "service": {"name": "string", "owner": "string", "host": "string", "region": "string",
                "tier": ("enum", ("critical", "standard", "batch")), "tags": "list",
                "description": "string", "version": "string",
                "maintenance_window": "string", "created": "string"},
    "http": {"port": "int", "bind": "string", "public_url": "string",
             "request_timeout": "duration", "idle_timeout": "duration", "keep_alive": "bool",
             "max_body": "size", "allowed_origins": "list", "tls": "bool"},
    "database": {"host": "string", "port": "int", "user": "string", "url": "string",
                 "pool_size": "int", "connect_timeout": "duration", "read_only": "bool"},
    "cache": {"backend": ("enum", ("memory", "redis", "none")), "max_size": "size",
              "ttl": "duration", "servers": "list"},
    "logging": {"level": ("enum", ("debug", "info", "warn", "error")),
                "format": ("enum", ("text", "json")), "destinations": "list",
                "rotate_size": "size", "retention": "duration"},
    "limits": {"max_connections": "int", "rate": "int", "burst": "int", "queue_depth": "int"},
    "upstream": {"url": "string", "timeout": "duration", "retries": "int", "weight": "int",
                 "hosts": "list"},
    "features": None,  # any key, bool
}

SECTION_RENAMES = {"db": "database"}
# (section, old key) -> (new key, value transform)
KEY_RENAMES = {
    ("http", "timeout"): ("request_timeout", lambda v: v + "s"),
    ("http", "keepalive"): ("keep_alive", lambda v: v),
    ("database", "pool"): ("pool_size", lambda v: v),
    ("cache", "size_mb"): ("max_size", lambda v: v + "MiB"),
    ("logging", "verbose"): ("level", lambda v: "debug" if parse_bool(v) else "info"),
    ("logging", "debug"): ("verbose", lambda v: v),
    ("service", "team"): ("owner", lambda v: v),
}


def current_name(section, key, text=None):
    """Follow rename rules until the name is current (renames can chain).

    Returns (key, text); text is None for %unset and references, which carry no value.
    """
    while (section, key) in KEY_RENAMES:
        key, transform = KEY_RENAMES[(section, key)]
        if text is not None:
            text = transform(text)
    return key, text


class LegacyError(Exception):
    pass


# ---------------------------------------------------------------- reading

def logical_lines(path):
    with open(path, "rb") as fh:
        text = fh.read().decode("utf-8")
    if text.startswith("﻿"):
        text = text[1:]
    physical = text.split("\n")
    physical = [ln[:-1] if ln.endswith("\r") else ln for ln in physical]
    out = []
    i = 0
    while i < len(physical):
        line = physical[i]
        i += 1
        while line.rstrip(" \t").endswith("\\") and i < len(physical):
            line = line.rstrip(" \t")[:-1] + physical[i].lstrip(" \t")
            i += 1
        out.append(line.strip(" \t"))
    return out


def strip_inline_comment(text):
    """Remove an inline comment from unquoted text (a # or ; preceded by blank)."""
    for idx, ch in enumerate(text):
        if ch in "#;" and idx > 0 and text[idx - 1] in " \t":
            return text[:idx].rstrip(" \t")
    return text.rstrip(" \t")


HEADER_RE = re.compile(
    r'^\[[ \t]*([A-Za-z0-9_]+)(?:[ \t]+"([A-Za-z0-9_-]+)")?(?:@([A-Za-z]+))?[ \t]*\]$')
ASSIGN_RE = re.compile(r'^([A-Za-z0-9_]+)[ \t]*(\+?=)(.*)$')
INCLUDE_RE = re.compile(r'^%include(\??)([ \t].*)$')
UNSET_RE = re.compile(r'^%unset[ \t]+([A-Za-z0-9_]+)$')
INHERIT_RE = re.compile(r'^%environment[ \t]+([A-Za-z]+)[ \t]+inherits[ \t]+([A-Za-z]+)$')


def parse_value(after_op):
    """Return (kind, text): kind 'template' (interpolated later) or 'literal'.

    `after_op` is the line text after `=` or `+=`, leading blanks included, so
    that a `#` right after the blank following the operator is a comment.
    """
    raw = after_op.strip(" \t")
    if raw.startswith('"'):
        buf = []
        i = 1
        while True:
            if i >= len(raw):
                raise LegacyError("unterminated double quote: %r" % raw)
            ch = raw[i]
            if ch == "\\" and i + 1 < len(raw):
                nxt = raw[i + 1]
                buf.append({'"': '"', "\\": "\\", "n": "\n", "t": "\t"}.get(nxt, "\\" + nxt))
                i += 2
                continue
            if ch == '"':
                break
            buf.append(ch)
            i += 1
        rest = raw[i + 1:].strip(" \t")
        if rest and rest[0] not in "#;":
            raise LegacyError("text after closing quote: %r" % raw)
        return "template", "".join(buf)
    if raw.startswith("'"):
        end = raw.find("'", 1)
        if end < 0:
            raise LegacyError("unterminated single quote: %r" % raw)
        rest = raw[end + 1:].strip(" \t")
        if rest and rest[0] not in "#;":
            raise LegacyError("text after closing quote: %r" % raw)
        return "literal", raw[1:end]
    return "template", strip_inline_comment(after_op).strip(" \t")


def collect(path, state, stack=()):
    """Add the entries of `path` (includes expanded) to state["records"] and its
    %environment declarations to state["parents"]."""
    real = os.path.realpath(path)
    if real in stack:
        raise LegacyError("include cycle at %s" % path)
    stack = stack + (real,)
    records = state["records"]
    section = None  # (name, upstream, env)
    for line in logical_lines(path):
        if not line or line[0] in "#;":
            continue
        if line.startswith("%"):
            m = INCLUDE_RE.match(line)
            if m:
                target = strip_inline_comment(m.group(2)).strip(" \t")
                full = os.path.join(os.path.dirname(path), target)
                if m.group(1) == "?" and not os.path.exists(full):
                    continue  # optional include of a missing file
                collect(full, state, stack)
                continue
            text = strip_inline_comment(line)
            m = INHERIT_RE.match(text)
            if m:
                child, parent = m.group(1).lower(), m.group(2).lower()
                if child not in ENVIRONMENTS or parent not in ENVIRONMENTS or child == parent:
                    raise LegacyError("bad inheritance: %r" % line)
                if state["parents"].setdefault(child, parent) != parent:
                    raise LegacyError("two parents for %s" % child)
                continue
            m = UNSET_RE.match(text)
            if not m:
                raise LegacyError("unknown directive: %r" % line)
            if section is None:
                raise LegacyError("%%unset outside a section: %r" % line)
            name, upstream, env = section
            key, _ = current_name(name, m.group(1).lower())
            if name != "features" and key not in CATALOG[name]:
                raise LegacyError("unknown key %s.%s" % (name, key))
            records.append({"section": name, "upstream": upstream, "env": env, "key": key,
                            "op": "unset", "kind": None, "text": None})
            continue
        if line.startswith("["):
            m = HEADER_RE.match(strip_inline_comment(line))
            if not m:
                raise LegacyError("bad section header: %r" % line)
            name = m.group(1).lower()
            name = SECTION_RENAMES.get(name, name)
            upstream = m.group(2)
            env = m.group(3).lower() if m.group(3) else None
            if (name == "upstream") != (upstream is not None):
                raise LegacyError("bad upstream header: %r" % line)
            if name not in CATALOG:
                raise LegacyError("unknown section: %r" % line)
            if env is not None and env not in ENVIRONMENTS:
                raise LegacyError("unknown environment: %r" % line)
            section = (name, upstream, env)
            continue
        m = ASSIGN_RE.match(line)
        if not m:
            raise LegacyError("bad line: %r" % line)
        if section is None:
            raise LegacyError("assignment outside a section: %r" % line)
        key, op, raw = m.group(1).lower(), m.group(2), m.group(3)
        kind, text = parse_value(raw)
        name, upstream, env = section
        key, text = current_name(name, key, text)
        if name != "features" and key not in CATALOG[name]:
            raise LegacyError("unknown key %s.%s" % (name, key))
        records.append({"section": name, "upstream": upstream, "env": env, "key": key,
                        "op": op, "kind": kind, "text": text})
    return state


def chain_of(env, parents):
    """Ancestors of env from the most distant one, then env itself."""
    chain = []
    while env is not None:
        if env in chain:
            raise LegacyError("inheritance cycle through %s" % env)
        chain.insert(0, env)
        env = parents.get(env)
    return chain


# ---------------------------------------------------------------- typing

def key_type(section, key):
    if section == "features":
        return "bool"
    return CATALOG[section][key]


def parse_bool(text):
    low = text.lower()
    if low in ("true", "yes", "on", "1"):
        return True
    if low in ("false", "no", "off", "0"):
        return False
    raise LegacyError("bad bool %r" % text)


DURATION_PART = re.compile(r"([0-9]+(?:\.[0-9]+)?)(ms|s|m|h|d)")
DURATION_MS = {"ms": Decimal(1), "s": Decimal(1000), "m": Decimal(60000),
               "h": Decimal(3600000), "d": Decimal(86400000)}
SIZE_RE = re.compile(r"^([0-9]+(?:\.[0-9]+)?)[ \t]*(B|KB|MB|GB|KiB|MiB|GiB)?$")
SIZE_FACTOR = {None: 1, "B": 1, "KB": 10**3, "MB": 10**6, "GB": 10**9,
               "KiB": 2**10, "MiB": 2**20, "GiB": 2**30}


def whole(value):
    """Round an exact non-negative Decimal down to an int."""
    return int(value.to_integral_value(rounding=ROUND_FLOOR))


def convert(ktype, text):
    if isinstance(ktype, tuple):
        low = text.lower()
        if low not in ktype[1]:
            raise LegacyError("bad enum value %r" % text)
        return low
    if ktype == "string":
        return text
    if ktype == "int":
        if not re.fullmatch(r"[+-]?[0-9]+(?:_[0-9]+)*", text):
            raise LegacyError("bad int %r" % text)
        return int(text.replace("_", ""))
    if ktype == "bool":
        return parse_bool(text)
    if ktype == "duration":
        if re.fullmatch(r"[0-9]+", text):
            return int(text) * 1000
        pos, total = 0, Decimal(0)
        with localcontext() as ctx:
            ctx.prec = 60  # exact for every value the grammar allows in practice
            while pos < len(text):
                m = DURATION_PART.match(text, pos)
                if not m:
                    raise LegacyError("bad duration %r" % text)
                total += Decimal(m.group(1)) * DURATION_MS[m.group(2)]
                pos = m.end()
        if pos == 0:
            raise LegacyError("bad duration %r" % text)
        return whole(total)
    if ktype == "size":
        m = SIZE_RE.match(text)
        if not m:
            raise LegacyError("bad size %r" % text)
        with localcontext() as ctx:
            ctx.prec = 60
            return whole(Decimal(m.group(1)) * SIZE_FACTOR[m.group(2)])
    raise LegacyError("unknown type %r" % (ktype,))


# ---------------------------------------------------------------- resolving

REF_BODY_RE = re.compile(r"([A-Za-z0-9_]+)\.([A-Za-z0-9_]+)(?::-(.*))?", re.S)


def resolve_context(records, parents, context):
    effective = [r for r in records if r["env"] is None]
    if context != "base":
        for env in chain_of(context, parents):
            effective += [r for r in records if r["env"] == env]

    # slot -> list of (kind, text) pieces; scalars keep only the last one
    slots = {}
    order = []
    for r in effective:
        slot = (r["section"], r["upstream"], r["key"])
        ktype = key_type(r["section"], r["key"])
        if r["op"] == "unset":
            slots.pop(slot, None)
            continue
        if slot not in order:
            order.append(slot)
        if r["op"] == "+=":
            if ktype != "list":
                raise LegacyError("+= on non-list %s" % (slot,))
            slots.setdefault(slot, []).append((r["kind"], r["text"]))
        else:
            slots[slot] = [(r["kind"], r["text"])]

    cache = {}

    def interpolate(kind, text, chain):
        if kind == "literal":
            return text
        out = []
        i = 0
        while i < len(text):
            if text.startswith("$$", i):
                out.append("$")
                i += 2
                continue
            if text.startswith("${", i):
                close = text.find("}", i + 2)
                m = REF_BODY_RE.fullmatch(text, i + 2, close) if close >= 0 else None
                if not m:
                    raise LegacyError("malformed reference in %r" % text)
                out.append(reference(m.group(1).lower(), m.group(2).lower(), m.group(3), chain))
                i = close + 1
                continue
            out.append(text[i])
            i += 1
        return "".join(out)

    def reference(section, key, default, chain):
        """Text of `${section.key}` or `${section.key:-default}`."""
        section = SECTION_RENAMES.get(section, section)
        if section == "upstream" or section not in CATALOG:
            raise LegacyError("bad reference target %s.%s" % (section, key))
        key, _ = current_name(section, key)
        if section != "features" and key not in CATALOG[section]:
            raise LegacyError("reference to unknown key %s.%s" % (section, key))
        if key_type(section, key) == "list":
            raise LegacyError("reference to list key %s.%s" % (section, key))
        slot = (section, None, key)
        if slot not in slots:
            if default is None:
                raise LegacyError("reference to unset key %s.%s" % (section, key))
            return default
        text = slot_text(slot, chain)
        if text == "" and default is not None:
            return default
        return text

    def slot_text(slot, chain):
        """Final text of a scalar slot after interpolation."""
        if slot in cache:
            return cache[slot]
        if slot in chain:
            raise LegacyError("reference cycle via %s" % (slot,))
        kind, text = slots[slot][-1]
        value = interpolate(kind, text, chain | {slot})
        cache[slot] = value
        return value

    cfg = {}
    for slot in order:
        if slot not in slots:  # last entry was %unset
            continue
        section, upstream, key = slot
        ktype = key_type(section, key)
        if ktype == "list":
            items = []
            for kind, text in slots[slot]:
                expanded = interpolate(kind, text, frozenset())
                items += [it.strip(" \t") for it in expanded.split(",") if it.strip(" \t")]
            value = items
        else:
            value = convert(ktype, slot_text(slot, frozenset()))
        yaml_key = key
        if ktype == "duration":
            yaml_key = key + "_ms"
        elif ktype == "size":
            yaml_key = key + "_bytes"
        if section == "upstream":
            cfg.setdefault("upstreams", {}).setdefault(upstream, {})[yaml_key] = value
        else:
            cfg.setdefault(section, {})[yaml_key] = value
    return cfg


def resolve_service(path):
    state = collect(path, {"records": [], "parents": {}})
    return {ctx: resolve_context(state["records"], state["parents"], ctx)
            for ctx in ("base",) + ENVIRONMENTS}


if __name__ == "__main__":
    import json
    import sys
    for p in sys.argv[1:]:
        print(json.dumps({os.path.basename(p): resolve_service(p)}, indent=1, sort_keys=True))
