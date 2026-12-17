"""SQLite warehouse: schema, staging and the build of the rides table."""

import sqlite3
from importlib import resources
from pathlib import Path

from .normalize import Reject, StagedRide
from .stations import Station

# A ride can be staged several times: corrections carry a higher revision and
# operators re-send rows they already delivered. The current version is the
# first delivery of the highest revision (re-sends of a revision are
# identical). Cancelled rides are left out of the rides table.
BUILD_RIDES_SQL = """
INSERT INTO rides (operator, ride_id, revision, rider_id, start_station_id,
                   started_at_utc, ended_at_utc, duration_seconds, local_date)
SELECT s.operator, s.ride_id, s.revision, s.rider_id, s.start_station_id,
       s.started_at_utc, s.ended_at_utc, s.duration_seconds, s.local_date
FROM staged_rows AS s
WHERE s.seq = (
        SELECT d.seq FROM staged_rows AS d
        WHERE d.ride_id = s.ride_id
        ORDER BY d.revision DESC, d.seq
        LIMIT 1)
  AND NOT EXISTS (
        SELECT 1 FROM staged_rows AS v
        WHERE v.ride_id = s.ride_id AND v.status = 'void')
"""


def create(db_path: Path) -> sqlite3.Connection:
    """Create an empty warehouse at db_path, replacing any previous file."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    schema = resources.files(__package__).joinpath("schema.sql").read_text(encoding="utf-8")
    conn.executescript(schema)
    return conn


def load_stations(conn: sqlite3.Connection, stations: dict[str, Station]) -> None:
    conn.executemany(
        "INSERT INTO stations VALUES (?, ?, ?, ?, ?)",
        [
            (s.station_id, s.station_name, s.city, s.timezone, s.utc_offset_hours)
            for s in sorted(stations.values(), key=lambda s: s.station_id)
        ],
    )


def stage(conn: sqlite3.Connection, seq: int, ride: StagedRide) -> None:
    conn.execute(
        "INSERT INTO staged_rows VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            seq, ride.batch, ride.operator, ride.ride_id, ride.revision, ride.status,
            ride.rider_id, ride.start_station_id, ride.started_at_utc, ride.ended_at_utc,
            ride.duration_seconds, ride.local_date,
        ),
    )


def add_reject(conn: sqlite3.Connection, rej: Reject) -> None:
    conn.execute(
        "INSERT INTO rejects VALUES (?, ?, ?, ?, ?, ?)",
        (rej.batch, rej.source_file, rej.line, rej.operator, rej.reason, rej.detail),
    )


def build_rides(conn: sqlite3.Connection) -> int:
    conn.execute("DELETE FROM rides")
    conn.execute(BUILD_RIDES_SQL)
    return conn.execute("SELECT COUNT(*) FROM rides").fetchone()[0]
