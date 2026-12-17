from datetime import datetime, timezone

from etl.stations import Station
from etl.timeutil import local_date, to_utc_text

PHOENIX = Station("SGF-01", "Canyon Station", "Saguaro Flats", "America/Phoenix", -7)


def test_to_utc_text():
    moment = datetime(2026, 10, 30, 5, 31, 11, tzinfo=timezone.utc)
    assert to_utc_text(moment) == "2026-10-30T05:31:11Z"


def test_local_date_evening_ride():
    moment = datetime(2026, 10, 30, 3, 0, 0, tzinfo=timezone.utc)
    assert local_date(moment, PHOENIX) == "2026-10-29"


def test_local_date_midday_ride():
    moment = datetime(2026, 10, 30, 19, 0, 0, tzinfo=timezone.utc)
    assert local_date(moment, PHOENIX) == "2026-10-30"
