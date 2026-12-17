from datetime import datetime, timezone

from etl.extract import RawRow
from etl.normalize import Reject, StagedRide, normalize, parse_revision, parse_timestamp
from etl.stations import Station

STATIONS = {
    "Union Depot": Station("LKP-01", "Union Depot", "Lakeport", "America/Chicago", -6),
}


def row(**overrides):
    values = {
        "ride_id": "200001",
        "rider_id": "U1001",
        "start_station": "Union Depot",
        "started_at": "2026-11-02T15:00:00Z",
        "ended_at": "2026-11-02T15:20:00Z",
        "revision": "1",
        "status": "completed",
    }
    values.update(overrides)
    return RawRow("northloop", "batch-0001", "northloop_rides.csv", 2, values)


def test_parse_timestamp_zulu():
    assert parse_timestamp("2026-11-02T15:00:00Z") == datetime(2026, 11, 2, 15, tzinfo=timezone.utc)


def test_parse_timestamp_plus_zero_offset():
    assert parse_timestamp("2026-11-02T15:00:00+00:00") == datetime(2026, 11, 2, 15, tzinfo=timezone.utc)


def test_parse_revision():
    assert parse_revision("3") == 3
    assert parse_revision("0") is None
    assert parse_revision("two") is None


def test_valid_row():
    result = normalize(row(), STATIONS)
    assert isinstance(result, StagedRide)
    assert result.duration_seconds == 1200
    assert result.start_station_id == "LKP-01"


def test_trims_values():
    assert isinstance(normalize(row(start_station=" Union Depot "), STATIONS), StagedRide)


def test_reject_reasons():
    assert normalize(row(rider_id=""), STATIONS).reason == "missing_field"
    assert normalize(row(revision="x"), STATIONS).reason == "bad_value"
    assert normalize(row(status="lost"), STATIONS).reason == "bad_value"
    assert normalize(row(start_station="Nowhere"), STATIONS).reason == "unknown_station"
    rejected = normalize(row(ended_at="2026-11-02T14:00:00Z"), STATIONS)
    assert isinstance(rejected, Reject) and rejected.reason == "bad_interval"
