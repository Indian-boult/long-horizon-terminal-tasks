import csv

from etl import report, warehouse
from etl.normalize import StagedRide
from etl.stations import Station

STATIONS = {
    "Union Depot": Station("LKP-01", "Union Depot", "Lakeport", "America/Chicago", -6),
    "Canyon Station": Station("SGF-01", "Canyon Station", "Saguaro Flats", "America/Phoenix", -7),
}


def staged(ride_id, station_id, date, seconds, rider):
    return StagedRide("batch-0001", "northloop", ride_id, 1, "completed", rider, station_id,
                      "2026-11-02T15:00:00Z", "2026-11-02T15:20:00Z", seconds, date)


def test_report_layout(tmp_path):
    conn = warehouse.create(tmp_path / "w.db")
    warehouse.load_stations(conn, STATIONS)
    rides = [
        staged("1", "SGF-01", "2026-11-02", 600, "U1"),
        staged("2", "LKP-01", "2026-11-02", 300, "U1"),
        staged("3", "LKP-01", "2026-11-02", 900, "U2"),
        staged("4", "LKP-01", "2026-11-01", 120, "U1"),
    ]
    for seq, ride in enumerate(rides, start=1):
        warehouse.stage(conn, seq, ride)
    assert warehouse.build_rides(conn) == 4
    out = tmp_path / "report.csv"
    report.write_report(conn, out)
    rows = list(csv.reader(out.open(encoding="utf-8", newline="")))
    assert rows == [
        report.REPORT_COLUMNS,
        ["2026-11-01", "LKP-01", "Union Depot", "Lakeport", "1", "120", "1"],
        ["2026-11-02", "LKP-01", "Union Depot", "Lakeport", "2", "1200", "2"],
        ["2026-11-02", "SGF-01", "Canyon Station", "Saguaro Flats", "1", "600", "1"],
    ]
    assert b"\r" not in out.read_bytes()
