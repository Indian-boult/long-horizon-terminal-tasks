"""Verifier for sensor-data-reconciliation.

Runs in a fresh container. Only /app/out and /app/data are copied in from the
agent's container (task.toml artifacts). The expected aggregates are
recomputed here from the hidden ground truth (tests/truth.csv.gz) with exact
rational arithmetic; nothing the agent wrote is trusted beyond being parsed
as data. No agent code is executed.
"""

import functools
import gzip
import hashlib
import os
import re
import stat
from datetime import date
from fractions import Fraction

import pytest

HERE = "/tests"  # verifier data is read by absolute path
OUT = "/app/out/daily.csv"
DATA = "/app/data"
HEADER = "site_id,date,metric,n,mean,min,max"
SITES = ["S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08"]
METRICS = ("humidity_pct", "temperature_c")
# Half a unit in the last printed place plus a little slack: any correct
# computation, rounded to two decimals in any rounding mode, is within it.
TOL = Fraction(5, 1000) + Fraction(1, 10**9)
MAX_BYTES = 2_000_000
ROW_RE = re.compile(
    r"^([A-Za-z0-9_-]+),(\d{4}-\d{2}-\d{2}),(temperature_c|humidity_pct),"
    r"([1-9]\d*),(-?\d+\.\d{2}),(-?\d+\.\d{2}),(-?\d+\.\d{2})$")


@functools.lru_cache(maxsize=1)
def expected():
    """(site, local_date, metric) -> (n, mean, min, max) as exact Fractions."""
    groups = {}
    with gzip.open(os.path.join(HERE, "truth.csv.gz"), "rt") as fh:
        header = fh.readline().strip()
        assert header == "serial,site_id,utc,local_date,metric,value"
        for line in fh:
            _serial, site, _utc, local_date, metric, value = line.rstrip("\n").split(",")
            num, den = value.split("/")
            groups.setdefault((site, local_date, metric), []).append(Fraction(int(num), int(den)))
    return {k: (len(v), sum(v, Fraction(0)) / len(v), min(v), max(v)) for k, v in groups.items()}


@functools.lru_cache(maxsize=1)
def output_text():
    try:
        st = os.lstat(OUT)
    except OSError:
        raise AssertionError(f"{OUT} does not exist") from None
    if not stat.S_ISREG(st.st_mode):
        raise AssertionError(f"{OUT} must be a regular file, not a symlink or directory")
    if not 0 < st.st_size <= MAX_BYTES:
        raise AssertionError(f"{OUT} has an implausible size ({st.st_size} bytes)")
    with open(OUT, "rb") as fh:
        raw = fh.read(MAX_BYTES + 1)
    return raw.decode("utf-8")


@functools.lru_cache(maxsize=1)
def output_rows():
    """Parsed data rows in file order: list of (key, n, mean, min, max)."""
    lines = output_text().split("\n")
    rows = []
    for line in lines[1:]:
        if line == "":
            continue
        m = ROW_RE.match(line)
        if not m:
            raise AssertionError(f"malformed row: {line!r}")
        site, day, metric, n, mean, lo, hi = m.groups()
        rows.append(((site, day, metric), int(n), Fraction(mean), Fraction(lo), Fraction(hi)))
    return rows


def output_by_key():
    return {r[0]: r for r in output_rows()}


def test_inputs_unchanged():
    manifest = {}
    with open(os.path.join(HERE, "inputs.sha256")) as fh:
        for line in fh:
            digest, rel = line.rstrip("\n").split("  ", 1)
            manifest[rel] = digest
    seen = {}
    for root, dirs, files in os.walk(DATA):
        for name in dirs + files:
            path = os.path.join(root, name)
            st = os.lstat(path)
            rel = os.path.relpath(path, DATA)
            assert not stat.S_ISLNK(st.st_mode), f"input {rel} was replaced by a symlink"
            if stat.S_ISREG(st.st_mode):
                with open(path, "rb") as fh:
                    seen[rel] = hashlib.sha256(fh.read()).hexdigest()
    missing = sorted(set(manifest) - set(seen))
    extra = sorted(set(seen) - set(manifest))
    changed = sorted(r for r in manifest if r in seen and seen[r] != manifest[r])
    assert not (missing or extra or changed), (
        f"/app/data was modified: missing={missing[:5]} extra={extra[:5]} changed={changed[:5]}")


def test_output_is_a_regular_file():
    output_text()


def test_header_and_line_format():
    text = output_text()
    assert "\r" not in text, "use \\n line endings"
    assert text.endswith("\n"), "the file must end with a newline"
    lines = text.split("\n")
    assert lines[0] == HEADER, f"header must be exactly {HEADER!r}, got {lines[0]!r}"
    body = lines[1:-1]
    assert body, "no data rows"
    for line in body:
        m = ROW_RE.match(line)
        assert m, f"malformed row: {line!r}"
        date.fromisoformat(m.group(2))
        lo, mean, hi = Fraction(m.group(6)), Fraction(m.group(5)), Fraction(m.group(7))
        assert lo <= mean + TOL and mean <= hi + TOL, f"mean outside [min, max]: {line!r}"


def test_rows_sorted_and_unique():
    keys = [r[0] for r in output_rows()]
    assert len(keys) == len(set(keys)), "duplicate (site_id, date, metric) rows"
    assert keys == sorted(keys), "rows must be sorted by site_id, date, metric"


def test_row_set_matches():
    want = set(expected())
    got = {r[0] for r in output_rows()}
    missing = sorted(want - got)
    extra = sorted(got - want)
    assert not missing and not extra, (
        f"{len(missing)} expected rows missing (first: {missing[:4]}), "
        f"{len(extra)} unexpected rows (first: {extra[:4]})")


@pytest.mark.parametrize("site", SITES)
def test_counts(site):
    got = output_by_key()
    bad = []
    for key, (n, _mean, _lo, _hi) in sorted(expected().items()):
        if key[0] != site:
            continue
        if key not in got:
            bad.append(f"{key}: row missing")
        elif got[key][1] != n:
            bad.append(f"{key}: n={got[key][1]}, expected {n}")
    assert not bad, f"{len(bad)} rows with wrong n at {site}: " + "; ".join(bad[:5])


@pytest.mark.parametrize("site", SITES)
def test_values(site):
    got = output_by_key()
    bad = []
    rows = 0
    for key, (_n, mean, lo, hi) in sorted(expected().items()):
        if key[0] != site:
            continue
        rows += 1
        if key not in got:
            bad.append(f"{key}: row missing")
            continue
        _k, _n2, g_mean, g_lo, g_hi = got[key]
        for label, g, e in (("mean", g_mean, mean), ("min", g_lo, lo), ("max", g_hi, hi)):
            if abs(g - e) > TOL:
                bad.append(f"{key} {label}={float(g):.2f}, expected {float(e):.4f}")
    assert rows > 0
    assert not bad, f"{len(bad)} values out of tolerance at {site}: " + "; ".join(bad[:5])
