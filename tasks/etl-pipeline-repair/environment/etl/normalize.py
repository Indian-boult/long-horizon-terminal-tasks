"""Normalize stage: map operator columns to canonical fields, validate each
row against the contract (section 4) and derive the warehouse fields."""

from dataclasses import dataclass
from datetime import datetime, timezone

from .config import OPERATOR_COLUMNS, REQUIRED_FIELDS, STATUS_VALUES
from .extract import RawRow
from .stations import Station
from .timeutil import local_date, to_utc_text


@dataclass
class StagedRide:
    batch: str
    operator: str
    ride_id: str
    revision: int
    status: str
    rider_id: str
    start_station_id: str
    started_at_utc: str
    ended_at_utc: str
    duration_seconds: int
    local_date: str


@dataclass
class Reject:
    batch: str
    source_file: str
    line: int
    operator: str
    reason: str
    detail: str


def parse_timestamp(text: str) -> datetime:
    """Parse an ISO 8601 operator timestamp into an aware UTC datetime.

    Raises ValueError for text that is not a timestamp (a bad_value).
    """
    parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    # normalise to UTC
    return parsed.replace(tzinfo=timezone.utc)


def parse_revision(text: str) -> int | None:
    """Revisions are positive integers written in decimal digits."""
    if not text.isdigit():
        return None
    value = int(text)
    return value if value >= 1 else None


def canonical_values(raw: RawRow) -> dict[str, str]:
    mapping = OPERATOR_COLUMNS[raw.operator]
    values = {}
    for column, field in mapping.items():
        values[field] = (raw.values.get(column) or "").strip()
    return values


def normalize(raw: RawRow, stations: dict[str, Station]) -> StagedRide | Reject:
    """Validate one row. Checks run in the contract's order; the first
    failing check decides the reject reason."""

    def reject(reason: str, detail: str) -> Reject:
        return Reject(raw.batch, raw.source_file, raw.line, raw.operator, reason, detail)

    if raw.operator not in OPERATOR_COLUMNS:
        return reject("bad_value", f"unknown operator {raw.operator!r}")
    values = canonical_values(raw)

    missing = [name for name in REQUIRED_FIELDS if not values[name]]
    if missing:
        return reject("missing_field", ",".join(missing))

    try:
        started = parse_timestamp(values["started_at"])
        ended = parse_timestamp(values["ended_at"])
    except ValueError as exc:
        return reject("bad_value", str(exc))

    revision = parse_revision(values["revision"])
    if revision is None:
        return reject("bad_value", f"revision {values['revision']!r}")

    status = STATUS_VALUES[raw.operator].get(values["status"])
    if status is None:
        return reject("bad_value", f"status {values['status']!r}")

    station = stations.get(values["start_station"])
    if station is None:
        return reject("unknown_station", values["start_station"])

    if status == "completed" and ended <= started:
        return reject("bad_interval", f"{values['started_at']} -> {values['ended_at']}")

    return StagedRide(
        batch=raw.batch,
        operator=raw.operator,
        ride_id=values["ride_id"],
        revision=revision,
        status=status,
        rider_id=values["rider_id"],
        start_station_id=station.station_id,
        started_at_utc=to_utc_text(started),
        ended_at_utc=to_utc_text(ended),
        duration_seconds=int((ended - started).total_seconds()),
        local_date=local_date(started, station),
    )
