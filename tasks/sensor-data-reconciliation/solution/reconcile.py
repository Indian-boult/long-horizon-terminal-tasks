#!/usr/bin/env python3
"""Reference reconciler: raw sensor exports -> /app/out/daily.csv.

Reads only /app/data and follows the rules in /app/docs. Uses exact rational
arithmetic; reported values are the exact aggregates rounded half away from
zero to two decimals.
"""

import csv
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from zoneinfo import ZoneInfo

DATA = Path("/app/data")
OUT = Path("/app/out/daily.csv")
UTC = timezone.utc
NEW_UNITS_FROM = "1.10.0"


# ---------------------------------------------------------------- helpers
def parse_instant(text):
    """Epoch seconds, or ISO 8601 with Z or a numeric offset -> aware UTC."""
    text = text.strip()
    if re.fullmatch(r"\d+", text):
        return datetime.fromtimestamp(int(text), tz=UTC)
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError(f"timestamp without offset: {text!r}")
    return dt.astimezone(UTC)


def version_key(v):
    return tuple(int(part) for part in v.strip().split("."))


def temp_in_c(version):
    return version_key(version) >= version_key(NEW_UNITS_FROM)


def rh_in_pct(version):
    # Release notes: 1.10.0 still writes humidity as a fraction (fixed in 1.10.1).
    return temp_in_c(version) and version.strip() != NEW_UNITS_FROM


def parse_value(text):
    text = text.strip()
    if text in ("", "NA"):
        return None
    value = Decimal(text)
    if value == -999:
        return None
    return Fraction(value)


# ---------------------------------------------------------------- reference data
def load_sites():
    with open(DATA / "sites.csv", newline="") as fh:
        return {row["site_id"]: ZoneInfo(row["timezone"]) for row in csv.DictReader(fh)}


def load_registry():
    rows = []
    with open(DATA / "registry" / "devices.csv", newline="") as fh:
        for row in csv.DictReader(fh):
            start = parse_instant(row["valid_from"])
            end = parse_instant(row["valid_to"]) if row["valid_to"].strip() else None
            rows.append((row["device_id"], row["serial"], row["site_id"], start, end))
    return rows


def lookup(registry, device_id, instant):
    """(serial, site) of the registration covering instant, or None."""
    for dev, serial, site, start, end in registry:
        if dev == device_id and start <= instant and (end is None or instant < end):
            return serial, site
    return None


def load_inventory():
    with open(DATA / "registry" / "firmware_inventory.csv", newline="") as fh:
        return {row["serial"]: row["firmware"].strip() for row in csv.DictReader(fh)}


# ---------------------------------------------------------------- maintenance log
OFFSET_RE = re.compile(r"^(temp|rh)_offset=([+-]?\d+(?:\.\d+)?)(C|F|%)$")
SKEW_RE = re.compile(r"^skew=([+-]?\d+)s$")


def log_lines():
    with open(DATA / "maintenance.log") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            yield line, line.split()


def firmware_event_instant(local_text, serial, registry, sites):
    """FIRMWARE lines carry the wall time of the site the sensor was installed at."""
    naive = datetime.fromisoformat(local_text)
    if naive.tzinfo is not None:
        raise ValueError(f"FIRMWARE time should be local wall time: {local_text!r}")
    hits = []
    for _dev, sn, site, start, end in registry:
        if sn != serial:
            continue
        inst = naive.replace(tzinfo=sites[site]).astimezone(UTC)
        if start <= inst and (end is None or inst < end):
            hits.append(inst)
    if len(hits) != 1:
        raise ValueError(f"cannot place FIRMWARE event {local_text} {serial}: {hits}")
    return hits[0]


def load_log(registry, sites):
    calibrations = {}   # id -> (instant, serial, {metric: offset})
    voided = set()
    firmware = {}       # serial -> [(instant, from, to)]
    syncs = {}          # serial -> [(instant, skew seconds)]
    for line, parts in log_lines():
        stamp, serial, event = parts[0], parts[1], parts[2]
        if event == "CALIBRATION":
            cal_id = None
            offsets = {}
            for token in parts[3:]:
                if token.startswith("id="):
                    cal_id = token[3:]
                    continue
                m = OFFSET_RE.match(token)
                if not m:
                    raise ValueError(f"unexpected calibration token {token!r} in {line!r}")
                metric, value, unit = m.groups()
                offset = Fraction(Decimal(value))
                if unit == "F":
                    offset *= Fraction(5, 9)      # a temperature difference
                offsets["temperature_c" if metric == "temp" else "humidity_pct"] = offset
            calibrations[cal_id] = (parse_instant(stamp), serial, offsets)
        elif event == "VOID":
            voided.add(parts[3])
        elif event == "FIRMWARE":
            inst = firmware_event_instant(stamp, serial, registry, sites)
            firmware.setdefault(serial, []).append((inst, parts[3], parts[5]))
        elif event == "CLOCKSYNC":
            m = SKEW_RE.match(parts[3])
            syncs.setdefault(serial, []).append((parse_instant(stamp), int(m.group(1))))
    for d in (firmware, syncs):
        for entries in d.values():
            entries.sort(key=lambda e: e[0])
    # A voided calibration never applied: drop it before building the timeline.
    cal = {}
    for cal_id, (when, serial, offsets) in calibrations.items():
        if cal_id in voided:
            continue
        for metric, offset in offsets.items():
            cal.setdefault((serial, metric), []).append((when, offset))
    for entries in cal.values():
        entries.sort(key=lambda e: e[0])
    return cal, firmware, syncs


