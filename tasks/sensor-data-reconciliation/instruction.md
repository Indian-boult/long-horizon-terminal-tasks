# Daily site aggregates from raw sensor exports

Sixteen environmental sensors (air temperature and relative humidity, one
reading every 15 minutes) have been exporting raw data from eight sites,
from about 2026-03-01 00:00 UTC to 2026-04-10 00:00 UTC. The site leads want
trustworthy daily aggregates per site, and the raw exports cannot be averaged
as they are: the network's records change what the raw values mean, in ways
that are spread over several documents and a field maintenance log.

## Inputs

- `/app/data/exports/v1/*.csv`, `/app/data/exports/v2/*.csv`: raw exports
- `/app/data/registry/devices.csv`: which sensor was installed where, and when
- `/app/data/registry/firmware_inventory.csv`: firmware on each sensor at the
  start of the records
- `/app/data/sites.csv`: sites and their time zones
- `/app/data/maintenance.log`: field maintenance events
- `/app/docs/operations-handbook.md`, `/app/docs/export-formats.md`,
  `/app/docs/firmware-release-notes.md`: how the network is run, the file
  formats, and the firmware history

The three documents are the specification. Every rule you need is stated in
them, sometimes in a section about something else, and the data agrees with
them. Read them fully, and check what you build against the data.

Do not modify, add or delete anything under `/app/data`. Every file there is
checksummed during grading. Put scratch files somewhere else.

## Output

Write `/app/out/daily.csv`:

- a regular file (not a symlink), UTF-8, `\n` line endings, ending with a
  newline;
- header exactly `site_id,date,metric,n,mean,min,max`;
- one row for every combination of site, local date and metric that has at
  least one valid reading, and no other rows (local dates at the edges of the
  window can fall outside it, for example 2026-02-28 at a site west of UTC;
  include them);
- `site_id` as in `sites.csv`; `date` as `YYYY-MM-DD`, the local calendar date
  at the site; `metric` is `temperature_c` or `humidity_pct`;
- `n`: the number of valid readings in the group, a positive integer;
- `mean`, `min`, `max`: the mean, minimum and maximum of the corrected values
  in the group (degrees Celsius or percent relative humidity), each written
  with exactly two digits after the decimal point (for example `21.07`,
  `-0.50`, `64.00`);
- rows sorted by `site_id`, then `date`, then `metric` (plain ascending string
  order), with no duplicate keys; no quoting, no extra columns.

Example rows (values illustrative):

```
site_id,date,metric,n,mean,min,max
S01,2026-03-01,humidity_pct,96,70.12,61.30,80.45
S01,2026-03-01,temperature_c,95,4.98,1.02,9.31
```

## Grading

The grader recomputes the expected aggregates from hidden, clean ground truth
using exact rational arithmetic. Your file must contain exactly the expected
rows in the expected order, every `n` must match exactly, and every `mean`,
`min` and `max` must be within `0.005 + 1e-9` of the exact value. That bound
is half a unit in the last printed digit, so any correct computation rounded
to two decimals passes whatever rounding mode it uses. The files under
`/app/data` must be byte-for-byte unchanged.
