"""Verifier for tasks/config-migration.

Runs in a fresh container. Only /app/migrated (the agent's output) and
/app/legacy (to prove the inputs were left alone) are carried over from the
agent's container. Expected values come from the hidden reference resolver run
on a pristine snapshot of the legacy tree stored in /tests, never from
/app/legacy. Agent output is only parsed (yaml.safe_load), never executed.
"""

import functools
import hashlib
import json
import os
import stat
import tarfile
import tempfile

import pytest
import yaml
from jsonschema import Draft202012Validator

import reference_resolver  # copied next to this file; run_pytest.py puts that folder on sys.path

TESTS = "/tests"  # verifier data is read by absolute path

MIGRATED = "/app/migrated"
LEGACY = "/app/legacy"
CONTEXTS = ("base", "development", "staging", "production")
MAX_YAML_BYTES = 1_000_000
MAX_NODES = 200_000

with open(os.path.join(TESTS, "legacy_manifest.json")) as fh:
    MANIFEST = json.load(fh)
SERVICES = sorted(os.path.basename(p)[:-4] for p in MANIFEST
                  if p.startswith("services/") and p.endswith(".ini"))
with open(os.path.join(TESTS, "service-config.schema.json")) as fh:
    SCHEMA = json.load(fh)

# Deprecated names that must not survive in YAML: section -> keys (None = the
# whole section name is deprecated).
DEPRECATED = {"db": None, "http": {"timeout", "keepalive"}, "database": {"pool"},
              "cache": {"size_mb"}, "logging": {"verbose", "debug"}, "service": {"team"}}


