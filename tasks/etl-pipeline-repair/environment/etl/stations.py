"""Station reference data (data/reference/stations.csv)."""

import csv
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Station:
    station_id: str
    station_name: str
    city: str
    timezone: str          # IANA zone name, for example America/Chicago
    utc_offset_hours: int  # standard-time offset, kept for display


def load_stations(path: Path) -> dict[str, Station]:
    """Return stations keyed by station name, the key operators export."""
    stations: dict[str, Station] = {}
    with open(path, encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            station = Station(
                station_id=row["station_id"].strip(),
                station_name=row["station_name"].strip(),
                city=row["city"].strip(),
                timezone=row["timezone"].strip(),
                utc_offset_hours=int(row["utc_offset_hours"]),
            )
            if station.station_name in stations:
                raise ValueError(f"duplicate station name {station.station_name!r} in {path}")
            stations[station.station_name] = station
    return stations
