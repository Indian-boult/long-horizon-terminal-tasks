"""Checks for /app/answer/incident.json.

The answer is the only thing collected from the agent's container
(task.toml artifacts). It is parsed as untrusted input: it must be a regular
file inside a real /app/answer directory, small, and valid JSON. Expected
values come from /tests/ground_truth.json, written by the seeded generator
that built the log archive. The archive in this (fresh) verifier container
is first checked against /tests/log_manifest.json so the ground truth is
known to describe exactly these logs.
"""

import gzip
import hashlib
import json
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path

HERE = Path("/tests")  # data files; the test module itself runs from a fresh copy
TRUTH = json.loads((HERE / "ground_truth.json").read_text())
EXPECTED = TRUTH["expected"]
MANIFEST = json.loads((HERE / "log_manifest.json").read_text())["files"]

LOGS = Path("/app/logs")
ANSWER_DIR = Path("/app/answer")
ANSWER = ANSWER_DIR / "incident.json"
MAX_BYTES = 1_000_000
TOLERANCE_SEC = 0.05

KEYS = {
    "root_cause_request_id", "root_cause_tenant", "causal_chain", "lock_released_at",
    "first_affected_minute", "last_affected_minute", "affected_request_count",
    "affected_tenant_count", "worker_queue_drained_at", "blocked_backend_count",
}
TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3,6}Z$")
MINUTE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}Z$")

_cache = {}


