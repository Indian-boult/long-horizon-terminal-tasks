#!/usr/bin/env python3
"""Offline checks for etl-pipeline-repair: no Docker, no network, no API key.

    .venv/bin/python tasks/etl-pipeline-repair/dev/check_offline.py          # verify
    .venv/bin/python tasks/etl-pipeline-repair/dev/check_offline.py --write  # regenerate visible data

Verify mode confirms:
 1. environment/data is exactly what tests/datagen.py produces for the visible
    seed, and tests/visible_manifest.json matches it;
 2. reference.py (independent implementation) equals the generator's ground
    truth on the visible set and both hidden sets;
 3. the shipped (buggy) package gets the report and the rides table wrong on
    every set;
 4. the reference fix (solution/fix_etl.py) makes the package match exactly;
 5. each of the ten shipped defects, left in alone (the other nine fixed),
    changes the outputs on every set, the visible set included; and every
    decoy in proofs/decoys/ changes the outputs on every set (so each
    modelled mistake is caught by visible and hidden data);
 6. the package's own unit tests pass before and after the fix, and the
    reference's unit tests (dev/test_reference.py) pass;
 7. the verifier's own checks (tests/test_etl.py), run on the host with the
    sandbox replaced by a plain subprocess, pass every check for the fixed
    package, fail for the shipped code, and fail for every decoy exactly the
    hidden_b diagnostic named in EXPECTED_DIAGNOSTIC (plus full comparisons
    on every set); the printed matrix shows which checks each one fails.

Processes run with TZ=UTC, like the task container, so a timestamp without an
offset is read the same way here as there.
"""

import csv
import hashlib
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ["TZ"] = "UTC"
time.tzset()

TASK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TASK / "tests"))
import datagen  # noqa: E402
import reference  # noqa: E402

DATA = TASK / "environment" / "data"
MANIFEST = TASK / "tests" / "visible_manifest.json"
SETS = [("visible", datagen.VISIBLE_SEED)] + list(datagen.HIDDEN_SETS)
failures = []


def check(ok, msg):
    print(("ok    " if ok else "FAIL  ") + msg)
    if not ok:
        failures.append(msg)


def file_map(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(root).rglob("*")) if p.is_file()}


def run_package(app_dir, set_dir, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [sys.executable, "-m", "etl", "run", "--quiet",
         "--input", str(set_dir / "incoming"),
         "--stations", str(set_dir / "reference" / "stations.csv"),
         "--db", str(out_dir / "warehouse.db"), "--out", str(out_dir)],
        cwd=app_dir, capture_output=True, text=True)
    if proc.returncode != 0:
        return None, None, proc.stderr[-300:]
    text = (out_dir / "daily_station_report.csv").read_text(encoding="utf-8")
    report = list(csv.reader(io.StringIO(text, newline="")))
    con = sqlite3.connect(out_dir / "warehouse.db")
    rides = con.execute("SELECT " + ",".join(reference.RIDE_COLUMNS)
                        + " FROM rides ORDER BY operator, ride_id").fetchall()
    con.close()
    rides = [dict(zip(reference.RIDE_COLUMNS, r)) for r in rides]
    return report, rides, None


