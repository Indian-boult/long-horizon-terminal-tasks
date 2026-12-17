"""Verifier for etl-pipeline-repair.

Runs in a fresh verifier container. The only thing taken from the agent's
container is /app/etl (task.toml `artifacts`). The agent's package is run as
the sandbox user on three input sets:

* visible:  a root-owned copy of /app/data from this fresh image (sha256
            checked against visible_manifest.json first),
* hidden_a, hidden_b: generated here by datagen.py with seeds the agent never
            sees, with different stations, batch layouts and edge-case mix.

Expected outputs come from reference.py (an independent implementation of
the data contract) run as root on a root-only copy of each input set, and are
cross-checked against the generator's ground truth. /tests is mode 0700 while
agent code runs, and the agent's outputs are parsed as untrusted data.
"""

import csv
import functools
import hashlib
import io
import json
import os
import shutil
import sqlite3
import stat
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo
from datetime import timedelta

import datagen
import reference
from sandbox import chown_tree, ensure_sandbox_user, run_untrusted

AGENT_ETL = Path("/app/etl")
VISIBLE_DATA = Path("/app/data")
VISIBLE_MANIFEST = Path("/tests/visible_manifest.json")
RUN_TIMEOUT_SEC = 120
MAX_OUTPUT_BYTES = 20 * 1024 * 1024

ROOT_WORK = Path(tempfile.mkdtemp(prefix="etl-verify-"))
os.chmod(ROOT_WORK, 0o700)


# ---------------------------------------------------------------- input sets

@functools.lru_cache(maxsize=None)
def input_set(name):
    """Root-only copy of an input set plus its expected outputs."""
    base = ROOT_WORK / name
    truth = None
    if name == "visible":
        shutil.copytree(VISIBLE_DATA, base)
    else:
        seed = dict(datagen.HIDDEN_SETS)[name]
        truth = datagen.generate(seed, name, base)
    expected = reference.build(base / "incoming", base / "reference" / "stations.csv")
    if truth is not None:
        # The reference and the generator are independent; they must agree.
        assert expected["rides"] == truth["rides"], "verifier bug: reference != generator (rides)"
        assert expected["report"] == truth["report"], "verifier bug: reference != generator (report)"
    return {"dir": base, "expected": expected, "truth": truth}


# ------------------------------------------------------------- agent runs

def _read_regular_file(path):
    """Read a file the agent's code produced, refusing links and huge files."""
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode):
        raise ValueError(f"{path.name} is not a regular file")
    if st.st_size > MAX_OUTPUT_BYTES:
        raise ValueError(f"{path.name} is too large ({st.st_size} bytes)")
    return path.read_bytes()


