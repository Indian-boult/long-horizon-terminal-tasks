"""Time helpers shared by the normalize and report stages."""

from datetime import datetime, timedelta, timezone

from .stations import Station

UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def to_utc_text(moment: datetime) -> str:
    """Render an aware datetime as the warehouse's UTC text form."""
    if moment.tzinfo is None:
        raise ValueError("naive datetime")
    return moment.astimezone(timezone.utc).strftime(UTC_FORMAT)


def local_date(moment_utc: datetime, station: Station) -> str:
    """Calendar date (YYYY-MM-DD) of a UTC instant at the given station."""
    local = moment_utc + timedelta(hours=station.utc_offset_hours)
    return local.date().isoformat()