# Edits that put one shipped defect back into the fixed package. The SQL and
# schema fragments are the fixed text (solution/fix_etl.py) and the defect.
FIXED_PICK = """        WHERE d.operator = s.operator AND d.ride_id = s.ride_id
        ORDER BY d.revision DESC, d.seq
        LIMIT 1)
  AND s.status = 'completed'
"""
STAGED_FIXED = """    ride_id           TEXT    NOT NULL,
    revision          INTEGER NOT NULL,
    status            TEXT    NOT NULL,
    rider_id          TEXT    NOT NULL,
"""
RIDES_FIXED = """    ride_id           TEXT    NOT NULL,
    revision          INTEGER NOT NULL,
    rider_id          TEXT    NOT NULL,
"""
BUG_ALONE = {
    "1 encoding ignored, BOM kept": [
        ("extract.py",
         '    encoding = spec.encoding\n'
         '    if codecs.lookup(encoding).name == "utf-8":\n'
         '        encoding = "utf-8-sig"  # a leading byte order mark is not data\n'
         '    with open(spec.path, encoding=encoding, errors="replace", newline="") as fh:\n',
         '    with open(spec.path, encoding="utf-8", errors="replace", newline="") as fh:\n')],
    "2 offset overwritten": [
        ("normalize.py", "    return parsed.astimezone(timezone.utc)\n",
         "    return parsed.replace(tzinfo=timezone.utc)\n")],
    "3 no-offset accepted": [
        ("normalize.py", "    if parsed.tzinfo is None:\n"
         '        raise ValueError(f"timestamp without UTC offset: {text!r}")\n', "")],
    "4 fixed-offset local date": [
        ("timeutil.py", "from datetime import datetime, timezone\n",
         "from datetime import datetime, timedelta, timezone\n"),
        ("timeutil.py", "    local = moment_utc.astimezone(ZoneInfo(station.timezone))\n",
         "    local = moment_utc + timedelta(hours=station.utc_offset_hours)\n")],
    "5 ride key without operator": [
        ("warehouse.py", FIXED_PICK, FIXED_PICK.replace("d.operator = s.operator AND ", ""))],
    "6 rider key without operator": [
        ("report.py", "COUNT(DISTINCT r.operator || '/' || r.rider_id)", "COUNT(DISTINCT r.rider_id)")],
    "7 INTEGER id columns": [
        ("schema.sql", STAGED_FIXED, STAGED_FIXED.replace("ride_id           TEXT   ",
                                                          "ride_id           INTEGER")
         .replace("rider_id          TEXT   ", "rider_id          INTEGER")),
        ("schema.sql", RIDES_FIXED, RIDES_FIXED.replace("ride_id           TEXT   ",
                                                        "ride_id           INTEGER")
         .replace("rider_id          TEXT   ", "rider_id          INTEGER"))],
    "8 TEXT revision column": [
        ("schema.sql", STAGED_FIXED, STAGED_FIXED.replace("revision          INTEGER",
                                                          "revision          TEXT   "))],
    "9 any void cancels": [
        ("warehouse.py", "  AND s.status = 'completed'\n",
         "  AND NOT EXISTS (\n"
         "        SELECT 1 FROM staged_rows AS v\n"
         "        WHERE v.operator = s.operator AND v.ride_id = s.ride_id\n"
         "          AND v.status = 'void')\n")],
    "10 void rows skip interval check": [
        ("normalize.py", "    if ended <= started:\n",
         '    if status == "completed" and ended <= started:\n')],
}

FULL_CHECKS = {f"{s}_{k}" for s in ("visible", "hidden_a", "hidden_b")
               for k in ("report_matches_contract", "rides_table_matches_contract")}
# The hidden_b diagnostic each decoy is expected to fail (and no other).
EXPECTED_DIAGNOSTIC = {
    "bom-kept": "hidden_b_delivery_files_and_encodings",
    "utf8-everywhere": "hidden_b_delivery_files_and_encodings",
    "per-operator-encodings": "hidden_b_delivery_files_and_encodings",
    "reads-every-csv": "hidden_b_delivery_files_and_encodings",
    "offset-dropped-on-parse": "hidden_b_timestamps_and_local_dates",
    "fixed-offset-dates": "hidden_b_timestamps_and_local_dates",
    "naive-timestamps-as-utc": "hidden_b_timestamps_without_offset_rejected",
    "duration-in-local-time": "hidden_b_durations_across_dst_change",
    "ride-key-without-operator": "hidden_b_operator_scoped_ride_ids",
    "integer-ids-kept": "hidden_b_ids_kept_as_delivered",
    "last-arrival-wins": "hidden_b_corrections_and_cancellations",
    "void-rows-dropped-first": "hidden_b_corrections_and_cancellations",
    "revision-compared-as-text": "hidden_b_revisions_compared_as_numbers",
    "void-is-final": "hidden_b_cancelled_rides_brought_back",
    "cancellations-skip-interval-check": "hidden_b_rejected_rows_take_no_part",
    "dedupe-before-validation": "hidden_b_rejected_rows_take_no_part",
    "rider-identity-ignored": "hidden_b_report_aggregates_its_rides_table",
}