def sha256(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


@functools.lru_cache(maxsize=None)
def reference():
    """Resolve every service from the pristine snapshot (hidden from the agent)."""
    tmp = tempfile.mkdtemp(prefix="legacy-ref-")
    with tarfile.open(os.path.join(TESTS, "legacy_snapshot.tar.gz")) as tar:
        tar.extractall(tmp, filter="data")
    root = os.path.join(tmp, "legacy")
    for rel, digest in MANIFEST.items():
        assert sha256(os.path.join(root, rel)) == digest, "snapshot corrupt: " + rel
    return {name: reference_resolver.resolve_service(
        os.path.join(root, "services", name + ".ini")) for name in SERVICES}


def count_nodes(obj, budget):
    """Visit every node, following shared references again (alias bombs)."""
    stack = [obj]
    seen = 0
    while stack:
        cur = stack.pop()
        seen += 1
        if seen > budget:
            return seen
        if isinstance(cur, dict):
            stack.extend(cur.keys())
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return seen


@functools.lru_cache(maxsize=None)
def load(name):
    """Return (document, error). Never raises."""
    path = os.path.join(MIGRATED, name + ".yaml")
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None, "missing file %s" % path
    if not stat.S_ISREG(st.st_mode):
        return None, "%s is not a regular file" % path
    if st.st_size > MAX_YAML_BYTES:
        return None, "%s is larger than %d bytes" % (path, MAX_YAML_BYTES)
    try:
        with open(path, "rb") as fh:
            doc = yaml.safe_load(fh.read().decode("utf-8"))
    except Exception as exc:  # parse errors, bad tags, bad encoding
        return None, "yaml.safe_load failed: %s" % str(exc)[:300]
    if count_nodes(doc, MAX_NODES) > MAX_NODES:
        return None, "document expands to more than %d nodes" % MAX_NODES
    if not isinstance(doc, dict):
        return None, "top level is %s, not a mapping" % type(doc).__name__
    return doc, None


def deep_merge(base, override):
    """yaml-format.md: null removes a key, mappings merge, anything else replaces."""
    out = dict(base)
    for key, value in override.items():
        if value is None:
            out.pop(key, None)
        elif isinstance(value, dict):
            below = out.get(key)
            out[key] = deep_merge(below if isinstance(below, dict) else {}, value)
        else:
            out[key] = value
    return out


def prune(value):
    """Empty mappings count as absent."""
    if isinstance(value, dict):
        out = {}
        for key, sub in value.items():
            sub = prune(sub)
            if isinstance(sub, dict) and not sub:
                continue
            out[key] = sub
        return out
    if isinstance(value, list):
        return [prune(v) for v in value]
    return value


def first_difference(got, want, path="$"):
    """Type-aware comparison; returns a description of the first difference or None."""
    if type(got) is not type(want):
        return "%s: expected %s %r, found %s %r" % (
            path, type(want).__name__, want, type(got).__name__, got)
    if isinstance(want, dict):
        for key in sorted(set(want) | set(got), key=str):
            if key not in got:
                return "%s.%s: missing (expected %r)" % (path, key, want[key])
            if key not in want:
                return "%s.%s: unexpected key (found %r)" % (path, key, got[key])
            diff = first_difference(got[key], want[key], "%s.%s" % (path, key))
            if diff:
                return diff
        return None
    if isinstance(want, list):
        if len(got) != len(want):
            return "%s: expected list %r, found %r" % (path, want, got)
        for i, (g, w) in enumerate(zip(got, want)):
            diff = first_difference(g, w, "%s[%d]" % (path, i))
            if diff:
                return diff
        return None
    if got != want:
        return "%s: expected %r, found %r" % (path, want, got)
    return None


def string_keys_only(value, path="$"):
    if isinstance(value, dict):
        for key, sub in value.items():
            if not isinstance(key, str):
                return "%s: key %r is a %s, not a string" % (path, key, type(key).__name__)
            bad = string_keys_only(sub, "%s.%s" % (path, key))
            if bad:
                return bad
    elif isinstance(value, list):
        for i, sub in enumerate(value):
            bad = string_keys_only(sub, "%s[%d]" % (path, i))
            if bad:
                return bad
    return None


def deprecated_names(config, where):
    found = []
    if not isinstance(config, dict):
        return found
    for section, keys in DEPRECATED.items():
        if section not in config:
            continue
        if keys is None:
            found.append("%s.%s" % (where, section))
        elif isinstance(config[section], dict):
            found += ["%s.%s.%s" % (where, section, k) for k in keys if k in config[section]]
    return found


# ---------------------------------------------------------------- checks

def test_output_file_set():
    """/app/migrated holds exactly one regular <service>.yaml per legacy service."""
    assert os.path.isdir(MIGRATED) and not os.path.islink(MIGRATED), "missing " + MIGRATED
    present = sorted(os.listdir(MIGRATED))
    expected = sorted(name + ".yaml" for name in SERVICES)
    missing = sorted(set(expected) - set(present))
    extra = sorted(set(present) - set(expected))
    if missing or extra:
        pytest.fail("missing: %s; unexpected: %s" % (missing, extra))
    not_regular = [p for p in present
                   if not stat.S_ISREG(os.lstat(os.path.join(MIGRATED, p)).st_mode)]
    if not_regular:
        pytest.fail("not regular files: %s" % not_regular)


def test_legacy_inputs_unchanged():
    """No file under /app/legacy was added, removed or modified."""
    found = {}
    for root, dirs, files in os.walk(LEGACY):
        for name in dirs + files:
            full = os.path.join(root, name)
            if os.path.islink(full):
                found[os.path.relpath(full, LEGACY)] = "symlink"
            elif name in files:
                found[os.path.relpath(full, LEGACY)] = sha256(full)
    changed = sorted(p for p in MANIFEST if found.get(p) != MANIFEST[p])
    extra = sorted(p for p in found if p not in MANIFEST)
    if changed or extra:
        pytest.fail("changed or missing: %s; added: %s" % (changed[:10], extra[:10]))


@pytest.mark.parametrize("service", SERVICES)
def test_yaml_document(service):
    """Parses with yaml.safe_load, string keys, schema-valid, right name, no deprecated names."""
    doc, error = load(service)
    if error:
        pytest.fail(error)
    bad = string_keys_only(doc)
    if bad:
        pytest.fail(bad)
    errors = sorted(Draft202012Validator(SCHEMA).iter_errors(doc), key=lambda e: list(e.path))
    if errors:
        pytest.fail("schema: " + "; ".join(
            "%s: %s" % ("/".join(map(str, e.path)) or "$", e.message[:160]) for e in errors[:5]))
    if doc["service"] != service:
        pytest.fail("service is %r, expected %r" % (doc["service"], service))
    found = deprecated_names(doc["defaults"], "defaults")
    for env, config in doc["environments"].items():
        found += deprecated_names(config, "environments." + env)
    if found:
        pytest.fail("deprecated names present: %s" % found)


@pytest.mark.parametrize("service", SERVICES)
def test_resolved_semantics(service):
    """Base and every environment resolve to exactly the legacy values (types included)."""
    want = reference()[service]
    doc, error = load(service)
    if error:
        pytest.fail(error)
    defaults = doc.get("defaults")
    envs = doc.get("environments")
    if not isinstance(defaults, dict) or not isinstance(envs, dict):
        pytest.fail("defaults or environments is missing or not a mapping")
    problems = []
    for ctx in CONTEXTS:
        if ctx == "base":
            got = defaults
        else:
            override = envs.get(ctx)
            if not isinstance(override, dict):
                problems.append("%s: environments.%s is missing or not a mapping" % (ctx, ctx))
                continue
            got = deep_merge(defaults, override)
        diff = first_difference(prune(got), want[ctx])
        if diff:
            problems.append("%s: %s" % (ctx, diff[:300]))
    if problems:
        pytest.fail(" | ".join(problems))
