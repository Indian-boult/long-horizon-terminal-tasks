"""Seeded generator for the Pedalway ride feeds.

generate(seed, profile, out_dir) writes one complete input set:

    out_dir/reference/stations.csv
    out_dir/incoming/batch-NNNN/MANIFEST.json
    out_dir/incoming/batch-NNNN/<operator>_rides.csv

and returns the expected warehouse rows and report rows, computed from the
generator's own record of every ride version (by construction, not by parsing
the files). The verifier uses this module to build hidden input sets at
verification time; dev/check_offline.py uses it to confirm that the committed
visible data is reproduced byte for byte and that the independent reference
implementation (reference.py) agrees with this ground truth.

The module lives under tests/, so it is never part of the agent's image.
Standard library only; deterministic for a given (seed, profile).
"""

import csv
import io
import json
import random
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

UTC = timezone.utc
FIRST_DAY = date(2026, 10, 29)
# US daylight saving time ends on 2026-11-01 at 02:00 local time; in Chicago
# the hour 01:00-02:00 happens twice (06:00-07:00Z as CDT, 07:00-08:00Z as CST).
CHICAGO_FALL_BACK = datetime(2026, 11, 1, 7, 0, tzinfo=UTC)

CITIES = {
    "Lakeport": {"tz": "America/Chicago", "std_offset": -6, "prefix": "LKP"},
    "Saguaro Flats": {"tz": "America/Phoenix", "std_offset": -7, "prefix": "SGF"},
    # Only in hidden profiles: zones the visible data does not use.
    "Harbor Point": {"tz": "America/New_York", "std_offset": -5, "prefix": "HBP"},
    "Pine Ridge": {"tz": "America/Denver", "std_offset": -7, "prefix": "PNR"},
}

NAME_POOL = {
    "Lakeport": [
        "Lighthouse Pier", "Union Depot", "Maple & 5th", "Riverwalk East",
        "Old Mill Square", "North Beach", "Grain Exchange", "Cedar Commons",
        "Crème Bakery Corner", "Lakefront, South Gate", "Ferry Landing",
        "Brewers Row", "Zoë Park Annex", "Canal Street Locks",
    ],
    "Saguaro Flats": [
        "Plaza Fundación", "Café Alameda", "Señora Ranch Gate",
        "Old Adobe Market", "Canyon Station", "Desert Botanical",
        "Arroyo Bridge", "Peña Blanca Park", "Mesquite Yard", "Sol y Sombra",
        "Ocotillo Loop", "Tumbleweed Depot", "Jardín Norte", "Butte Overlook",
    ],
    "Harbor Point": [
        "Quay Steps", "Fishmarket Hall", "Lantern Row", "Pilot House",
        "Marina Gate", "Saltworks", "Bayside Café", "Customs Yard",
        "Shipwright Lane", "Tidewater Plaza",
    ],
    "Pine Ridge": [
        "Timber Exchange", "Aspen Commons", "Ridge Trailhead", "Piñon Gate",
        "Old Assay Office", "Granite Steps", "Elk Meadow", "Railyard North",
        "Switchback Park", "Larkspur Lane",
    ],
}

# Station names that are always included so every input set has accented
# names in every encoding in use, and a name with a comma.
ALWAYS = {
    "Lakeport": ["Crème Bakery Corner", "Lakefront, South Gate"],
    "Saguaro Flats": ["Plaza Fundación", "Café Alameda", "Señora Ranch Gate"],
    "Harbor Point": ["Bayside Café"],
    "Pine Ridge": ["Piñon Gate"],
}

UNKNOWN_STATIONS = ["Test Dock 0", "Depot (decommissioned)", "Warehouse Bay 3"]

