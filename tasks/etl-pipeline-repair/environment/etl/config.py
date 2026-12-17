"""Static configuration: default paths and per-operator feed layouts."""

from pathlib import Path

DEFAULT_INPUT = Path("/app/data/incoming")
DEFAULT_STATIONS = Path("/app/data/reference/stations.csv")
DEFAULT_DB = Path("/app/work/warehouse.db")
DEFAULT_OUT = Path("/app/out")

REPORT_FILE = "daily_station_report.csv"
REJECTS_FILE = "rejects.csv"

# Column names used by each operator, mapped to the canonical field names
# (contract section 2). Order follows the operators' export files.
OPERATOR_COLUMNS = {
    "northloop": {
        "ride_id": "ride_id",
        "rider_id": "rider_id",
        "start_station": "start_station",
        "started_at": "started_at",
        "ended_at": "ended_at",
        "revision": "revision",
        "status": "status",
    },
    "cactusride": {
        "trip_id": "ride_id",
        "member_id": "rider_id",
        "station_name": "start_station",
        "start_time": "started_at",
        "end_time": "ended_at",
        "rev": "revision",
        "state": "status",
    },
    "riverline": {
        "started_at": "started_at",
        "ride_id": "ride_id",
        "rider_id": "rider_id",
        "start_station": "start_station",
        "ended_at": "ended_at",
        "revision": "revision",
        "status": "status",
    },
}

# Operator status vocabulary mapped to the canonical statuses.
STATUS_VALUES = {
    "northloop": {"completed": "completed", "void": "void"},
    "cactusride": {"done": "completed", "cancelled": "void"},
    "riverline": {"completed": "completed", "void": "void"},
}

REQUIRED_FIELDS = (
    "ride_id",
    "rider_id",
    "start_station",
    "started_at",
    "ended_at",
    "revision",
    "status",
)
