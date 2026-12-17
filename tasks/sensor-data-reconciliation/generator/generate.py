#!/usr/bin/env python3
"""Generate the sensor exports, registry, maintenance log and hidden truth.

Run inside the task's base image so the time zone database matches the one the
agent and the verifier see:

    generator/run.sh

Outputs (relative to the task directory):
    environment/data/...      inputs shipped in the image under /app/data
    tests/truth.csv.gz        hidden ground truth, one line per counted reading
    tests/inputs.sha256       hidden manifest of every input file
    generator/data-stats.json counts quoted in the README

How the truth is built. Each sensor samples on its own clock every 15 minutes
("stamped" times on a 15-minute grid). Some sensor clocks run ahead or behind
until the gateway syncs them; the true instant of a reading is the stamped time
minus the skew measured at the next sync. A physical model gives the true
temperature and humidity at each site at the true instant. The sensor's raw
reading is the true value minus the calibration offset in force, converted to
the unit of the firmware in force and rounded to the precision the exporter
writes. The truth for a counted reading is then recomputed from that rounded
raw string with exact rational arithmetic (unit conversion plus offset), so a
correct pipeline can reproduce it exactly from the inputs. Readings that are
missing, duplicated or outside every registry interval never enter the truth.
"""

import gzip
import hashlib
import io
import json
import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_EVEN, Decimal
from fractions import Fraction
from pathlib import Path
from zoneinfo import ZoneInfo

SEED = 20260317
TASK = Path(__file__).resolve().parent.parent
DATA = TASK / "environment" / "data"
TESTS = TASK / "tests"