# cities None = every city of the profile. revisions: "counter" numbers a
# ride's versions 1, 2, 3; "sparse" uses an edit counter that starts anywhere
# and jumps, so a ride can go from revision 8 to 12.
OPERATORS = {
    "northloop": {
        "cities": ["Lakeport"],
        "columns": [("ride_id", "ride_id"), ("rider_id", "rider_id"),
                    ("start_station", "start_station"), ("started_at", "started_at"),
                    ("ended_at", "ended_at"), ("revision", "revision"),
                    ("status", "status")],
        "status": {"completed": "completed", "void": "void"},
        "ts": "zulu",
        "newline": "\n",
        "revisions": "sparse",
    },
    "cactusride": {
        "cities": ["Saguaro Flats"],
        "columns": [("trip_id", "ride_id"), ("member_id", "rider_id"),
                    ("station_name", "start_station"), ("start_time", "started_at"),
                    ("end_time", "ended_at"), ("rev", "revision"), ("state", "status")],
        "status": {"completed": "done", "void": "cancelled"},
        "ts": "local",
        "newline": "\r\n",
        "revisions": "counter",
    },
    "riverline": {
        "cities": None,
        "columns": [("started_at", "started_at"), ("ride_id", "ride_id"),
                    ("rider_id", "rider_id"), ("start_station", "start_station"),
                    ("ended_at", "ended_at"), ("revision", "revision"),
                    ("status", "status")],
        "status": {"completed": "completed", "void": "void"},
        "ts": "local",
        "newline": "\n",
        "revisions": "counter",
    },
}

# Per profile: volumes and the rate of every edge case. The invalid_* maps
# give rows per operator for each kind of invalid row. "encodings" sets the
# batch where cactusride's export switches from Windows-1252 to UTF-8 and the
# batches where northloop declares latin-1 or riverline Windows-1252;
# riverline's UTF-8 files carry a byte order mark from bom_from_batch on.
PROFILES = {
    "visible": {
        "cities": ["Lakeport", "Saguaro Flats"],
        "rides": {"northloop": 320, "cactusride": 260, "riverline": 300},
        "stations_per_city": 8, "days": 6, "extra_batches": 2,
        "id_space": 900, "rider_space": 100, "bom_from_batch": 4,
        "p_boundary": 0.22, "p_correct": 0.13, "p_third": 0.3,
        "p_void": 0.04, "p_revive": 0.3, "p_resend_old": 0.35, "p_dup": 0.05,
        "p_pad_id": 0.05, "pad_pairs": 2, "p_pad_rider": 0.08,
        "fallback_rides": {"northloop": 2, "riverline": 2},
        "invalid_new": {"unknown_station": 1, "bad_interval": 1, "missing_rider": 1,
                        "bad_revision": 1, "bad_status": 1, "no_offset": 2},
        "invalid_corrections": {"void_bad_interval": 2, "unknown_station": 1,
                                "bad_interval": 1, "no_offset": 1, "bad_revision": 1},
        "encodings": {"cactusride_utf8_from": 6, "northloop_latin1": [],
                      "riverline_cp1252": []},
        "stray_file": True,
    },
    "hidden_a": {
        "cities": ["Lakeport", "Saguaro Flats", "Harbor Point"],
        "rides": {"northloop": 280, "cactusride": 300, "riverline": 260},
        "stations_per_city": 9, "days": 6, "extra_batches": 3,
        "id_space": 800, "rider_space": 90, "bom_from_batch": 2,
        "p_boundary": 0.25, "p_correct": 0.15, "p_third": 0.35,
        "p_void": 0.05, "p_revive": 0.35, "p_resend_old": 0.4, "p_dup": 0.06,
        "p_pad_id": 0.08, "pad_pairs": 4, "p_pad_rider": 0.1,
        "fallback_rides": {"northloop": 3, "riverline": 3},
        "invalid_new": {"unknown_station": 1, "bad_interval": 1, "missing_rider": 1,
                        "bad_revision": 1, "bad_status": 1, "no_offset": 3},
        "invalid_corrections": {"void_bad_interval": 3, "unknown_station": 1,
                                "bad_interval": 1, "no_offset": 2, "bad_revision": 1},
        "encodings": {"cactusride_utf8_from": 3, "northloop_latin1": [4],
                      "riverline_cp1252": []},
        "stray_file": True,
    },
    "hidden_b": {
        "cities": ["Lakeport", "Saguaro Flats", "Pine Ridge"],
        "rides": {"northloop": 260, "cactusride": 240, "riverline": 380},
        "stations_per_city": 10, "days": 6, "extra_batches": 4,
        "id_space": 2000, "rider_space": 80, "bom_from_batch": 5,
        "p_boundary": 0.3, "p_correct": 0.3, "p_third": 0.4,
        "p_void": 0.12, "p_revive": 0.6, "p_resend_old": 0.4, "p_dup": 0.08,
        "p_pad_id": 0.12, "pad_pairs": 6, "p_pad_rider": 0.12,
        "fallback_rides": {"northloop": 12, "riverline": 5},
        "invalid_new": {"unknown_station": 2, "bad_interval": 1, "missing_rider": 1,
                        "bad_revision": 1, "bad_status": 1, "no_offset": 4},
        "invalid_corrections": {"void_bad_interval": 6, "unknown_station": 3,
                                "bad_interval": 3, "no_offset": 2, "bad_revision": 1},
        "encodings": {"cactusride_utf8_from": 5, "northloop_latin1": [2, 7],
                      "riverline_cp1252": [3]},
        "stray_file": True,
    },
}

