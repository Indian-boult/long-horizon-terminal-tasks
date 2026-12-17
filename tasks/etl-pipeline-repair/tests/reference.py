"""Reference implementation of the Pedalway data contract (docs/DATA_CONTRACT.md).

Written from the contract alone, independently of both the shipped ETL code and
the data generator. The verifier calls build(input_dir, stations_csv) as root on
a root-owned copy of each input set and compares the agent's outputs with the
result. dev/check_offline.py confirms this module agrees with the generator's
ground truth on every input set.
"""

import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

UTC = timezone.utc

# Contract section 2: operator column names -> canonical fields, status values.
COLUMNS = {
    "northloop": {"ride_id": "ride_id", "rider_id": "rider_id",
                  "start_station": "start_station", "started_at": "started_at",
                  "ended_at": "ended_at", "revision": "revision", "status": "status"},
    "cactusride": {"trip_id": "ride_id", "member_id": "rider_id",
                   "station_name": "start_station", "start_time": "started_at",
                   "end_time": "ended_at", "rev": "revision", "state": "status"},
    "riverline": {"ride_id": "ride_id", "rider_id": "rider_id",
                  "start_station": "start_station", "started_at": "started_at",
                  "ended_at": "ended_at", "revision": "revision", "status": "status"},
}
STATUS = {
    "northloop": {"completed": "completed", "void": "void"},
    "cactusride": {"done": "completed", "cancelled": "void"},
    "riverline": {"completed": "completed", "void": "void"},
}
FIELDS = ["ride_id", "rider_id", "start_station", "started_at", "ended_at",
          "revision", "status"]
REPORT_HEADER = ["local_date", "station_id", "station_name", "city", "rides",
                 "ride_seconds", "unique_riders"]
RIDE_COLUMNS = ["operator", "ride_id", "revision", "rider_id", "start_station_id",
                "started_at_utc", "ended_at_utc", "duration_seconds", "local_date"]


def load_stations(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return {row["station_name"]: row for row in csv.DictReader(fh)}


def parse_ts(text):
    """Contract 3: ISO 8601 with seconds and Z or a numeric offset."""
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        raise ValueError("no offset")
    return dt.astimezone(UTC)


def read_batch_files(input_dir):
    """Yield (operator, decoded text) for every file listed in a manifest."""
    for bdir in sorted(Path(input_dir).iterdir()):
        manifest = bdir / "MANIFEST.json"
        if not bdir.is_dir() or not manifest.exists():
            continue
        meta = json.loads(manifest.read_text(encoding="utf-8"))
        for entry in meta["files"]:
            raw = (bdir / entry["file"]).read_bytes()
            text = raw.decode(entry["encoding"])
            if text.startswith("﻿"):
                text = text[1:]
            yield entry["operator"], text


def validate(op, row, stations):
    """Return (reason, None) for a rejected row, else (None, parsed)."""
    mapping = COLUMNS[op]
    vals = {}
    for col, canon in mapping.items():
        vals[canon] = (row.get(col) or "").strip()
    if any(vals[f] == "" for f in FIELDS):
        return "missing_field", None
    try:
        start = parse_ts(vals["started_at"])
        end = parse_ts(vals["ended_at"])
    except ValueError:
        return "bad_value", None
    rev_text = vals["revision"]
    if not rev_text.isdigit() or int(rev_text) < 1:
        return "bad_value", None
    if vals["status"] not in STATUS[op]:
        return "bad_value", None
    if vals["start_station"] not in stations:
        return "unknown_station", None
    if end <= start:
        return "bad_interval", None
    return None, {
        "operator": op, "ride_id": vals["ride_id"], "rider_id": vals["rider_id"],
        "station": stations[vals["start_station"]], "start": start, "end": end,
        "revision": int(rev_text), "status": STATUS[op][vals["status"]],
    }


def build(input_dir, stations_csv):
    stations = load_stations(stations_csv)
    rejects = {}
    current = {}
    for op, text in read_batch_files(input_dir):
        for row in csv.DictReader(io.StringIO(text, newline="")):
            reason, rec = validate(op, row, stations)
            if reason:
                rejects[reason] = rejects.get(reason, 0) + 1
                continue
            key = (rec["operator"], rec["ride_id"])
            if key not in current or rec["revision"] > current[key]["revision"]:
                current[key] = rec

    rides = []
    for key in sorted(current):
        rec = current[key]
        if rec["status"] == "void":
            continue
        st = rec["station"]
        rides.append({
            "operator": rec["operator"], "ride_id": rec["ride_id"],
            "revision": rec["revision"], "rider_id": rec["rider_id"],
            "start_station_id": st["station_id"],
            "started_at_utc": rec["start"].strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ended_at_utc": rec["end"].strftime("%Y-%m-%dT%H:%M:%SZ"),
            "duration_seconds": int((rec["end"] - rec["start"]).total_seconds()),
            "local_date": rec["start"].astimezone(ZoneInfo(st["timezone"])).date().isoformat(),
        })

    by_id = {s["station_id"]: s for s in stations.values()}
    groups = {}
    for r in rides:
        g = groups.setdefault((r["local_date"], r["start_station_id"]), [0, 0, set()])
        g[0] += 1
        g[1] += r["duration_seconds"]
        g[2].add((r["operator"], r["rider_id"]))
    report = []
    for d, sid in sorted(groups):
        n, secs, riders = groups[(d, sid)]
        s = by_id[sid]
        report.append([d, sid, s["station_name"], s["city"], str(n), str(secs),
                       str(len(riders))])
    return {"rides": rides, "report": report, "rejects": rejects}