UTC = timezone.utc
START = datetime(2026, 3, 1, tzinfo=UTC)
END = datetime(2026, 4, 10, tzinfo=UTC)  # exclusive, in stamped (sensor) time
STEP = timedelta(minutes=15)


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def z(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------
# Sites
# --------------------------------------------------------------------------
@dataclass
class Site:
    site_id: str
    name: str
    tz: str
    base_t: float      # degC at the start of the window
    trend_t: float     # degC per day
    amp_t: float       # diurnal half range, degC
    base_rh: float     # percent


SITES = [
    Site("S01", "Harbor North", "Europe/Berlin", 5.5, 0.12, 4.0, 74.0),
    Site("S02", "Ridge Station", "America/Denver", 3.0, 0.15, 7.5, 46.0),
    Site("S03", "Delta Farm", "Asia/Kolkata", 27.0, 0.10, 5.5, 58.0),
    Site("S04", "South Vineyard", "Australia/Adelaide", 22.0, -0.12, 6.0, 52.0),
    Site("S05", "Coastal Lab", "UTC", 9.0, 0.06, 2.5, 81.0),
    Site("S06", "Bay Depot", "America/St_Johns", -1.5, 0.11, 3.5, 77.0),
    Site("S07", "Fjord Point", "Pacific/Auckland", 18.5, -0.10, 4.5, 70.0),
    Site("S08", "Lake Camp", "Europe/London", 7.0, 0.10, 3.8, 79.0),
]
SITE = {s.site_id: s for s in SITES}


# --------------------------------------------------------------------------
# Sensors and registry
# --------------------------------------------------------------------------
@dataclass
class Registration:
    device_id: str
    serial: str
    site_id: str
    valid_from: datetime
    valid_to: datetime | None


REGISTRY = [
    Registration("D-01", "SN-1001", "S01", ts("2026-01-12T09:00:00Z"), None),
    Registration("D-02", "SN-1002", "S01", ts("2026-01-12T09:30:00Z"), None),
    Registration("D-03", "SN-1003", "S02", ts("2026-01-20T16:00:00Z"), None),
    Registration("D-04", "SN-1004", "S02", ts("2026-01-20T16:30:00Z"), ts("2026-04-02T12:00:00Z")),
    Registration("D-05", "SN-1005", "S03", ts("2026-02-02T04:00:00Z"), None),
    Registration("D-06", "SN-1006", "S04", ts("2026-02-03T01:00:00Z"), None),
    Registration("D-07", "SN-1007", "S03", ts("2026-02-02T04:30:00Z"), ts("2026-03-17T06:00:00Z")),
    Registration("D-08", "SN-1008", "S04", ts("2026-02-03T01:30:00Z"), None),
    Registration("D-09", "SN-1009", "S05", ts("2026-02-10T10:00:00Z"), None),
    Registration("D-10", "SN-1010", "S05", ts("2026-02-10T10:30:00Z"), None),
    Registration("D-11", "SN-1011", "S06", ts("2026-02-14T13:00:00Z"), None),
    Registration("D-12", "SN-1012", "S07", ts("2026-02-16T22:00:00Z"), None),
    Registration("D-13", "SN-1013", "S07", ts("2026-02-16T22:30:00Z"), None),
    Registration("D-14", "SN-1014", "S08", ts("2026-02-18T11:00:00Z"), None),
    Registration("D-15", "SN-1015", "S08", ts("2026-02-18T11:30:00Z"), None),
    Registration("D-16", "SN-1007", "S05", ts("2026-03-18T10:00:00Z"), None),
    Registration("D-07", "SN-1016", "S02", ts("2026-03-20T00:00:00Z"), None),
]

# Device id each serial reports under (the id configured on the sensor), by
# true time. Bench and storeroom periods report too; those readings fall
# outside every registry interval and must be discarded.
REPORTS_AS = {f"SN-10{i:02d}": [(START, END, f"D-{i:02d}")] for i in range(1, 16)}
REPORTS_AS["SN-1007"] = [(START, ts("2026-03-18T10:00:00Z"), "D-07"),
                         (ts("2026-03-18T10:00:00Z"), END, "D-16")]
REPORTS_AS["SN-1016"] = [(ts("2026-03-19T12:00:00Z"), END, "D-07")]

OFF_SITE = {
    "SN-1007": [(ts("2026-03-17T06:00:00Z"), ts("2026-03-18T10:00:00Z"), "bench")],
    "SN-1016": [(ts("2026-03-19T12:00:00Z"), ts("2026-03-20T00:00:00Z"), "bench")],
    "SN-1004": [(ts("2026-04-02T12:00:00Z"), END, "store")],
}

# --------------------------------------------------------------------------
# Firmware: inventory at the start, then events logged in site-local time.
# --------------------------------------------------------------------------
INVENTORY = {
    "SN-1001": ("1.9.4", START), "SN-1002": ("1.10.1", START), "SN-1003": ("1.8.2", START),
    "SN-1004": ("1.9.4", START), "SN-1005": ("1.10.0", START), "SN-1006": ("1.9.7", START),
    "SN-1007": ("1.9.4", START), "SN-1008": ("1.10.3", START), "SN-1009": ("1.9.4", START),
    "SN-1010": ("1.8.2", START), "SN-1011": ("1.9.4", START), "SN-1012": ("1.9.7", START),
    "SN-1013": ("1.10.1", START), "SN-1014": ("1.9.4", START), "SN-1015": ("1.10.0", START),
    "SN-1016": ("1.10.3", ts("2026-03-19T12:00:00Z")),
}

# (serial, local wall time at the site where installed, from, to, note)
FIRMWARE_EVENTS = [
    ("SN-1001", "2026-03-10T09:05:00", "1.9.4", "1.10.1", ""),
    ("SN-1003", "2026-03-05T04:10:00", "1.8.2", "1.9.4", ""),
    ("SN-1003", "2026-03-24T09:20:00", "1.9.4", "1.10.2", ""),
    ("SN-1006", "2026-03-15T13:10:00", "1.9.7", "1.10.0", ""),
    ("SN-1006", "2026-04-07T10:34:00", "1.10.0", "1.10.3", ""),
    ("SN-1007", "2026-03-19T14:26:00", "1.9.4", "1.10.1", ""),
    ("SN-1009", "2026-04-01T09:50:00", "1.9.4", "1.10.3", ""),
    ("SN-1011", "2026-03-12T16:35:00", "1.9.4", "1.10.1", ""),
    ("SN-1012", "2026-03-09T11:40:00", "1.9.7", "1.10.1", ""),
    ("SN-1012", "2026-03-21T15:18:00", "1.10.1", "1.9.7", "rollback after radio resets"),
    ("SN-1012", "2026-04-08T10:05:00", "1.9.7", "1.10.3", ""),
    ("SN-1014", "2026-03-30T11:20:00", "1.9.4", "1.10.0", ""),
]

# --------------------------------------------------------------------------
# Clock syncs (UTC). skew > 0: the sensor clock was ahead. A sync corrects the
# readings stamped after the serial's previous sync up to this sync.
# --------------------------------------------------------------------------
CLOCKSYNCS = [
    ("SN-1002", ts("2026-03-06T12:07:00Z"), 41),
    ("SN-1002", ts("2026-03-20T08:52:00Z"), 18),
    ("SN-1002", ts("2026-04-03T16:22:00Z"), -25),
    ("SN-1005", ts("2026-03-15T06:37:00Z"), 73),
    ("SN-1011", ts("2026-03-28T13:13:00Z"), 29),
    ("SN-1013", ts("2026-03-13T03:38:00Z"), -48),
    ("SN-1013", ts("2026-04-01T21:19:00Z"), 55),
    ("SN-1015", ts("2026-03-25T10:07:00Z"), 90),
]

# --------------------------------------------------------------------------
# Calibrations (UTC) and voids.
# --------------------------------------------------------------------------
CALIBRATIONS = [
    ("CAL-0001", ts("2026-03-04T10:20:00Z"), "SN-1001", {"temp": ("+0.35", "C")}),
    ("CAL-0002", ts("2026-03-06T15:00:00Z"), "SN-1003", {"temp": ("+0.40", "C"), "rh": ("-2.0", "%")}),
    ("CAL-0003", ts("2026-03-08T00:00:00Z"), "SN-1006", {"rh": ("+1.5", "%")}),
    ("CAL-0004", ts("2026-03-09T12:00:00Z"), "SN-1007", {"temp": ("+0.60", "C")}),
    ("CAL-0005", ts("2026-03-11T07:52:00Z"), "SN-1005", {"temp": ("-0.90", "F")}),
    ("CAL-0006", ts("2026-03-13T09:40:00Z"), "SN-1012", {"temp": ("+0.80", "C")}),
    ("CAL-0007", ts("2026-03-15T18:06:00Z"), "SN-1011", {"temp": ("-0.30", "C")}),
    ("CAL-0008", ts("2026-03-17T11:25:00Z"), "SN-1014", {"temp": ("+1.35", "F"), "rh": ("+2.5", "%")}),
    ("CAL-0009", ts("2026-03-20T09:30:00Z"), "SN-1003", {"temp": ("+0.25", "C")}),
    ("CAL-0010", ts("2026-03-21T10:00:00Z"), "SN-1016", {"temp": ("+0.20", "C")}),
    ("CAL-0011", ts("2026-03-22T14:10:00Z"), "SN-1013", {"temp": ("-0.45", "C")}),
    ("CAL-0012", ts("2026-03-24T07:08:00Z"), "SN-1015", {"rh": ("+3.0", "%")}),
    ("CAL-0013", ts("2026-03-26T00:00:00Z"), "SN-1008", {"temp": ("+1.80", "F")}),
    ("CAL-0014", ts("2026-03-28T06:00:00Z"), "SN-1001", {"temp": ("+0.00", "C")}),
    ("CAL-0015", ts("2026-03-30T18:00:00Z"), "SN-1011", {"temp": ("-0.30", "C")}),
    ("CAL-0016", ts("2026-04-02T08:30:00Z"), "SN-1013", {"temp": ("-0.15", "C")}),
    ("CAL-0017", ts("2026-04-03T12:00:00Z"), "SN-1009", {"rh": ("-1.0", "%")}),
]
VOIDS = [
    (ts("2026-03-23T08:00:00Z"), "SN-1012", "CAL-0006", "reference thermometer found out of tolerance"),
    (ts("2026-04-06T09:30:00Z"), "SN-1015", "CAL-0012", "entered against the wrong sensor"),
    (ts("2026-04-08T10:00:00Z"), "SN-1013", "CAL-0016", "technician applied a stale reference value"),
]
VOIDED = {cal_id for _, _, cal_id, _ in VOIDS}

FIXED_OUTAGES = [
    # Covers the whole local day 2026-03-25 at S06 (America/St_Johns, UTC-2:30
    # after 03-08), so S06 has no rows for that date.
    ("SN-1011", ts("2026-03-24T22:00:00Z"), ts("2026-03-26T06:00:00Z")),
]


def offset_fraction(value, unit):
    v = Fraction(Decimal(value))
    if unit == "F":
        return v * Fraction(5, 9)   # a temperature difference
    return v


def active_offset(serial, metric, t):
    off = Fraction(0)
    for cal_id, when, s, d in sorted(CALIBRATIONS, key=lambda c: c[1]):
        if cal_id in VOIDED:
            continue
        if s == serial and metric in d and when <= t:
            off = offset_fraction(*d[metric])
    return off


def registration_of_serial(serial, t):
    for r in REGISTRY:
        if r.serial == serial and r.valid_from <= t and (r.valid_to is None or t < r.valid_to):
            return r
    return None


def firmware_events_utc():
    """[(serial, utc instant, local text, from, to, note)] sorted by instant."""
    out = []
    for serial, local_text, v0, v1, note in FIRMWARE_EVENTS:
        naive = datetime.fromisoformat(local_text)
        hits = []
        for r in REGISTRY:
            if r.serial != serial:
                continue
            tz = ZoneInfo(SITE[r.site_id].tz)
            aware = naive.replace(tzinfo=tz)
            # No event in a skipped or repeated local hour.
            assert aware.astimezone(UTC).astimezone(tz).replace(tzinfo=None) == naive
            assert naive.replace(tzinfo=tz, fold=1).utcoffset() == aware.utcoffset()
            inst = aware.astimezone(UTC)
            if r.valid_from + timedelta(days=1) <= inst and (r.valid_to is None or inst + timedelta(days=1) < r.valid_to):
                hits.append(inst)
        assert len(hits) == 1, (serial, local_text, hits)
        out.append((serial, hits[0], local_text, v0, v1, note))
    out.sort(key=lambda e: e[1])
    return out


FW_EVENTS = firmware_events_utc()


def firmware_at(serial, t):
    ver, since = INVENTORY[serial]
    assert t >= since, (serial, t)
    for s, inst, _lt, v0, v1, _n in FW_EVENTS:
        if s == serial and inst <= t:
            assert ver == v0, (serial, ver, v0)
            ver = v1
    return ver


def vkey(ver):
    return tuple(int(p) for p in ver.split("."))


def temp_in_c(ver):
    return vkey(ver) >= (1, 10, 0)


def rh_in_pct(ver):
    # 1.10.0 shipped with degC but still wrote humidity as a fraction; the
    # release notes list this as a known issue fixed in 1.10.1.
    return vkey(ver) >= (1, 10, 1)


def skew_seconds(serial, stamped):
    prev = None
    for s, when, skew in sorted(CLOCKSYNCS, key=lambda c: c[1]):
        if s != serial:
            continue
        if (prev is None or stamped > prev) and stamped <= when:
            return skew
        prev = when
    return 0


def reports_as(serial, t):
    for a, b, dev in REPORTS_AS[serial]:
        if a <= t < b:
            return dev
    return None


def location(serial, t):
    for a, b, kind in OFF_SITE.get(serial, []):
        if a <= t < b:
            return (kind, None)
    r = registration_of_serial(serial, t)
    return ("site", r.site_id) if r else None


def registry_lookup(device_id, t):
    for r in REGISTRY:
        if r.device_id == device_id and r.valid_from <= t and (r.valid_to is None or t < r.valid_to):
            return r
    return None


# --------------------------------------------------------------------------
# Physical model
# --------------------------------------------------------------------------
def build_weather(rng):
    n = int((END - START) / STEP) + 4
    out = {}
    for s in SITES:
        w, series = 0.0, []
        for _ in range(n):
            w = 0.985 * w + rng.gauss(0.0, 0.12)
            series.append(w)
        out[s.site_id] = series
    return out


def true_values(site, weather, i, t, sensor_noise):
    local = t.astimezone(ZoneInfo(site.tz))
    hour = local.hour + local.minute / 60.0 + local.second / 3600.0
    day = (t - START).total_seconds() / 86400.0
    temp = (site.base_t + site.trend_t * day
            + site.amp_t * math.sin(2 * math.pi * (hour - 9.0) / 24.0)
            + weather[site.site_id][i] + sensor_noise[0])
    rh = site.base_rh - 2.2 * (temp - site.base_t - site.trend_t * day) + sensor_noise[1]
    rh = min(97.0, max(9.0, rh))
    return temp, rh


def indoor_values(kind, t, rng):
    hour = t.hour + t.minute / 60.0
    if kind == "bench":
        return 23.5 + 0.8 * math.sin(2 * math.pi * (hour - 14) / 24) + rng.gauss(0, 0.1), 34.0 + rng.gauss(0, 0.8)
    return 16.0 + rng.gauss(0, 0.1), 61.0 + rng.gauss(0, 0.8)


def q(value, places):
    exp = Decimal(1).scaleb(-places)
    d = Decimal(repr(value)).quantize(exp, rounding=ROUND_HALF_EVEN)
    if d == 0:
        d = abs(d)
    return f"{d:.{places}f}"


def raw_reading(temp_c, rh_pct, ver, off_t, off_h):
    rt = temp_c - float(off_t)
    rh = rh_pct - float(off_h)
    traw = q(rt, 2) if temp_in_c(ver) else q(rt * 9.0 / 5.0 + 32.0, 1)
    hraw = q(rh, 1) if rh_in_pct(ver) else q(rh / 100.0, 4)
    return traw, hraw


def canonical(raw, metric, ver, off):
    v = Fraction(Decimal(raw))
    if metric == "temp":
        base = v if temp_in_c(ver) else (v - 32) * Fraction(5, 9)
    else:
        base = v if rh_in_pct(ver) else v * 100
    return base + off


# --------------------------------------------------------------------------
# Main generation
# --------------------------------------------------------------------------
@dataclass
class Reading:
    serial: str
    device_id: str
    stamped: datetime   # sensor clock, on the 15-minute grid
    t: datetime         # true instant
    temp: str
    rh: str
    counted_site: str | None = None
    truth: dict = field(default_factory=dict)


SENTINELS = ["", "NA", "-999", "-999.0"]


def generate():
    rng = random.Random(SEED)
    weather = build_weather(rng)
    n_steps = int((END - START) / STEP)

    outages = list(FIXED_OUTAGES)
    for serial in sorted(REPORTS_AS):
        for _ in range(rng.randint(2, 3)):
            start = START + STEP * rng.randrange(0, n_steps - 200)
            length = STEP * rng.randint(6, 80)
            outages.append((serial, start, start + length))

    readings = []
    for serial in sorted(REPORTS_AS):
        bias = (rng.gauss(0, 0.15), rng.gauss(0, 1.0))
        for i in range(n_steps):
            stamped = START + STEP * i
            t = stamped - timedelta(seconds=skew_seconds(serial, stamped))
            dev = reports_as(serial, t)
            if dev is None:
                continue
            if any(s == serial and a <= stamped < b for s, a, b in outages):
                continue
            loc = location(serial, t)
            if loc is None:
                continue
            kind, site_id = loc
            noise = (bias[0] + rng.gauss(0, 0.05), bias[1] + rng.gauss(0, 0.4))
            if kind == "site":
                temp_c, rh_pct = true_values(SITE[site_id], weather, i, t, noise)
            else:
                temp_c, rh_pct = indoor_values(kind, t, rng)
            ver = firmware_at(serial, t)
            off_t = active_offset(serial, "temp", t)
            off_h = active_offset(serial, "rh", t)
            traw, hraw = raw_reading(temp_c, rh_pct, ver, off_t, off_h)
            if rng.random() < 0.012:
                traw = rng.choice(SENTINELS)
            if rng.random() < 0.012:
                hraw = rng.choice(SENTINELS)
            r = Reading(serial, dev, stamped, t, traw, hraw)
            reg = registry_lookup(dev, t)
            if reg is not None:
                assert reg.serial == serial, (serial, dev, t)
                # A skewed reading never sits near a registry boundary, so the
                # stamped time finds the same registration as the true time.
                assert registry_lookup(dev, stamped) is reg, (serial, stamped)
                r.counted_site = reg.site_id
                if traw not in SENTINELS:
                    r.truth["temperature_c"] = canonical(traw, "temp", ver, off_t)
                if hraw not in SENTINELS:
                    r.truth["humidity_pct"] = canonical(hraw, "rh", ver, off_h)
            readings.append(r)
    check_boundaries(readings)
    return readings


def check_boundaries(readings):
    """Skewed readings stay at least 3 minutes from every rule boundary, so the
    stamped time and the true time agree on registry rows, firmware,
    calibration and syncs."""
    marks = {}
    for serial, inst, *_ in FW_EVENTS:
        marks.setdefault(serial, []).append(inst)
    for _cid, when, serial, _d in CALIBRATIONS:
        marks.setdefault(serial, []).append(when)
    for serial, when, _ in CLOCKSYNCS:
        marks.setdefault(serial, []).append(when)
    for reg in REGISTRY:
        marks.setdefault(reg.serial, []).append(reg.valid_from)
        if reg.valid_to is not None:
            marks.setdefault(reg.serial, []).append(reg.valid_to)
    for r in readings:
        if r.t == r.stamped:
            continue
        for m in marks.get(r.serial, []):
            assert abs((r.t - m).total_seconds()) >= 180, (r.serial, r.t, m)
            assert abs((r.stamped - m).total_seconds()) >= 180, (r.serial, r.stamped, m)


# Export layout: (exporter, range [from, to) in true time, timestamp style)
EXPORT_BATCHES = [
    ("v1", ts("2026-03-01T00:00:00Z"), ts("2026-03-08T00:00:00Z"), "epoch"),
    ("v1", ts("2026-03-07T00:00:00Z"), ts("2026-03-14T00:00:00Z"), "epoch"),
    ("v2", ts("2026-03-12T00:00:00Z"), ts("2026-03-27T00:00:00Z"), "Z"),
    ("v2", ts("2026-03-26T00:00:00Z"), ts("2026-04-10T00:00:00Z"), "local"),
]


def gateway_tz(device_id, t):
    reg = registry_lookup(device_id, t)
    if reg is None:
        return ZoneInfo("Europe/Berlin")   # bench and storeroom gateway at the office
    return ZoneInfo(SITE[reg.site_id].tz)


def fmt_v2(r, style):
    if style == "Z":
        return z(r.t)
    return r.t.astimezone(gateway_tz(r.device_id, r.t)).isoformat()


def write_exports(readings, rng):
    by_dev = {}
    for r in readings:
        by_dev.setdefault(r.device_id, []).append(r)
    files = {}
    for dev in sorted(by_dev):
        rows = sorted(by_dev[dev], key=lambda r: r.t)
        for exporter, a, b, style in EXPORT_BATCHES:
            chunk = [r for r in rows if a <= r.t < b]
            if not chunk:
                continue
            name = f"{dev}_{a:%Y%m%d}-{(b - timedelta(days=1)):%Y%m%d}.csv"
            lines = []
            if exporter == "v1":
                lines.append("epoch_s,device,temp,rh")
                for r in chunk:
                    lines.append(f"{int(r.stamped.timestamp())},{dev},{r.temp},{r.rh}")
                if rng.random() < 0.5:
                    k = rng.randrange(10, len(lines) - 20)
                    lines[k + 8:k + 8] = lines[k:k + 8]
            else:
                lines.append("timestamp,device_id,temperature,humidity")
                for r in chunk:
                    lines.append(f"{fmt_v2(r, style)},{dev},{r.temp},{r.rh}")
            files[f"exports/{exporter}/{name}"] = "\n".join(lines) + "\n"
    return files


def write_registry():
    lines = ["device_id,serial,site_id,valid_from,valid_to"]
    for r in sorted(REGISTRY, key=lambda r: (r.device_id, r.valid_from)):
        vt = z(r.valid_to) if r.valid_to else ""
        lines.append(f"{r.device_id},{r.serial},{r.site_id},{z(r.valid_from)},{vt}")
    return "\n".join(lines) + "\n"


def write_inventory():
    lines = ["serial,firmware,as_of"]
    for serial in sorted(INVENTORY):
        ver, since = INVENTORY[serial]
        lines.append(f"{serial},{ver},{z(since)}")
    return "\n".join(lines) + "\n"


def write_sites():
    lines = ["site_id,name,timezone"]
    for s in SITES:
        lines.append(f"{s.site_id},{s.name},{s.tz}")
    return "\n".join(lines) + "\n"


def write_log():
    events = []
    for cal_id, when, serial, d in CALIBRATIONS:
        parts = []
        for metric in ("temp", "rh"):
            if metric in d:
                v, unit = d[metric]
                parts.append(f"{metric}_offset={v}{unit}")
        events.append((when, f"{z(when)} {serial} CALIBRATION id={cal_id} {' '.join(parts)}"))
    for when, serial, cal_id, reason in VOIDS:
        events.append((when, f"{z(when)} {serial} VOID {cal_id} reason: {reason}"))
    for serial, inst, local_text, v0, v1, note in FW_EVENTS:
        tail = f" ({note})" if note else ""
        events.append((inst, f"{local_text} {serial} FIRMWARE {v0} -> {v1}{tail}"))
    for serial, when, skew in CLOCKSYNCS:
        events.append((when, f"{z(when)} {serial} CLOCKSYNC skew={skew:+d}s"))
    extra = [
        ("2026-03-17T06:00:00Z", "SN-1007 REREGISTER removed from S03, device id D-07 released"),
        ("2026-03-18T10:00:00Z", "SN-1007 REREGISTER installed at S05 as D-16"),
        ("2026-03-20T00:00:00Z", "SN-1016 REREGISTER installed at S02 as D-07"),
        ("2026-04-02T12:00:00Z", "SN-1004 DECOMMISSION removed from S02, left powered in storeroom"),
        ("2026-03-03T13:40:00Z", "SN-1006 BATTERY replaced, no data loss"),
        ("2026-03-21T08:15:00Z", "SN-1010 BATTERY replaced"),
        ("2026-03-14T22:05:00Z", "SN-1013 BATTERY replaced, clock kept running"),
        ("2026-03-22T10:00:00Z", "SN-1009 NOTE reference probe read high during the visit; a temp_offset=+5.00C was proposed but NOT applied, see next visit"),
        ("2026-03-25T09:00:00Z", "SN-1011 NOTE gateway at S06 offline, sensor unreachable"),
        ("2026-03-29T09:30:00Z", "SN-1014 NOTE site visit, CLOCKSYNC not possible (gateway busy), retry next visit"),
        ("2026-03-26T07:30:00Z", "- NOTE export service writes gateway local time stamps from the run starting 2026-03-26"),
    ]
    for when, text in extra:
        events.append((ts(when), f"{when} {text}"))
    events.sort(key=lambda e: (e[0], e[1]))
    head = [
        "# Field maintenance log, sensor network. One event per line.",
        "# Format: <timestamp> <serial or -> <EVENT> <details>; see /app/docs/operations-handbook.md",
        "",
    ]
    return "\n".join(head + [e[1] for e in events]) + "\n"


def frac_str(f):
    return f"{f.numerator}/{f.denominator}"


def write_truth(readings):
    lines = ["serial,site_id,utc,local_date,metric,value"]
    for r in sorted(readings, key=lambda r: (r.serial, r.t)):
        if r.counted_site is None:
            continue
        local_date = r.t.astimezone(ZoneInfo(SITE[r.counted_site].tz)).date().isoformat()
        for metric in ("humidity_pct", "temperature_c"):
            if metric in r.truth:
                lines.append(f"{r.serial},{r.counted_site},{z(r.t)},{local_date},{metric},{frac_str(r.truth[metric])}")
    buf = io.BytesIO()
    with gzip.GzipFile(filename="truth.csv", mode="wb", fileobj=buf, mtime=0, compresslevel=9) as gz:
        gz.write(("\n".join(lines) + "\n").encode())
    return buf.getvalue()


def data_stats(files, readings, log_text):
    """Counts quoted in the README, written to generator/data-stats.json."""
    skewed = {(r.device_id, int(r.stamped.timestamp())) for r in readings if r.t != r.stamped}
    export_rows = within = v1_corrected = 0
    for rel, text in files.items():
        if not rel.startswith("exports/"):
            continue
        lines = text.splitlines()[1:]
        export_rows += len(lines)
        within += len(lines) - len(set(lines))
        if rel.startswith("exports/v1/"):
            for line in lines:
                epoch, dev = line.split(",")[:2]
                v1_corrected += (dev, int(epoch)) in skewed
    counted = [r for r in readings if r.counted_site]
    values = sum(len(r.truth) for r in counted)
    groups = set()
    for r in counted:
        day = r.t.astimezone(ZoneInfo(SITE[r.counted_site].tz)).date()
        for metric in r.truth:
            groups.add((r.counted_site, day, metric))
    events = {}
    for line in log_text.splitlines():
        if line.strip() and not line.startswith("#"):
            kind = line.split()[2]
            events[kind] = events.get(kind, 0) + 1
    return {
        "input_files": len(files),
        "input_bytes": sum(len(t.encode()) for t in files.values()),
        "export_files_v1": sum(1 for k in files if k.startswith("exports/v1/")),
        "export_files_v2": sum(1 for k in files if k.startswith("exports/v2/")),
        "export_rows": export_rows,
        "distinct_readings": len(readings),
        "repeated_rows_within_file": within,
        "repeated_rows_across_files": export_rows - len(readings) - within,
        "off_site_readings": len(readings) - len(counted),
        "counted_readings": len(counted),
        "missing_values_in_counted_readings": 2 * len(counted) - values,
        "truth_values": values,
        "v1_rows_needing_clock_correction": v1_corrected,
        "report_rows": len(groups),
        "sites": len(SITES),
        "serials": len(INVENTORY),
        "log_events": dict(sorted(events.items())),
    }


def main():
    readings = generate()
    rng = random.Random(SEED + 1)
    files = {"sites.csv": write_sites(),
             "registry/devices.csv": write_registry(),
             "registry/firmware_inventory.csv": write_inventory(),
             "maintenance.log": write_log()}
    files.update(write_exports(readings, rng))

    if DATA.exists():
        for p in sorted(DATA.rglob("*"), reverse=True):
            p.unlink() if p.is_file() else p.rmdir()
    manifest = []
    for rel in sorted(files):
        p = DATA / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(files[rel])
        manifest.append(f"{hashlib.sha256(files[rel].encode()).hexdigest()}  {rel}")
    (TESTS / "inputs.sha256").write_text("\n".join(manifest) + "\n")
    (TESTS / "truth.csv.gz").write_bytes(write_truth(readings))

    stats = data_stats(files, readings, files["maintenance.log"])
    (TASK / "generator" / "data-stats.json").write_text(json.dumps(stats, indent=2) + "\n")
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