VISIBLE_SEED = 20261103
HIDDEN_SETS = [("hidden_a", 5501), ("hidden_b", 7713)]


@dataclass(frozen=True)
class Station:
    station_id: str
    name: str
    city: str
    tz: str
    std_offset: int


@dataclass
class Version:
    operator: str
    ride_id: str
    revision: int
    rider_id: str
    station: str          # station NAME as the operator exports it
    start: datetime       # aware UTC
    end: datetime         # aware UTC
    status: str           # completed | void
    batch: int
    valid: bool = True
    raw: dict | None = None   # string overrides for deliberately invalid rows
    kind: str = ""            # what makes an invalid row invalid
    position: tuple = ()      # (batch, data row) once written


def _observes_dst(tz):
    zone = ZoneInfo(tz)
    return (datetime(2026, 7, 1, tzinfo=zone).utcoffset()
            != datetime(2026, 12, 1, tzinfo=zone).utcoffset())


def _fmt_ts(op, dt, station_tz):
    if OPERATORS[op]["ts"] == "zulu":
        return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return dt.astimezone(ZoneInfo(station_tz)).isoformat(timespec="seconds")


def _naive_ts(op, dt, station_tz, sep):
    """The wall-clock time an export writes when it drops the offset."""
    if OPERATORS[op]["ts"] == "zulu":
        wall = dt.astimezone(UTC)
    else:
        wall = dt.astimezone(ZoneInfo(station_tz))
    return wall.strftime(f"%Y-%m-%d{sep}%H:%M:%S")


def _local_midnight_after(dt_utc, tz):
    local = dt_utc.astimezone(ZoneInfo(tz))
    nxt = datetime.combine(local.date() + timedelta(days=1), time(0, 0),
                           tzinfo=ZoneInfo(tz))
    return nxt.astimezone(UTC)


def _local_midnight_before(dt_utc, tz):
    local = dt_utc.astimezone(ZoneInfo(tz))
    cur = datetime.combine(local.date(), time(0, 0), tzinfo=ZoneInfo(tz))
    return cur.astimezone(UTC)


def _pick_stations(rng, cfg):
    stations = []
    for city in cfg["cities"]:
        info = CITIES[city]
        pool = [n for n in NAME_POOL[city] if n not in ALWAYS[city]]
        rng.shuffle(pool)
        names = ALWAYS[city] + pool[: cfg["stations_per_city"] - len(ALWAYS[city])]
        numbers = rng.sample(range(10, 99), len(names))
        for name, num in zip(names, numbers):
            stations.append(Station(f"{info['prefix']}-{num:02d}", name, city,
                                    info["tz"], info["std_offset"]))
    stations.sort(key=lambda s: s.station_id)
    return stations


