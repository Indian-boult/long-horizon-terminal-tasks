The Pedalway bike-share ETL in `/app/etl` loads ride exports from three operators into a SQLite warehouse and writes a daily per-station report. It runs without errors, but data ops says the report does not match the figures the operators publish, and that corrections the operators send do not seem to be applied.

Fix the code in `/app/etl` so that its outputs follow the data contract in `/app/docs/DATA_CONTRACT.md` exactly. The contract is the specification; `/app/docs/PIPELINE.md` describes how the code is organised. The inputs are in `/app/data` (batch directories under `/app/data/incoming`, station reference data in `/app/data/reference/stations.csv`).

When you are done, `cd /app && python -m etl run` must produce:

- `/app/out/daily_station_report.csv`, as specified in contract section 8 (header `local_date,station_id,station_name,city,rides,ride_seconds,unique_riders`, one row per local date and start station with at least one ride, sorted by `local_date` then `station_id`, UTF-8 without a byte order mark, `\n` line endings);
- `/app/work/warehouse.db` with a table `rides` holding exactly one row per ride that exists under the contract, with the columns `operator`, `ride_id`, `revision`, `rider_id`, `start_station_id`, `started_at_utc`, `ended_at_utc`, `duration_seconds`, `local_date`, filled as contract sections 3 and 5 to 7 specify.

How your work is graded:

- Only the directory `/app/etl` is collected. Changes anywhere else (including edits to the input files) are not seen by the grader.
- The grader runs `python3 -m etl run --input DIR --stations FILE --db FILE --out DIR` with the working directory set to a folder that contains your `etl` package. It does this on an unmodified copy of the inputs in `/app/data` and on hidden input sets that follow the same contract: the same three operators and file layouts, but different rides, stations (including cities in other time zones), batches, declared encodings and edge cases. Your code must take its paths from these options, which already exist, and must not depend on the specific values in the visible data.
- Each run happens in a fresh copy of this environment as an unprivileged user, without network access, with a limit of 120 seconds, using only the Python standard library and what is installed here.
- For every input set, every row of the report and every row of the `rides` table must match what the contract specifies. `rejects.csv` is a debugging aid and is not graded.

Keep the command line interface as it is. The `rides` table must keep these nine columns, with these names and in this order; their SQL types, and anything else in `etl/schema.sql` and the package, are yours to change. You may add or change tests in `/app/tests`.
