# Export file formats

Readings leave the data platform as CSV exports. Two generations of the
export tool produced the files in this delivery. All files are UTF-8 CSV with
a header row and `\n` line endings. File names show the device id and the
nominal date range of the export run; they are informational only, and a file
can hold a few rows just outside its nominal range. Use the row contents.

## 1. Legacy exporter, `exports/v1/*.csv`

The legacy exporter dumps what the gateway received, exactly as the sensor
sent it.

Header: `epoch_s,device,temp,rh`

| column | meaning |
|---|---|
| `epoch_s` | the sensor's own time stamp, Unix time in whole seconds |
| `device` | device id configured on the sensor |
| `temp` | temperature, in the unit of the firmware the sensor ran |
| `rh` | relative humidity, in the unit of the firmware the sensor ran |

`epoch_s` comes from the sensor's internal clock and has not been corrected
for drift. Sensors stamp readings on a 15-minute grid of their own clock,
which is why every v1 time stamp is a multiple of 900 seconds. To get the
instant a reading was taken, apply the CLOCKSYNC corrections described in
section 4.4 of `operations-handbook.md`.

The legacy exporter had a retry bug: after a radio timeout it sometimes sent
the same block of rows again within the same file.

## 2. Export service, `exports/v2/*.csv`

The export service replaced the legacy exporter from 2026-03-12. It rebuilds
its files from the gateway archive every night and stamps each reading with
its true instant, using every CLOCKSYNC record available at rebuild time. All
v2 files in this delivery were rebuilt on 2026-04-10, after the last
CLOCKSYNC in the log, so v2 time stamps are already corrected. Do not correct
them again.

Header: `timestamp,device_id,temperature,humidity`

| column | meaning |
|---|---|
| `timestamp` | true instant of the reading, ISO 8601 with seconds, with a `Z` suffix or a numeric UTC offset |
| `device_id` | device id configured on the sensor |
| `temperature` | temperature, in the unit of the firmware the sensor ran |
| `humidity` | relative humidity, in the unit of the firmware the sensor ran |

The run covering 2026-03-12 to 2026-03-26 writes UTC with a `Z` suffix. From
the run starting 2026-03-26 the service writes the local time of the gateway
that received the reading, with that gateway's UTC offset, for example
`2026-03-30T14:00:00+05:30` or `2026-03-29T21:15:00-06:00`. A rebuild keeps
each run's style. The offset belongs to the time stamp: convert to UTC before
comparing instants. Readings received by a workshop or storeroom gateway carry
that gateway's offset, not a site's.

Because v2 time stamps are true instants, they usually do not fall on the
15-minute grid: a sensor whose clock ran 40 seconds ahead has v2 time stamps
ending in `:59:20`, `:14:20`, and so on.

## 3. Rules for every export row

- **Units.** Values are in the unit of the firmware the sensor ran when it
  took the reading. Rows do not say which firmware that was; see section 4.3
  of `operations-handbook.md` and `firmware-release-notes.md`.
- **Copies of one reading.** Export runs overlap: v1 runs overlap each other,
  the first v2 run overlaps the last v1 run, and v2 runs overlap each other.
  The same reading can therefore appear in several files, written as v1 raw
  sensor time in one and as a v2 true instant in another, or with different
  UTC offsets. A reading is identified by its device id and the instant it was
  taken. All copies of a reading carry the same values. Count each reading
  once.
- **Missing values.** A temperature or humidity field that is empty, `NA`, or
  numerically equal to -999 (written `-999` or `-999.0`) was not measured.
  This is per field: the other value in the same row can still be valid.
- **Gaps.** Outages leave gaps with no rows at all. Nothing is interpolated.
- **Off-site readings.** Rows are exported for every device id the platform
  heard, including sensors on a bench or in storage. See section 2 of
  `operations-handbook.md` for which readings count.

## 4. Known questions

**A v1 row and a v2 row for the same device are 73 seconds apart and carry the
same values. Is that one reading?** Yes, if the CLOCKSYNC record for that
sensor says its clock was 73 seconds ahead over that period. After correction
the two copies have the same instant.

**A file name says 20260307-20260313 but the file has a row stamped
2026-03-14T00:00:00Z.** Export runs select rows by true instant, so a reading
from a sensor whose clock ran ahead can carry a raw stamp just after the
range.

**Why do some humidity values look like 0.7123?** Older firmware writes
humidity as a fraction. See `firmware-release-notes.md`.
