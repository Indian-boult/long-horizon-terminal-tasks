"""Report stage: daily per-station figures (contract section 8)."""

import csv
import sqlite3
from pathlib import Path

REPORT_COLUMNS = [
    "local_date",
    "station_id",
    "station_name",
    "city",
    "rides",
    "ride_seconds",
    "unique_riders",
]

REPORT_SQL = """
SELECT r.local_date,
       r.start_station_id,
       s.station_name,
       s.city,
       COUNT(*)                   AS rides,
       SUM(r.duration_seconds)    AS ride_seconds,
       COUNT(DISTINCT r.rider_id) AS unique_riders
FROM rides AS r
JOIN stations AS s ON s.station_id = r.start_station_id
GROUP BY r.local_date, r.start_station_id
ORDER BY r.local_date, r.start_station_id
"""

REJECT_COLUMNS = ["batch", "source_file", "line", "operator", "reason", "detail"]


def write_report(conn: sqlite3.Connection, path: Path) -> int:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = conn.execute(REPORT_SQL).fetchall()
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(REPORT_COLUMNS)
        writer.writerows(rows)
    return len(rows)


def write_rejects(conn: sqlite3.Connection, path: Path) -> int:
    """rejects.csv is a debugging aid for data ops; it is not a contract output."""
    rows = conn.execute(
        "SELECT batch, source_file, line, operator, reason, detail FROM rejects "
        "ORDER BY batch, source_file, line"
    ).fetchall()
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(REJECT_COLUMNS)
        writer.writerows(rows)
    return len(rows)
