# Pedalway ride feed: data contract (version 4)

This contract is agreed between the Pedalway data team and the three ride
operators. The ETL in `/app/etl` must produce exactly the outputs described in
sections 7 and 8 for any delivery that follows sections 1 to 3.

## 1. Delivery

- Operators deliver files in batch directories named `batch-NNNN` (four
  digits) under the incoming directory. Batches are numbered in delivery order.
- Each batch directory holds a `MANIFEST.json`:

  ```json
  {"batch": "batch-0004", "exported_at": "...",
   "files": [{"file": "cactusride_rides.csv", "operator": "cactusride",
              "encoding": "windows-1252", "rows": 63}]}
  ```

  Only the files listed in the manifest belong to the batch. Anything else in
  the directory (aborted or partial exports) must be ignored.
- `encoding` is the text encoding of that file, as a Python codec name. It is
  declared per file and can differ between batches of the same operator: an
  operator that moves to a new export system starts declaring a different
  encoding. A UTF-8 file may begin with a byte order mark; the mark is not
  part of the data.
- Files are CSV (RFC 4180 quoting, comma separator) with a header line. Line
  endings may be `\n` or `\r\n`.

## 2. Operators and columns

| Canonical field | northloop       | cactusride     | riverline       |
|-----------------|-----------------|----------------|-----------------|
| ride_id         | `ride_id`       | `trip_id`      | `ride_id`       |
| rider_id        | `rider_id`      | `member_id`    | `rider_id`      |
| start_station   | `start_station` | `station_name` | `start_station` |
| started_at      | `started_at`    | `start_time`   | `started_at`    |
| ended_at        | `ended_at`      | `end_time`     | `ended_at`      |
| revision        | `revision`      | `rev`          | `revision`      |
| status          | `status`        | `state`        | `status`        |

Status values: northloop and riverline use `completed` and `void`; cactusride
uses `done` (= completed) and `cancelled` (= void).

## 3. Field rules

- Every value is trimmed of leading and trailing whitespace before use.
- `ride_id` and `rider_id` are opaque strings. After trimming they are
  compared and stored exactly as delivered: `0417` and `417` are different
  ids, and `0417` stays `0417`.
- `started_at` and `ended_at` are ISO 8601 timestamps with seconds and an
  explicit UTC designator (`Z`) or numeric offset (`-07:00`, `+00:00`). The
  offset is part of the value: `2026-10-30T22:12:40-07:00` is
  `2026-10-31T05:12:40Z`. A timestamp without an offset is not valid, even if
  its wall-clock time happens to be UTC. Offsets can change within a file, for
  example when daylight saving time ends: `2026-11-01T01:30:00-05:00` and
  `2026-11-01T01:30:00-06:00` are one hour apart.
- `revision` is a positive integer written in decimal digits, compared as a
  number (12 is higher than 9). Revisions increase with each correction but
  need not start at 1 or be consecutive.
- `start_station` is a station name exactly as it appears in the
  `station_name` column of `stations.csv` (case and accents included).

## 4. Validation

Each row is checked in this order, whatever its status (a cancellation is
checked like any other row). The first check that fails decides the reject
reason:

1. `missing_field`: any of the seven canonical fields is empty or absent.
2. `bad_value`: a timestamp that does not parse or has no offset, a revision
   that is not a positive integer, or a status value the operator does not use.
3. `unknown_station`: the station name is not in `stations.csv`.
4. `bad_interval`: `ended_at` is not later than `started_at`.

Rejected rows take no part in anything below, even when their revision is the
highest of their ride. They are listed in `rejects.csv` in the output
directory for data ops; that file is a debugging aid and is not part of the
contract's outputs.

## 5. Identity, corrections and duplicates

- A ride is identified by `(operator, ride_id)`. Operators assign ride ids
  independently, so the same `ride_id` can belong to rides of different
  operators.
- A rider is identified by `(operator, rider_id)`, for the same reason.
- Operators correct rides by sending the ride again with a higher `revision`.
  Corrections can change any field and can arrive in any later batch.
  Operators also re-send rows they already delivered, sometimes in a batch
  delivered after a newer revision of the same ride.
- For each ride, among the rows that passed validation, the row with the
  highest revision is the current version, whatever batch it arrived in and
  whatever order the batches are processed in. Rows of a ride that share the
  same revision are re-sends with identical content.
- If the current version's status is void, the ride was cancelled: it does not
  appear in the warehouse or in the report. A cancellation can be withdrawn:
  if a completed row with a higher revision than the void one arrives, that
  row is the current version and the ride exists again.

## 6. Derived values

- `started_at_utc`, `ended_at_utc`: the timestamps in UTC, formatted
  `YYYY-MM-DDTHH:MM:SSZ`.
- `duration_seconds`: the time elapsed from `started_at` to `ended_at`, in
  whole seconds (a ride through the repeated hour at the end of daylight
  saving time is not an hour shorter).
- `local_date`: the calendar date (`YYYY-MM-DD`) of `started_at` in the time
  zone of the start station, using the IANA zone in the `timezone` column of
  `stations.csv` (daylight saving time included). The `utc_offset_hours`
  column is the zone's standard-time offset, kept for display only.
- `start_station_id`: the `station_id` of the start station.

## 7. Warehouse

The SQLite database has a table `rides` (schema in `etl/schema.sql`) with one
row per ride that exists under section 5, columns `operator`, `ride_id`,
`revision` (of the current version), `rider_id`, `start_station_id`,
`started_at_utc`, `ended_at_utc`, `duration_seconds`, `local_date`. The values
are what sections 3, 5 and 6 define: ids as delivered, revision and duration
as integers, the rest as text. Every run rebuilds the database from all
batches in the input directory.

## 8. Daily station report

File `daily_station_report.csv` in the output directory:

- UTF-8 without a byte order mark, `\n` line endings, standard CSV quoting.
- Header: `local_date,station_id,station_name,city,rides,ride_seconds,unique_riders`
- One row per `(local_date, start_station_id)` that has at least one ride.
- `rides`: number of rides; `ride_seconds`: sum of `duration_seconds`;
  `unique_riders`: number of distinct riders (section 5) among those rides.
  All three are plain integers.
- `station_name` and `city` come from `stations.csv`.
- Rows sorted by `local_date`, then `station_id`, ascending.