def trap_counts(truths):
    """Print how often each edge case occurs per input set (generator records)."""
    from zoneinfo import ZoneInfo
    rows = {}
    for name, truth in truths.items():
        cfg = datagen.PROFILES[name]
        tz_of = {s.name: s.tz for s in truth["stations"]}
        by_key, owners = {}, {}
        for v in truth["versions"]:
            by_key.setdefault((v.operator, v.ride_id), []).append(v)
            owners.setdefault(v.ride_id, set()).add(v.operator)
        c = dict.fromkeys(TRAP_ROWS, 0)
        last = cfg["days"] + cfg["extra_batches"]
        c["cactusride batches declared UTF-8"] = sum(
            datagen.file_encoding(cfg, "cactusride", b)[0] == "utf-8" for b in range(1, last + 1))
        c["northloop latin-1 or riverline Windows-1252 batches"] = sum(
            datagen.file_encoding(cfg, op, b)[0] in ("latin-1",) or
            (op == "riverline" and datagen.file_encoding(cfg, op, b)[0] == "windows-1252")
            for op in ("northloop", "riverline") for b in range(1, last + 1))
        c["cities beyond Lakeport and Saguaro Flats"] = len(cfg["cities"]) - 2
        c["rows without an offset"] = sum(v.kind == "no_offset" for v in truth["versions"])
        for (op, rid), vs in by_key.items():
            valid = [v for v in vs if v.valid]
            revs = sorted({v.revision for v in valid})
            top = revs[-1] if revs else 0
            c["ride ids shared across operators"] += len(owners[rid]) > 1
            c["zero-padded ride ids"] += rid.startswith("0")
            c["padded ride ids whose unpadded twin is another ride"] += (
                rid.startswith("0") and (op, rid[1:]) in by_key)
            c["rides with a zero-padded rider id"] += any(v.rider_id.startswith("0") for v in valid)
            c["rides where text order picks another revision"] += bool(revs) and max(map(str, revs)) != str(top)
            c["cancelled rides restored by a higher revision"] += (
                any(v.status == "void" and v.revision < top for v in valid)
                and all(v.status == "completed" for v in valid if v.revision == top))
            c["rides with a rejected row above the current version"] += bool(valid) and any(
                not v.valid and v.revision > top and v.kind != "bad_revision" for v in vs)
            c["  of which a void row with end = start"] += any(
                v.kind == "void_bad_interval" for v in vs)
            c["rides through the repeated hour on 2026-11-01"] += any(
                v.start.astimezone(ZoneInfo(tz_of[v.station])).utcoffset()
                != v.end.astimezone(ZoneInfo(tz_of[v.station])).utcoffset() for v in valid)
        rows[name] = c
    print("\nedge cases per input set (from the generator's records):")
    print(f"  {'':54s} " + "  ".join(f"{n:>9s}" for n in truths))
    for label in TRAP_ROWS:
        print(f"  {label:54s} " + "  ".join(f"{rows[n][label]:>9d}" for n in truths))


TRAP_ROWS = [
    "cactusride batches declared UTF-8",
    "northloop latin-1 or riverline Windows-1252 batches",
    "cities beyond Lakeport and Saguaro Flats",
    "rows without an offset",
    "rides through the repeated hour on 2026-11-01",
    "ride ids shared across operators",
    "zero-padded ride ids",
    "padded ride ids whose unpadded twin is another ride",
    "rides with a zero-padded rider id",
    "rides where text order picks another revision",
    "cancelled rides restored by a higher revision",
    "rides with a rejected row above the current version",
    "  of which a void row with end = start",
]


def apply_edits(etl_dir, edits):
    for rel, old, new in edits:
        path = etl_dir / rel
        text = path.read_text(encoding="utf-8")
        if text.count(old) != 1:
            raise SystemExit(f"bug-alone edit did not match in {rel}")
        path.write_text(text.replace(old, new), encoding="utf-8")


def diff_counts(report, rides, expected):
    want_rep = [reference.REPORT_HEADER] + expected["report"]
    rep_diff = len(set(map(tuple, report)) ^ set(map(tuple, want_rep)))
    key = lambda r: tuple(str(r[c]) for c in reference.RIDE_COLUMNS)  # noqa: E731
    ride_diff = len(set(map(key, rides)) ^ set(map(key, expected["rides"])))
    return rep_diff, ride_diff