def _start_time(rng, station, day, p_boundary):
    tz = ZoneInfo(station.tz)
    r = rng.random()
    if r < p_boundary:
        # Rides just after local midnight: the hour where a fixed offset or a
        # dropped offset moves the ride to the previous day.
        if _observes_dst(station.tz):
            local = datetime.combine(day, time(0, rng.randint(0, 59), rng.randint(0, 59)))
        else:
            local = datetime.combine(day, time(rng.randint(0, 6), rng.randint(0, 59),
                                               rng.randint(0, 59)))
    elif r < p_boundary + 0.08:
        local = datetime.combine(day, time(23, rng.randint(0, 59), rng.randint(0, 59)))
    else:
        local = datetime.combine(day, time(rng.randint(6, 22), rng.randint(0, 59),
                                           rng.randint(0, 59)))
    return local.replace(tzinfo=tz).astimezone(UTC)


def _first_revision(rng, op):
    if OPERATORS[op]["revisions"] == "sparse":
        return rng.randint(1, 8)
    return 1


def _next_revision(rng, op, revision):
    if OPERATORS[op]["revisions"] == "sparse":
        return revision + rng.randint(1, 5)
    return revision + 1


def _correction(rng, prev, stations_here, last_batch):
    nb = rng.randint(prev.batch, last_batch)
    rev = _next_revision(rng, prev.operator, prev.revision)
    kind = rng.choice(["shift", "shift", "station", "end"])
    tz = next(s.tz for s in stations_here if s.name == prev.station)
    if kind == "shift":
        if rng.random() < 0.6:
            # move the ride across a local midnight (either way)
            if rng.random() < 0.5:
                target = _local_midnight_after(prev.start, tz)
                delta = (target - prev.start) + timedelta(minutes=rng.randint(1, 50))
            else:
                target = _local_midnight_before(prev.start, tz)
                delta = (target - prev.start) - timedelta(minutes=rng.randint(1, 50))
        else:
            delta = timedelta(minutes=rng.choice([-1, 1]) * rng.randint(5, 90))
        return replace(prev, revision=rev, start=prev.start + delta,
                       end=prev.end + delta, batch=nb)
    if kind == "station":
        other = rng.choice([s for s in stations_here if s.name != prev.station])
        return replace(prev, revision=rev, station=other.name, batch=nb)
    return replace(prev, revision=rev,
                   end=prev.start + timedelta(seconds=rng.randint(120, 5400)), batch=nb)


def _rider(rng, cfg, op):
    n = rng.randint(1000, 1000 + cfg["rider_space"] - 1)
    if op == "cactusride" and rng.random() < cfg["p_pad_rider"]:
        # partner-programme members carry numeric, zero-padded ids
        return f"{n:06d}"
    return f"U{n}"


