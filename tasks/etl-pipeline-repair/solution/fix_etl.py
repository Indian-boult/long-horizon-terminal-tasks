"""Reference fix for the Pedalway ETL (applied by solve.sh).

Ten defects in four areas, each fixed where it lives:

Encoding
 1. extract.py    decodes every file as UTF-8 and keeps the byte order mark.
                  Fix: decode with the encoding the batch manifest declares
                  (it changes between batches), and use utf-8-sig for UTF-8 so
                  a leading BOM is not data.
Time
 2. normalize.py  parse_timestamp() overwrites the parsed offset with UTC
                  (.replace instead of .astimezone) ...
 3. normalize.py  ... and accepts timestamps without an offset as UTC; the
                  contract makes them bad_value. (.astimezone alone would still
                  accept them, as the local time of a UTC container.)
 4. timeutil.py   local_date() adds the station's standard offset instead of
                  using its IANA zone, so dates are wrong around local
                  midnight under daylight saving time.
Identity
 5. warehouse.py  picks the current version per ride_id alone; ride identity
                  is (operator, ride_id).
 6. report.py     counts riders by rider_id alone; rider identity is
                  (operator, rider_id).
 7. schema.sql    declares ride_id and rider_id INTEGER. SQLite's type
                  affinity turns "0200417" into 200417, merging it with ride
                  "200417"; ids are opaque strings, so the columns are TEXT.
Corrections
 8. schema.sql    declares staged_rows.revision TEXT, so ORDER BY revision
                  ranks "9" above "12"; revisions compare as numbers.
 9. warehouse.py  drops every ride that has a void row anywhere; only a void
                  current version cancels a ride, and a later completed
                  revision brings it back.
10. normalize.py  skips the bad_interval check for cancellations, so an
                  invalid void row (end = start) is staged and cancels the
                  ride; every row is validated, whatever its status.

Every edit is an exact text replacement that must match once, so the script
fails loudly instead of half-applying if the code is not the shipped version.
"""

import os
import sys
from pathlib import Path

ETL = Path(os.environ.get("ETL_DIR", "/app/etl"))


def edit(rel, old, new):
    path = ETL / rel
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        sys.exit(f"fix_etl: expected exactly one match in {rel} for:\n{old}")
    path.write_text(text.replace(old, new), encoding="utf-8")


# 1. Encoding from the manifest; a UTF-8 BOM is not data.
edit("extract.py", "import csv\n", "import codecs\nimport csv\n")
edit(
    "extract.py",
    '    with open(spec.path, encoding="utf-8", errors="replace", newline="") as fh:\n',
    '    encoding = spec.encoding\n'
    '    if codecs.lookup(encoding).name == "utf-8":\n'
    '        encoding = "utf-8-sig"  # a leading byte order mark is not data\n'
    '    with open(spec.path, encoding=encoding, errors="replace", newline="") as fh:\n',
)

# 2 + 3. A timestamp needs an offset; keep it when converting to UTC.
edit(
    "normalize.py",
    "    # normalise to UTC\n    return parsed.replace(tzinfo=timezone.utc)\n",
    "    if parsed.tzinfo is None:\n"
    '        raise ValueError(f"timestamp without UTC offset: {text!r}")\n'
    "    return parsed.astimezone(timezone.utc)\n",
)

# 4. Local date from the station's IANA zone, not its standard offset.
edit(
    "timeutil.py",
    "from datetime import datetime, timedelta, timezone\n",
    "from datetime import datetime, timezone\nfrom zoneinfo import ZoneInfo\n",
)
edit(
    "timeutil.py",
    "    local = moment_utc + timedelta(hours=station.utc_offset_hours)\n",
    "    local = moment_utc.astimezone(ZoneInfo(station.timezone))\n",
)

# 5 + 9. The current version of (operator, ride_id) is its highest revision;
# the ride exists if that version is completed.
edit(
    "warehouse.py",
    "# identical). Cancelled rides are left out of the rides table.\n",
    "# identical). If the current version is void, the ride does not exist.\n",
)
edit(
    "warehouse.py",
    """        WHERE d.ride_id = s.ride_id
        ORDER BY d.revision DESC, d.seq
        LIMIT 1)
  AND NOT EXISTS (
        SELECT 1 FROM staged_rows AS v
        WHERE v.ride_id = s.ride_id AND v.status = 'void')
""",
    """        WHERE d.operator = s.operator AND d.ride_id = s.ride_id
        ORDER BY d.revision DESC, d.seq
        LIMIT 1)
  AND s.status = 'completed'
""",
)

# 6. Rider identity is (operator, rider_id).
edit(
    "report.py",
    "       COUNT(DISTINCT r.rider_id) AS unique_riders\n",
    "       COUNT(DISTINCT r.operator || '/' || r.rider_id) AS unique_riders\n",
)

# 7 + 8. Ids are stored as delivered; revisions as integers.
edit(
    "schema.sql",
    """    ride_id           INTEGER NOT NULL,
    revision          TEXT    NOT NULL,
    status            TEXT    NOT NULL,
    rider_id          INTEGER NOT NULL,
""",
    """    ride_id           TEXT    NOT NULL,
    revision          INTEGER NOT NULL,
    status            TEXT    NOT NULL,
    rider_id          TEXT    NOT NULL,
""",
)
edit(
    "schema.sql",
    """    ride_id           INTEGER NOT NULL,
    revision          INTEGER NOT NULL,
    rider_id          INTEGER NOT NULL,
""",
    """    ride_id           TEXT    NOT NULL,
    revision          INTEGER NOT NULL,
    rider_id          TEXT    NOT NULL,
""",
)

# 10. Every row is validated, cancellations included.
edit(
    "normalize.py",
    '    if status == "completed" and ended <= started:\n',
    "    if ended <= started:\n",
)

print("fix_etl: applied 13 edits")