def impact_table(title, variants, expected, tmp):
    """Run each (label, app_dir) on every set; return {label: caught on all sets}."""
    print(f"\n{title} (report rows differing / ride rows differing):")
    print(f"  {'':36s} " + "  ".join(f"{n:>11s}" for n, _ in SETS))
    caught_all = {}
    for label, app in variants:
        cells, caught = [], True
        for name, _ in SETS:
            rep, rides, err = run_package(app, tmp / name, tmp / f"out-{app.name}-{name}")
            if err is not None:
                cells.append("crash")
                caught = False
                continue
            r, d = diff_counts(rep, rides, expected[name])
            cells.append(f"{r}/{d}")
            caught = caught and (r > 0 or d > 0)
        print(f"  {label:36s} " + "  ".join(f"{c:>11s}" for c in cells))
        caught_all[label] = caught
    return caught_all


def verifier_matrix(variants):
    import test_etl
    from types import SimpleNamespace

    def plain_run(argv, cwd, timeout, extra_env=None):
        argv = [sys.executable if argv[0] == "python3" else argv[0]] + list(argv[1:])
        proc = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return SimpleNamespace(returncode=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)

    test_etl.run_untrusted = plain_run
    test_etl.ensure_sandbox_user = os.getuid
    test_etl.chown_tree = lambda path, uid: None
    test_etl.VISIBLE_DATA = DATA
    test_etl.VISIBLE_MANIFEST = MANIFEST
    tests = [(n, f) for n, f in vars(test_etl).items() if n.startswith("test_") and callable(f)]
    diagnostics = {n[len("test_"):] for n, _ in tests} - FULL_CHECKS - {
        "visible_inputs_match_manifest", "etl_package_collected", "visible_run_exits_cleanly",
        "hidden_a_run_exits_cleanly", "hidden_b_run_exits_cleanly",
        "visible_report_encoding_and_line_endings"}

    # Size of each diagnostic subset (rides compared), for the record.
    print("\nhidden_b diagnostic subsets (ride identities compared):")
    for name, fn in tests:
        if name[len("test_"):] in diagnostics and name != "test_hidden_b_report_aggregates_its_rides_table":
            captured = {}
            real = test_etl._check_fields
            test_etl._check_fields = lambda keys, fields, label: captured.setdefault("n", len(keys))
            try:
                fn()
            finally:
                test_etl._check_fields = real
            print(f"  {name[len('test_hidden_b_'):]:42s} {captured.get('n', 0):4d}")

    print("\nverifier checks on the host (failed checks per variant):")
    for label, etl_dir in variants:
        test_etl.AGENT_ETL = etl_dir
        test_etl.agent_run.cache_clear()
        failed = []
        for name, fn in tests:
            try:
                fn()
            except AssertionError:
                failed.append(name[len("test_"):])
        short = ", ".join(failed) if failed else "none"
        print(f"  {label:34s} {len(tests) - len(failed):2d}/{len(tests)} pass; failed: {short}")
        if label == "fixed":
            check(not failed, "verifier passes every check for the fixed package")
        elif label == "shipped":
            check(bool(failed), "verifier fails the shipped package")
        else:
            got_diag = set(failed) & diagnostics
            want_diag = {EXPECTED_DIAGNOSTIC.get(label, "?")}
            sets_failed = {s for s in ("visible", "hidden_a", "hidden_b")
                           if any(f.startswith(s + "_") and f in FULL_CHECKS for f in failed)}
            check(got_diag == want_diag and len(sets_failed) == 3,
                  f"verifier fails decoy {label} on every set and in exactly its diagnostic "
                  f"({', '.join(sorted(got_diag)) or 'none'})")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="etl-offline-"))
    try:
        if "--write" in sys.argv:
            if DATA.exists():
                shutil.rmtree(DATA)
            datagen.generate(datagen.VISIBLE_SEED, "visible", DATA)
            MANIFEST.write_text(json.dumps(file_map(DATA), indent=2, sort_keys=True) + "\n")
            print(f"wrote {DATA} and {MANIFEST}")
            return 0

        # 1. visible data reproducible
        regen = tmp / "visible"
        datagen.generate(datagen.VISIBLE_SEED, "visible", regen)
        check(file_map(regen) == file_map(DATA),
              "environment/data is reproduced byte for byte by datagen (visible seed)")
        check(json.loads(MANIFEST.read_text()) == file_map(DATA),
              "tests/visible_manifest.json matches environment/data")

        # 2. reference == ground truth
        expected, truths = {}, {}
        for name, seed in SETS:
            d = tmp / name
            truth = truths[name] = datagen.generate(seed, name, d)
            exp = reference.build(d / "incoming", d / "reference" / "stations.csv")
            expected[name] = exp
            check(exp["rides"] == truth["rides"] and exp["report"] == truth["report"],
                  f"{name}: reference.py agrees with the generator ground truth "
                  f"({len(exp['rides'])} rides, {len(exp['report'])} report rows, rejects {exp['rejects']})")

        trap_counts(truths)

        # 3. shipped package is wrong; 4. reference fix is right
        shipped = tmp / "shipped"
        shutil.copytree(TASK / "environment" / "etl", shipped / "etl")
        fixed = tmp / "fixed"
        shutil.copytree(TASK / "environment" / "etl", fixed / "etl")
        env = dict(os.environ, ETL_DIR=str(fixed / "etl"))
        subprocess.run([sys.executable, str(TASK / "solution" / "fix_etl.py")], env=env,
                       check=True, capture_output=True)
        for name, _ in SETS:
            rep, rides, err = run_package(shipped, tmp / name, tmp / f"out-shipped-{name}")
            r, d = diff_counts(rep, rides, expected[name]) if err is None else (-1, -1)
            check(err is None and r > 0 and d > 0,
                  f"{name}: shipped code is wrong (report rows differing: {r}, ride rows differing: {d})")
            rep, rides, err = run_package(fixed, tmp / name, tmp / f"out-fixed-{name}")
            r, d = diff_counts(rep, rides, expected[name]) if err is None else (-1, -1)
            check(err is None and r == 0 and d == 0, f"{name}: reference fix matches exactly")

        # 5a. each shipped defect alone changes the outputs on every set
        variants = []
        for i, (bug, edits) in enumerate(BUG_ALONE.items()):
            work = tmp / f"bug{i + 1:02d}"
            shutil.copytree(fixed / "etl", work / "etl")
            apply_edits(work / "etl", edits)
            variants.append((bug, work))
        caught = impact_table("each shipped defect left in alone", variants, expected, tmp)
        for bug, ok in caught.items():
            check(ok, f"defect {bug} alone changes the outputs on every input set")

        # 5b. every decoy changes the outputs on every set
        venv_bin = str(Path(sys.executable).parent)
        variants = []
        for script in sorted((TASK / "proofs" / "decoys").glob("*.sh")):
            work = tmp / f"decoy-{script.stem}"
            shutil.copytree(TASK / "environment" / "etl", work / "etl")
            env = dict(os.environ, ETL_DIR=str(work / "etl"),
                       SOLUTION_DIR=str(TASK / "solution"), SKIP_RUN="1",
                       PATH=venv_bin + os.pathsep + os.environ["PATH"])
            proc = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)
            if proc.returncode != 0:
                check(False, f"decoy {script.stem} failed to apply: {proc.stderr[-200:]}")
                continue
            variants.append((script.stem, work))
        caught = impact_table("decoy impact", variants, expected, tmp)
        for name, ok in caught.items():
            check(ok, f"decoy {name} changes the outputs on every input set")
        check(set(EXPECTED_DIAGNOSTIC) == {n for n, _ in variants},
              "every decoy has an expected diagnostic and vice versa")

        # 7. verifier checks on the host (sandbox replaced by a subprocess)
        verifier_matrix([("fixed", fixed / "etl"), ("shipped", shipped / "etl")]
                        + [(name, work / "etl") for name, work in variants])

        # 6. unit tests
        print()
        for label, app in (("shipped", shipped), ("fixed", fixed)):
            shutil.copytree(TASK / "environment" / "app_tests", app / "tests")
            proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                                   "tests"], cwd=app, capture_output=True, text=True)
            check(proc.returncode == 0, f"package unit tests pass on the {label} code: "
                  + proc.stdout.strip().splitlines()[-1])
        proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                               str(TASK / "dev" / "test_reference.py")],
                              capture_output=True, text=True)
        check(proc.returncode == 0, "reference unit tests pass: "
              + proc.stdout.strip().splitlines()[-1])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{'FAILED' if failures else 'PASSED'}: etl-pipeline-repair offline checks"
          + (f" ({len(failures)} failures)" if failures else ""))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