def _build_versions(rng, cfg, stations):
    by_city = {c: [s for s in stations if s.city == c] for c in cfg["cities"]}
    last_batch = cfg["days"] + cfg["extra_batches"]
    versions = []
    rides_by_op = {}
    for op in sorted(OPERATORS):
        n = cfg["rides"][op]
        n_fallback = cfg["fallback_rides"].get(op, 0)
        drawn = [str(i) for i in rng.sample(range(200000, 200000 + cfg["id_space"]),
                                            n + n_fallback)]
        ids, fallback_ids = drawn[:n], drawn[n:]
        if op == "cactusride":
            # Ids are opaque strings. Some trips carry a zero-padded id, and
            # some padded ids equal another trip's id without the zeros.
            ids = ["0" + i if rng.random() < cfg["p_pad_id"] else i for i in ids]
            unpadded = [i for i in ids if not i.startswith("0")]
            ids += ["0" + i for i in rng.sample(unpadded, cfg["pad_pairs"])]
        rides_by_op[op] = set(ids) | set(fallback_ids)
        cities = OPERATORS[op]["cities"] or cfg["cities"]
        for rid in ids:
            city = rng.choice(cities)
            st = rng.choice(by_city[city])
            day_index = rng.randrange(cfg["days"])
            day = FIRST_DAY + timedelta(days=day_index)
            start = _start_time(rng, st, day, cfg["p_boundary"])
            end = start + timedelta(seconds=rng.randint(120, 5400))
            batch = min(day_index + 1 + rng.randint(0, 1), last_batch)
            v = Version(op, rid, _first_revision(rng, op), _rider(rng, cfg, op), st.name,
                        start, end, "completed", batch)
            versions.append(v)

            # Later revisions: corrections and cancellations.
            chain = [v]
            if rng.random() < cfg["p_correct"]:
                n_extra = 2 if rng.random() < cfg["p_third"] else 1
                void_last = rng.random() < cfg["p_void"] * 3
            elif rng.random() < cfg["p_void"]:
                n_extra, void_last = 1, True
            else:
                n_extra, void_last = 0, False
            for k in range(n_extra):
                prev = chain[-1]
                if k == n_extra - 1 and void_last:
                    nv = replace(prev, revision=_next_revision(rng, op, prev.revision),
                                 status="void", batch=rng.randint(prev.batch, last_batch))
                else:
                    nv = _correction(rng, prev, by_city[city], last_batch)
                chain.append(nv)
                versions.append(nv)
            if chain[-1].status == "void" and rng.random() < cfg["p_revive"]:
                # The cancellation is withdrawn: a later, higher revision
                # restores the ride.
                void = chain[-1]
                nv = replace(chain[-2], revision=_next_revision(rng, op, void.revision),
                             status="completed", batch=rng.randint(void.batch, last_batch))
                chain.append(nv)
                versions.append(nv)
            # Re-send of an older revision after the newest one arrived.
            if len(chain) > 1 and rng.random() < cfg["p_resend_old"]:
                old = rng.choice(chain[:-1])
                nb = rng.randint(chain[-1].batch, last_batch)
                versions.append(replace(old, batch=nb))

        # Rides through Chicago's repeated hour on 2026-11-01: they start
        # before the clocks go back and end after it.
        for rid in fallback_ids:
            st = rng.choice(by_city["Lakeport"])
            start = CHICAGO_FALL_BACK - timedelta(seconds=rng.randint(300, 2700))
            end = CHICAGO_FALL_BACK + timedelta(seconds=rng.randint(60, 2400))
            versions.append(Version(op, rid, _first_revision(rng, op), _rider(rng, cfg, op),
                                    st.name, start, end, "completed",
                                    min(4 + rng.randint(0, 1), last_batch)))
    return versions, rides_by_op, last_batch


def _add_noise(rng, cfg, versions, rides_by_op, stations, last_batch):
    # Exact duplicates (same identity, same revision, same content).
    dups = []
    for v in versions:
        if rng.random() < cfg["p_dup"]:
            dups.append(replace(v, batch=rng.randint(v.batch, last_batch)))
    versions.extend(dups)

    by_city = {c: [s for s in stations if s.city == c] for c in cfg["cities"]}
    tz_by_name = {s.name: s.tz for s in stations}
    invalid = []
    for op in sorted(OPERATORS):
        city = (OPERATORS[op]["cities"] or cfg["cities"])[0]
        used = rides_by_op[op]
        free = [str(i) for i in range(200000, 200000 + cfg["id_space"]) if str(i) not in used]
        for kind, count in cfg["invalid_new"].items():
            for _ in range(count):
                rid = rng.choice(free)
                free.remove(rid)
                st = rng.choice(by_city[city])
                day = FIRST_DAY + timedelta(days=rng.randrange(cfg["days"]))
                start = _start_time(rng, st, day, 0.0)
                v = Version(op, rid, _first_revision(rng, op), _rider(rng, cfg, op), st.name,
                            start, start + timedelta(minutes=12), "completed",
                            rng.randint(1, last_batch), valid=False, raw={}, kind=kind)
                _make_invalid(rng, v, kind, st.tz)
                invalid.append(v)
        # Invalid corrections of real rides. They are rejected, so the
        # previous revision stays current; a cancellation row that fails
        # validation cancels nothing.
        current = {}
        for v in versions:
            if v.operator == op and v.valid:
                if v.ride_id not in current or v.revision > current[v.ride_id].revision:
                    current[v.ride_id] = v
        candidates = sorted(rid for rid, v in current.items() if v.status == "completed")
        for kind, count in cfg["invalid_corrections"].items():
            for _ in range(count):
                rid = rng.choice(candidates)
                candidates.remove(rid)
                cur = current[rid]
                v = replace(cur, revision=_next_revision(rng, op, cur.revision),
                            batch=rng.randint(cur.batch, last_batch),
                            valid=False, raw={}, kind=kind)
                _make_invalid(rng, v, kind, tz_by_name[cur.station])
                invalid.append(v)
    versions.extend(invalid)


