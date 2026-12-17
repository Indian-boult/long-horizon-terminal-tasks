# How the ETL is put together

```
python -m etl run [--input DIR] [--stations FILE] [--db FILE] [--out DIR]
```

Defaults: `/app/data/incoming`, `/app/data/reference/stations.csv`,
`/app/work/warehouse.db`, `/app/out`.

Stages, in `etl/pipeline.py`:

1. `manifest.discover()` lists the files of every `batch-NNNN` directory from
   its `MANIFEST.json`, in batch order.
2. `extract.read_file()` reads each CSV file into raw rows.
3. `normalize.normalize()` maps operator columns to canonical fields, applies
   the validation rules and derives UTC timestamps, duration and local date.
   Rejected rows go to the `rejects` table.
4. `warehouse.stage()` appends each valid row to `staged_rows` (arrival order
   in `seq`); `warehouse.build_rides()` builds the `rides` table from them.
5. `report.write_report()` aggregates `rides` into
   `daily_station_report.csv`; `report.write_rejects()` writes `rejects.csv`.

The run prints a per-operator summary (rows read, staged, rejected by reason).

Unit tests live in `/app/tests` (`cd /app && python -m pytest tests`).