@functools.lru_cache(maxsize=None)
def agent_run(name):
    """Run the agent's package on one input set; return parsed outputs."""
    src = input_set(name)
    uid = ensure_sandbox_user()
    run_dir = Path(tempfile.mkdtemp(prefix="etl-run-"))
    os.chmod(run_dir, 0o755)
    app = run_dir / "app"
    app.mkdir()
    shutil.copytree(AGENT_ETL, app / "etl", symlinks=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(src["dir"] / "incoming", run_dir / "input")
    shutil.copy(src["dir"] / "reference" / "stations.csv", run_dir / "stations.csv")
    (run_dir / "out").mkdir()
    (run_dir / "work").mkdir()
    chown_tree(run_dir, uid)

    proc = run_untrusted(
        ["python3", "-m", "etl", "run",
         "--input", str(run_dir / "input"),
         "--stations", str(run_dir / "stations.csv"),
         "--db", str(run_dir / "work" / "warehouse.db"),
         "--out", str(run_dir / "out")],
        cwd=str(app), timeout=RUN_TIMEOUT_SEC)

    result = {"returncode": proc.returncode,
              "stderr": (proc.stderr or "")[-600:],
              "report_bytes": None, "report_error": None,
              "rides": None, "rides_error": None}
    try:
        result["report_bytes"] = _read_regular_file(run_dir / "out" / "daily_station_report.csv")
    except (OSError, ValueError) as exc:
        result["report_error"] = str(exc)
    try:
        db_bytes = _read_regular_file(run_dir / "work" / "warehouse.db")
        db_copy = ROOT_WORK / f"{name}-agent.db"
        db_copy.write_bytes(db_bytes)
        con = sqlite3.connect(f"file:{db_copy}?mode=ro", uri=True)
        try:
            cols = ", ".join(reference.RIDE_COLUMNS)
            rows = con.execute(f"SELECT {cols} FROM rides").fetchall()
        finally:
            con.close()
        result["rides"] = {
            (str(r[0]), str(r[1])): tuple(str(v) for v in r) for r in rows
        }
        if len(result["rides"]) != len(rows):
            result["rides_error"] = "rides table has duplicate (operator, ride_id) keys"
    except (OSError, ValueError, sqlite3.Error) as exc:
        result["rides_error"] = f"{type(exc).__name__}: {exc}"
    shutil.rmtree(run_dir, ignore_errors=True)
    return result


def expected_rides(name):
    rides = input_set(name)["expected"]["rides"]
    return {(r["operator"], r["ride_id"]): tuple(str(r[c]) for c in reference.RIDE_COLUMNS)
            for r in rides}


def parse_report(data):
    text = data.decode("utf-8")  # strict: the contract says UTF-8
    return list(csv.reader(io.StringIO(text, newline="")))


# ---------------------------------------------------------------- helpers

def _check_run(name):
    res = agent_run(name)
    assert res["returncode"] == 0, (
        f"{name}: `python -m etl run` exited {res['returncode']}; stderr tail: {res['stderr']}")


def _check_report(name):
    res = agent_run(name)
    assert res["report_bytes"] is not None, f"{name}: no report ({res['report_error']})"
    try:
        rows = parse_report(res["report_bytes"])
    except UnicodeDecodeError as exc:
        raise AssertionError(f"{name}: report is not valid UTF-8 ({exc})")
    assert rows, f"{name}: report is empty"
    assert rows[0] == reference.REPORT_HEADER, f"{name}: header {rows[0]!r}"
    want = input_set(name)["expected"]["report"]
    got = rows[1:]
    if got != want:
        for i, (g, w) in enumerate(zip(got, want)):
            if g != w:
                raise AssertionError(f"{name}: report row {i + 1} is {g}, expected {w} "
                                     f"({len(got)} rows, expected {len(want)})")
        raise AssertionError(f"{name}: report has {len(got)} rows, expected {len(want)}")


def _check_rides(name, keys=None, label="rides table"):
    res = agent_run(name)
    assert res["rides"] is not None, f"{name}: cannot read rides table ({res['rides_error']})"
    assert res["rides_error"] is None, f"{name}: {res['rides_error']}"
    want = expected_rides(name)
    got = res["rides"]
    if keys is not None:
        want = {k: v for k, v in want.items() if k in keys}
        got = {k: v for k, v in got.items() if k in keys}
    missing = sorted(set(want) - set(got))
    extra = sorted(set(got) - set(want))
    wrong = sorted(k for k in set(want) & set(got) if want[k] != got[k])
    assert not (missing or extra or wrong), (
        f"{name} {label}: {len(missing)} missing (e.g. {missing[:2]}), "
        f"{len(extra)} unexpected (e.g. {extra[:2]}), {len(wrong)} with wrong values"
        + (f" (e.g. {wrong[0]}: got {got[wrong[0]]}, expected {want[wrong[0]]})" if wrong else ""))


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ------------------------------------------------------------------ checks

def test_visible_inputs_match_manifest():
    manifest = json.loads(VISIBLE_MANIFEST.read_text())
    found = {str(p.relative_to(VISIBLE_DATA)): _sha256(p)
             for p in sorted(VISIBLE_DATA.rglob("*")) if p.is_file()}
    assert found == manifest, "the visible input files in this image differ from the manifest"


def test_etl_package_collected():
    assert (AGENT_ETL / "__main__.py").is_file(), "/app/etl/__main__.py was not collected"


def test_visible_run_exits_cleanly():
    _check_run("visible")


def test_visible_report_matches_contract():
    _check_report("visible")


def test_visible_report_encoding_and_line_endings():
    data = agent_run("visible")["report_bytes"]
    assert data is not None, "no visible report"
    assert not data.startswith(b"\xef\xbb\xbf"), "report starts with a byte order mark"
    assert b"\r" not in data, "report uses \\r\\n line endings; the contract says \\n"
    assert data.endswith(b"\n"), "report does not end with a newline"


def test_visible_rides_table_matches_contract():
    _check_rides("visible")


def test_hidden_a_run_exits_cleanly():
    _check_run("hidden_a")


def test_hidden_a_report_matches_contract():
    _check_report("hidden_a")


def test_hidden_a_rides_table_matches_contract():
    _check_rides("hidden_a")


def test_hidden_b_run_exits_cleanly():
    _check_run("hidden_b")


def test_hidden_b_report_matches_contract():
    _check_report("hidden_b")


def test_hidden_b_rides_table_matches_contract():
    _check_rides("hidden_b")


# Diagnostic checks on hidden_b, one per contract rule. Each compares the
# subset of rides (and the fields) that only that rule decides, choosing
# rides that the other rules cannot disturb, so the per-check breakdown says
# which part of the contract an output gets wrong. They are subsets of the
# full comparisons above, which remain the pass/fail authority.

IDENTITY_FIELDS = ("operator", "ride_id", "revision", "rider_id", "start_station_id")
TIME_FIELDS = ("started_at_utc", "ended_at_utc", "duration_seconds", "local_date")
DURATION_FIELDS = ("started_at_utc", "ended_at_utc", "duration_seconds")


def _offset_at(moment, tz_name):
    return moment.astimezone(ZoneInfo(tz_name)).utcoffset()


@functools.lru_cache(maxsize=None)
def hidden_b_index():
    """Flag each hidden_b ride identity with the rules that decide it, using
    the generator's record of every row it wrote."""
    truth = input_set("hidden_b")["truth"]
    base = input_set("hidden_b")["dir"]
    tz_of = {s.name: s.tz for s in truth["stations"]}
    versions = {}
    owners = {}
    for v in truth["versions"]:
        versions.setdefault((v.operator, v.ride_id), []).append(v)
        owners.setdefault(v.ride_id, set()).add(v.operator)
    unlisted = set()
    for bdir in sorted((base / "incoming").iterdir()):
        listed = {e["file"] for e in json.loads((bdir / "MANIFEST.json").read_text())["files"]}
        for f in sorted(bdir.glob("*.csv")):
            if f.name not in listed:
                op = f.name.split("_")[0]
                for row in csv.DictReader(io.StringIO(f.read_text(encoding="utf-8"))):
                    unlisted.add((op, row["ride_id"]))
    info = {}
    for key, vs in versions.items():
        valid = [v for v in vs if v.valid]
        invalid = [v for v in vs if not v.valid]
        revs = sorted({v.revision for v in valid})
        top = revs[-1] if revs else 0
        last_arrival = max(valid, key=lambda v: v.position) if valid else None
        info[key] = {
            "revisions": len(revs),
            "shared_id": len(owners[key[1]]) > 1,
            # rows whose bytes decode the same under any encoding handling
            "plain_bytes": key[0] in ("northloop", "cactusride")
            and all(v.station.isascii() for v in vs),
            "unlisted": key in unlisted,
            "void": any(v.status == "void" for v in valid),
            "invalid": bool(invalid),
            "no_offset": any(v.kind == "no_offset" for v in invalid),
            "no_offset_only": not valid and any(v.kind == "no_offset" for v in invalid),
            # a rejected row (with a usable revision number) above every valid one
            "rejected_on_top": bool(valid) and any(
                v.revision > top and v.kind not in ("no_offset", "bad_revision") for v in invalid),
            # zero-padded ride or rider id, or the unpadded twin of a padded ride id
            "padded": key[1].startswith("0") or (key[0], "0" + key[1]) in versions
            or any(v.rider_id.startswith("0") for v in vs),
            # comparing revisions as text would pick a different current version
            "text_order": bool(revs) and max(map(str, revs)) != str(top),
            # an older revision arrives after every row of the newest one
            "late_resend": last_arrival is not None and last_arrival.revision < top,
            "revived": any(v.status == "void" and v.revision < top for v in valid)
            and all(v.status == "completed" for v in valid if v.revision == top),
            # starts and ends on different sides of a daylight saving change
            "dst_crossing": any(_offset_at(v.start, tz_of[v.station])
                                != _offset_at(v.end, tz_of[v.station]) for v in valid),
        }
    return info


def _subset(pred):
    keys = {k for k, i in hidden_b_index().items() if pred(i)}
    assert keys, "verifier bug: empty diagnostic subset"
    return keys


def _clean(i):
    """Not touched by the rules that have their own diagnostic subsets."""
    return not (i["unlisted"] or i["shared_id"] or i["padded"] or i["invalid"]
                or i["dst_crossing"])


def _check_fields(keys, fields, label):
    res = agent_run("hidden_b")
    assert res["rides"] is not None, f"hidden_b: cannot read rides table ({res['rides_error']})"
    idx = [reference.RIDE_COLUMNS.index(f) for f in fields]
    pick = lambda row: tuple(row[i] for i in idx)  # noqa: E731
    want = {k: pick(v) for k, v in expected_rides("hidden_b").items() if k in keys}
    got = {k: pick(v) for k, v in res["rides"].items() if k in keys}
    missing = sorted(set(want) - set(got))
    extra = sorted(set(got) - set(want))
    wrong = sorted(k for k in set(want) & set(got) if want[k] != got[k])
    assert not (missing or extra or wrong), (
        f"hidden_b {label} ({', '.join(fields)}): {len(missing)} missing (e.g. {missing[:2]}), "
        f"{len(extra)} unexpected (e.g. {extra[:2]}), {len(wrong)} wrong"
        + (f" (e.g. {wrong[0]}: got {got[wrong[0]]}, expected {want[wrong[0]]})" if wrong else ""))


def test_hidden_b_delivery_files_and_encodings():
    """Contract section 1: manifest file list, declared encodings (which
    change between batches), byte order marks. Rides from the riverline feed
    or at stations with accented names, and rides an unlisted file mentions."""
    keys = _subset(lambda i: (not i["plain_bytes"] or i["unlisted"]) and i["revisions"] == 1
                   and not (i["void"] or i["shared_id"] or i["padded"] or i["invalid"]
                            or i["dst_crossing"]))
    _check_fields(keys, IDENTITY_FIELDS, "delivery and decoding")


def test_hidden_b_timestamps_and_local_dates():
    """Contract sections 3 and 6: offsets in timestamps, UTC conversion,
    duration, local date in the station's IANA zone."""
    keys = _subset(lambda i: i["plain_bytes"] and _clean(i) and i["revisions"] == 1
                   and not i["void"])
    _check_fields(keys, TIME_FIELDS, "timestamps and local dates")


def test_hidden_b_timestamps_without_offset_rejected():
    """Contract sections 3 and 4: a timestamp without an offset is a bad_value.
    Rides whose only rows lack an offset must not exist."""
    keys = _subset(lambda i: i["no_offset_only"])
    _check_fields(keys, IDENTITY_FIELDS, "rides delivered only without offsets")


def test_hidden_b_durations_across_dst_change():
    """Contract section 6: duration is the elapsed time, also for rides through
    the hour that repeats when daylight saving time ends."""
    keys = _subset(lambda i: i["dst_crossing"] and i["plain_bytes"] and i["revisions"] == 1
                   and not (i["void"] or i["shared_id"] or i["padded"] or i["invalid"]
                            or i["unlisted"]))
    _check_fields(keys, DURATION_FIELDS, "rides through the repeated hour")


def test_hidden_b_operator_scoped_ride_ids():
    """Contract section 5: ride identity is (operator, ride_id). Rides whose
    ride_id another operator also uses."""
    keys = _subset(lambda i: i["shared_id"] and i["plain_bytes"] and i["revisions"] == 1
                   and not (i["void"] or i["unlisted"] or i["padded"] or i["invalid"]
                            or i["dst_crossing"]))
    _check_fields(keys, IDENTITY_FIELDS, "rides whose ride_id is shared across operators")


def test_hidden_b_ids_kept_as_delivered():
    """Contract section 3: ids are opaque strings; 0200417 and 200417 are
    different rides. Rides with zero-padded ride or rider ids and their
    unpadded twins."""
    keys = _subset(lambda i: i["padded"] and i["plain_bytes"] and i["revisions"] == 1
                   and not (i["void"] or i["unlisted"] or i["shared_id"] or i["invalid"]
                            or i["dst_crossing"]))
    _check_fields(keys, IDENTITY_FIELDS, "zero-padded ids")


def test_hidden_b_corrections_and_cancellations():
    """Contract section 5: the highest valid revision wins in any arrival
    order; a void current version removes the ride."""
    keys = _subset(lambda i: i["revisions"] > 1 and i["plain_bytes"] and _clean(i)
                   and not (i["text_order"] or i["revived"]))
    _check_fields(keys, IDENTITY_FIELDS, "corrected or cancelled rides")


def test_hidden_b_revisions_compared_as_numbers():
    """Contract section 3: revisions are integers (12 is higher than 9).
    Rides where comparing revisions as text picks another version."""
    keys = _subset(lambda i: i["text_order"] and i["plain_bytes"] and _clean(i)
                   and not (i["late_resend"] or i["void"]))
    _check_fields(keys, IDENTITY_FIELDS, "rides with revisions past 9")


def test_hidden_b_cancelled_rides_brought_back():
    """Contract section 5: a completed revision higher than a void one brings
    the ride back."""
    keys = _subset(lambda i: i["revived"] and i["plain_bytes"] and _clean(i)
                   and not (i["text_order"] or i["late_resend"]))
    _check_fields(keys, IDENTITY_FIELDS, "cancelled and restored rides")


def test_hidden_b_rejected_rows_take_no_part():
    """Contract section 4: a rejected row, a cancellation included, changes
    nothing even when its revision is the highest."""
    keys = _subset(lambda i: i["rejected_on_top"] and i["plain_bytes"]
                   and not (i["unlisted"] or i["shared_id"] or i["padded"] or i["dst_crossing"]
                            or i["no_offset"] or i["text_order"] or i["late_resend"]
                            or i["revived"]))
    _check_fields(keys, IDENTITY_FIELDS, "rides with a rejected row on top")


def test_hidden_b_report_aggregates_its_rides_table():
    """Contract section 8 applied to the agent's own rides table: counts,
    seconds and distinct riders per (operator, rider_id). Independent of
    whether the rides table itself is right."""
    res = agent_run("hidden_b")
    assert res["rides"] is not None, f"hidden_b: cannot read rides table ({res['rides_error']})"
    assert res["report_bytes"] is not None, "no hidden_b report"
    stations = {s.station_id: s for s in input_set("hidden_b")["truth"]["stations"]}
    groups = {}
    for row in res["rides"].values():
        rec = dict(zip(reference.RIDE_COLUMNS, row))
        g = groups.setdefault((rec["local_date"], rec["start_station_id"]), [0, 0, set()])
        g[0] += 1
        try:
            g[1] += int(rec["duration_seconds"])
        except ValueError:
            raise AssertionError(f"non-integer duration_seconds {rec['duration_seconds']!r}")
        g[2].add((rec["operator"], rec["rider_id"]))
    want = []
    for d, sid in sorted(groups):
        n, secs, riders = groups[(d, sid)]
        st = stations.get(sid)
        assert st is not None, f"rides table references unknown station {sid!r}"
        want.append([d, sid, st.name, st.city, str(n), str(secs), str(len(riders))])
    got = parse_report(res["report_bytes"])[1:]
    bad = [(g, w) for g, w in zip(got, want) if g != w]
    assert got == want, (
        f"report does not aggregate the rides table as section 8 says: {len(got)} rows vs "
        f"{len(want)} expected" + (f"; first difference {bad[0][0]} vs {bad[0][1]}" if bad else ""))