def _make_invalid(rng, v, kind, station_tz):
    if kind == "unknown_station":
        v.station = rng.choice(UNKNOWN_STATIONS)
    elif kind == "bad_interval":
        v.end = v.start - timedelta(minutes=rng.randint(1, 30))
    elif kind == "void_bad_interval":
        # a cancellation sent with end = start: not a valid interval
        v.status = "void"
        v.end = v.start
    elif kind == "missing_rider":
        v.raw["rider_id"] = ""
    elif kind == "bad_revision":
        v.raw["revision"] = rng.choice(["0", "two", "-1", "1.5"])
    elif kind == "bad_status":
        v.raw["status"] = rng.choice(["lost", "pending"])
    elif kind == "no_offset":
        sep = rng.choice([" ", "T"])
        v.raw["started_at"] = _naive_ts(v.operator, v.start, station_tz, sep)
        if rng.random() < 0.5:
            v.raw["ended_at"] = _naive_ts(v.operator, v.end, station_tz, sep)
    else:
        raise ValueError(kind)


def _row_strings(v, station_tz):
    op = OPERATORS[v.operator]
    values = {
        "ride_id": v.ride_id,
        "rider_id": v.rider_id,
        "start_station": v.station,
        "started_at": _fmt_ts(v.operator, v.start, station_tz),
        "ended_at": _fmt_ts(v.operator, v.end, station_tz),
        "revision": str(v.revision),
        "status": op["status"][v.status],
    }
    if v.raw:
        values.update(v.raw)
    return values


def file_encoding(cfg, op, batch):
    """(codec name declared in the manifest, whether a BOM is written)."""
    enc = cfg["encodings"]
    if op == "northloop":
        return ("latin-1" if batch in enc["northloop_latin1"] else "utf-8"), False
    if op == "cactusride":
        return ("utf-8" if batch >= enc["cactusride_utf8_from"] else "windows-1252"), False
    if batch in enc["riverline_cp1252"]:
        return "windows-1252", False
    return "utf-8", batch >= cfg["bom_from_batch"]