def answer():
    """Load the answer once; raise AssertionError with a reason if unusable."""
    if "value" in _cache:
        return _cache["value"]
    if "error" in _cache:
        raise AssertionError(_cache["error"])
    try:
        st_dir = os.lstat(ANSWER_DIR)
        assert stat.S_ISDIR(st_dir.st_mode), "/app/answer is not a real directory"
        st = os.lstat(ANSWER)
        assert stat.S_ISREG(st.st_mode), "incident.json is not a regular file (symlinks are rejected)"
        assert st.st_size <= MAX_BYTES, f"incident.json is too large ({st.st_size} bytes)"
        fd = os.open(ANSWER, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as fh:
            raw = fh.read(MAX_BYTES + 1)
        value = json.loads(raw.decode("utf-8"))
        assert isinstance(value, dict), "top level JSON value is not an object"
    except FileNotFoundError:
        _cache["error"] = "missing /app/answer/incident.json"
        raise AssertionError(_cache["error"])
    except (AssertionError, ValueError, UnicodeDecodeError, OSError) as exc:
        _cache["error"] = f"unusable answer file: {exc}"
        raise AssertionError(_cache["error"])
    _cache["value"] = value
    return value


def field(name):
    a = answer()
    assert name in a, f"missing key {name!r}"
    return a[name]


def parse_time(value):
    assert isinstance(value, str) and TIME_RE.match(value), f"not a UTC ISO 8601 time with milliseconds: {value!r}"
    head, frac = value[:-1].split(".")
    base = datetime.strptime(head, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    return base.timestamp() + int(frac.ljust(6, "0")) / 1e6


def assert_time(name, got, want):
    g, w = parse_time(got), parse_time(want)
    assert abs(g - w) <= TOLERANCE_SEC, f"{name}: expected {want}, got {got} (off by {g - w:+.3f} s)"


def _content(path):
    data = path.read_bytes()
    return gzip.decompress(data) if path.suffix == ".gz" else data


# ---------------------------------------------------------------- input integrity
def test_log_archive_matches_manifest():
    found = sorted(str(p.relative_to(LOGS)) for p in LOGS.rglob("*") if p.is_file())
    assert found == sorted(MANIFEST), f"log file set differs from the manifest: {found}"
    for rel, digest in MANIFEST.items():
        got = hashlib.sha256(_content(LOGS / rel)).hexdigest()
        assert got == digest, f"{rel}: content does not match the manifest"


# ---------------------------------------------------------------- shape
def test_answer_is_a_regular_json_object():
    assert isinstance(answer(), dict)


def test_answer_schema():
    a = answer()
    assert set(a) == KEYS, f"keys differ: missing {sorted(KEYS - set(a))}, unexpected {sorted(set(a) - KEYS)}"
    for k in ("root_cause_request_id", "root_cause_tenant"):
        assert isinstance(a[k], str) and a[k], f"{k} must be a non-empty string"
    for k in ("lock_released_at", "worker_queue_drained_at"):
        parse_time(a[k])
    for k in ("first_affected_minute", "last_affected_minute"):
        assert isinstance(a[k], str) and MINUTE_RE.match(a[k]), f"{k} must look like YYYY-MM-DDTHH:MMZ"
    for k in ("affected_request_count", "affected_tenant_count", "blocked_backend_count"):
        assert type(a[k]) is int, f"{k} must be a JSON integer"
    chain = a["causal_chain"]
    assert isinstance(chain, list) and len(chain) == 5, "causal_chain must be a list of exactly 5 links"
    for i, link in enumerate(chain):
        assert isinstance(link, dict) and set(link) == {"link", "at"}, f"causal_chain[{i}] must have keys link and at"
        assert isinstance(link["link"], str), f"causal_chain[{i}].link must be a string"
        parse_time(link["at"])


# ---------------------------------------------------------------- root cause
def test_root_cause_request_id():
    got = field("root_cause_request_id")
    assert got == EXPECTED["root_cause_request_id"], f"expected {EXPECTED['root_cause_request_id']}, got {got!r}"


def test_root_cause_tenant():
    got = field("root_cause_tenant")
    assert got == EXPECTED["root_cause_tenant"], f"expected {EXPECTED['root_cause_tenant']}, got {got!r}"


def test_causal_chain_links_in_order():
    chain = field("causal_chain")
    assert isinstance(chain, list), "causal_chain must be a list"
    got = [c.get("link") if isinstance(c, dict) else None for c in chain]
    want = [c["link"] for c in EXPECTED["causal_chain"]]
    assert got == want, f"expected {want}, got {got}"


def test_causal_chain_times():
    chain = field("causal_chain")
    assert isinstance(chain, list) and len(chain) == 5, "causal_chain must have 5 links"
    for i, (c, w) in enumerate(zip(chain, EXPECTED["causal_chain"])):
        assert isinstance(c, dict), f"causal_chain[{i}] is not an object"
        assert_time(f"causal_chain[{i}].at ({w['link'].split(':')[0]})", c.get("at"), w["at"])


def test_lock_released_at():
    assert_time("lock_released_at", field("lock_released_at"), EXPECTED["lock_released_at"])


# ---------------------------------------------------------------- impact
def test_first_affected_minute():
    got = field("first_affected_minute")
    assert got == EXPECTED["first_affected_minute"], f"expected {EXPECTED['first_affected_minute']}, got {got!r}"


def test_last_affected_minute():
    got = field("last_affected_minute")
    assert got == EXPECTED["last_affected_minute"], f"expected {EXPECTED['last_affected_minute']}, got {got!r}"


def test_affected_request_count():
    got = field("affected_request_count")
    want = EXPECTED["affected_request_count"]
    assert type(got) is int and got == want, f"expected {want}, got {got!r}"


def test_affected_tenant_count():
    got = field("affected_tenant_count")
    want = EXPECTED["affected_tenant_count"]
    assert type(got) is int and got == want, f"expected {want}, got {got!r}"


# ---------------------------------------------------------------- recovery
def test_worker_queue_drained_at():
    assert_time("worker_queue_drained_at", field("worker_queue_drained_at"), EXPECTED["worker_queue_drained_at"])


# ---------------------------------------------------------------- lock graph
def test_blocked_backend_count():
    got = field("blocked_backend_count")
    want = EXPECTED["blocked_backend_count"]
    assert type(got) is int and got == want, f"expected {want}, got {got!r}"