def offset_at(cal, serial, metric, instant):
    current = Fraction(0)
    for when, offset in cal.get((serial, metric), []):
        if when <= instant:
            current = offset
        else:
            break
    return current


def firmware_at(inventory, firmware, serial, instant):
    version = inventory[serial]
    for when, _old, new in firmware.get(serial, []):
        if when <= instant:
            version = new
    return version


def skew_for(syncs, serial, stamped):
    """Skew measured at the first sync after the stamped time (back to the previous sync)."""
    previous = None
    for when, skew in syncs.get(serial, []):
        if (previous is None or stamped > previous) and stamped <= when:
            return skew
        previous = when
    return 0


# ---------------------------------------------------------------- exports
LAYOUTS = {
    ("epoch_s", "device", "temp", "rh"): "v1",
    ("timestamp", "device_id", "temperature", "humidity"): "v2",
}


def load_readings(registry, syncs):
    """(device_id, true instant) -> (temp text, rh text) for covered readings."""
    readings = {}
    for path in sorted((DATA / "exports").rglob("*.csv")):
        with open(path, newline="") as fh:
            reader = csv.reader(fh)
            layout = LAYOUTS[tuple(next(reader))]
            for row in reader:
                if not row:
                    continue
                ts_raw, device, temp, rh = row
                instant = parse_instant(ts_raw)
                hit = lookup(registry, device, instant)
                if hit is None:
                    continue
                if layout == "v1":
                    # v1 carries the sensor's own clock; v2 is already corrected.
                    instant -= timedelta(seconds=skew_for(syncs, hit[0], instant))
                key = (device, instant)
                value = (temp, rh)
                if key in readings and readings[key] != value:
                    raise ValueError(f"conflicting duplicate for {key}: {readings[key]} vs {value}")
                readings[key] = value
    return readings


def fmt2(x):
    """Round a Fraction half away from zero to two decimals."""
    scaled = x * 100
    sign = -1 if scaled < 0 else 1
    n = abs(scaled)
    whole = n.numerator // n.denominator
    if (n - whole) * 2 >= 1:
        whole += 1
    whole *= sign
    s = "-" if whole < 0 else ""
    whole = abs(whole)
    return f"{s}{whole // 100}.{whole % 100:02d}"


def main():
    sites = load_sites()
    registry = load_registry()
    inventory = load_inventory()
    cal, firmware, syncs = load_log(registry, sites)
    readings = load_readings(registry, syncs)

    groups = {}
    for (device, instant), (temp, rh) in readings.items():
        hit = lookup(registry, device, instant)
        if hit is None:
            continue
        serial, site = hit
        local_date = instant.astimezone(sites[site]).date().isoformat()
        fw = firmware_at(inventory, firmware, serial, instant)
        raw = parse_value(temp)
        if raw is not None:
            value = raw if temp_in_c(fw) else (raw - 32) * Fraction(5, 9)
            value += offset_at(cal, serial, "temperature_c", instant)
            groups.setdefault((site, local_date, "temperature_c"), []).append(value)
        raw = parse_value(rh)
        if raw is not None:
            value = raw if rh_in_pct(fw) else raw * 100
            value += offset_at(cal, serial, "humidity_pct", instant)
            groups.setdefault((site, local_date, "humidity_pct"), []).append(value)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", newline="") as fh:
        fh.write("site_id,date,metric,n,mean,min,max\n")
        for key in sorted(groups):
            vals = groups[key]
            mean = sum(vals, Fraction(0)) / len(vals)
            fh.write(f"{key[0]},{key[1]},{key[2]},{len(vals)},{fmt2(mean)},{fmt2(min(vals))},{fmt2(max(vals))}\n")


if __name__ == "__main__":
    main()