def _write_files(rng, cfg, versions, stations, out_dir, last_batch):
    out_dir = Path(out_dir)
    ref = out_dir / "reference"
    ref.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["station_id", "station_name", "city", "timezone", "utc_offset_hours"])
    for s in stations:
        w.writerow([s.station_id, s.name, s.city, s.tz, s.std_offset])
    (ref / "stations.csv").write_bytes(buf.getvalue().encode("utf-8"))

    tz_by_name = {s.name: s.tz for s in stations}
    city_tz = {c: CITIES[c]["tz"] for c in cfg["cities"]}
    incoming = out_dir / "incoming"
    for b in range(1, last_batch + 1):
        bdir = incoming / f"batch-{b:04d}"
        bdir.mkdir(parents=True, exist_ok=True)
        files = []
        for op in sorted(OPERATORS):
            rows = [v for v in versions if v.operator == op and v.batch == b]
            if not rows:
                continue
            rng.shuffle(rows)
            spec = OPERATORS[op]
            home_tz = city_tz[(spec["cities"] or cfg["cities"])[0]]
            buf = io.StringIO()
            w = csv.writer(buf, lineterminator=spec["newline"])
            w.writerow([col for col, _ in spec["columns"]])
            for i, v in enumerate(rows, start=1):
                v.position = (b, i)
                vals = _row_strings(v, tz_by_name.get(v.station, home_tz))
                # Some exports pad values with spaces; the contract trims them.
                if op == "riverline" and rng.random() < 0.05:
                    vals["start_station"] = vals["start_station"] + " "
                w.writerow([vals[canon] for _, canon in spec["columns"]])
            encoding, bom = file_encoding(cfg, op, b)
            data = buf.getvalue().encode(encoding)
            if bom:
                data = b"\xef\xbb\xbf" + data
            name = f"{op}_rides.csv"
            (bdir / name).write_bytes(data)
            files.append({"file": name, "operator": op, "encoding": encoding,
                          "rows": len(rows)})
        if cfg["stray_file"] and b == last_batch - 1:
            # An aborted export left in the batch directory. It is not listed in
            # the manifest, so it is not part of the batch.
            src = [v for v in versions if v.operator == "northloop" and v.valid][:12]
            buf = io.StringIO()
            w = csv.writer(buf, lineterminator="\n")
            w.writerow([col for col, _ in OPERATORS["northloop"]["columns"]])
            for v in src:
                bogus = replace(v, revision=v.revision + 7, status="void")
                vals = _row_strings(bogus, city_tz["Lakeport"])
                w.writerow([vals[canon] for _, canon in OPERATORS["northloop"]["columns"]])
            (bdir / "northloop_rides.partial.csv").write_bytes(buf.getvalue().encode("utf-8"))
        manifest = {"batch": f"batch-{b:04d}",
                    "exported_at": (datetime(2026, 10, 29, 23, 30, tzinfo=UTC)
                                    + timedelta(days=b)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "files": files}
        (bdir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n")


def expected_from_versions(versions, stations):
    """Ground truth by construction: rides table rows and report rows."""
    by_name = {s.name: s for s in stations}
    current = {}
    for v in versions:
        if not v.valid:
            continue
        key = (v.operator, v.ride_id)
        if key not in current or v.revision > current[key].revision:
            current[key] = v
    rides = []
    for (op, rid), v in sorted(current.items()):
        if v.status == "void":
            continue
        st = by_name[v.station]
        local_date = v.start.astimezone(ZoneInfo(st.tz)).date().isoformat()
        rides.append({
            "operator": op, "ride_id": rid, "revision": v.revision,
            "rider_id": v.rider_id, "start_station_id": st.station_id,
            "started_at_utc": v.start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ended_at_utc": v.end.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "duration_seconds": int((v.end - v.start).total_seconds()),
            "local_date": local_date,
        })
    groups = {}
    for r in rides:
        g = groups.setdefault((r["local_date"], r["start_station_id"]),
                              {"rides": 0, "secs": 0, "riders": set()})
        g["rides"] += 1
        g["secs"] += r["duration_seconds"]
        g["riders"].add((r["operator"], r["rider_id"]))
    by_id = {s.station_id: s for s in stations}
    report = []
    for (d, sid) in sorted(groups):
        g = groups[(d, sid)]
        s = by_id[sid]
        report.append([d, sid, s.name, s.city, str(g["rides"]), str(g["secs"]),
                       str(len(g["riders"]))])
    return rides, report


def generate(seed, profile, out_dir):
    cfg = PROFILES[profile]
    rng = random.Random(f"{profile}:{seed}")
    stations = _pick_stations(rng, cfg)
    versions, rides_by_op, last_batch = _build_versions(rng, cfg, stations)
    _add_noise(rng, cfg, versions, rides_by_op, stations, last_batch)
    _write_files(rng, cfg, versions, stations, out_dir, last_batch)
    rides, report = expected_from_versions(versions, stations)
    return {"rides": rides, "report": report, "versions": versions, "stations": stations}


if __name__ == "__main__":
    import sys
    out = generate(int(sys.argv[2]), sys.argv[1], sys.argv[3])
    print(f"{len(out['rides'])} rides, {len(out['report'])} report rows")
