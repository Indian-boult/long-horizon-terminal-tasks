# sensor-data-reconciliation

A long-horizon data task in Harbor format. The agent gets raw CSV exports from
sixteen environmental sensors at eight sites, a device registry, a firmware
inventory, a field maintenance log and three operations documents, and must
produce exact daily per-site temperature and humidity aggregates. The
verifier recomputes the answer from hidden ground truth with exact rational
arithmetic.

## What it measures

Whether an agent can turn a set of operational records into the rules that
govern raw data, when those rules are spread over three documents and a log,
and then hold all of them at once. The instruction gives the output contract
and points at the documents; it does not list the rules. Twenty documented
defects are layered on the data, and each one moves at least one reported
number past the tolerance:

| # | Trap | Where the rule is written | Decoy that falls into it |
|---|---|---|---|
| 1 | Firmware older than 1.10.0 writes degF and a 0-1 humidity fraction; 1.10.0 and newer write degC and percent | firmware-release-notes.md | `lexicographic_firmware` |
| 2 | Versions compare numerically (`1.9.4 < 1.10.0`); string comparison flips the units | firmware-release-notes.md | `lexicographic_firmware` |
| 3 | Rows carry no firmware version: it comes from the inventory plus FIRMWARE lines in the log | handbook 4.3, release notes | every firmware decoy below |
| 4 | FIRMWARE times are site-local wall time with no offset (every other log line is UTC), across DST changes | handbook 4.3, upgrade procedure | `firmware_time_as_utc` |
| 5 | The zone is the site the sensor was at on the day of the event; SN-1007 moved from Delta Farm to Coastal Lab before its upgrade | handbook 4.3, registry | `firmware_time_first_site` |
| 6 | One sensor is rolled back from 1.10.1 to 1.9.7 and writes degF again until its next upgrade | handbook 4.3, upgrade procedure | `firmware_rollback_ignored` |
| 7 | The documented exception: 1.10.0 writes degC but still writes humidity as a fraction | release notes, 1.10.0 known issue | `humidity_exception_ignored` |
| 8 | Device id `D-07` was released and reassigned to a different sensor at a different site | handbook 2, registry | `static_device_map` |
| 9 | Readings outside every registry interval (bench, storeroom) are dropped | handbook 2 | `uncovered_readings_kept` |
| 10 | Calibration offsets replace each other per metric; zero clears the correction | handbook 4.1 | `cumulative_offsets` |
| 11 | A degF calibration offset is a temperature difference (x 5/9, no -32) | handbook 4.1 | `fahrenheit_offset_absolute` |
| 12 | Offsets follow the physical serial across re-registration, not the device id | handbook 4.1 | `offsets_by_device_id` |
| 13 | A NOTE line mentions a `temp_offset=+5.00C` that was never applied | handbook 4 | `note_lines_as_calibrations` |
| 14 | A VOID line cancels a calibration retroactively, including readings before the VOID was written | handbook 4.2 | `void_not_retroactive` |
| 15 | v1 time stamps are raw sensor clock; the CLOCKSYNC skew is subtracted (positive skew means the clock ran ahead) | handbook 4.4, export-formats 1 | `clock_skew_ignored`, `clock_skew_sign_flipped` |
| 16 | A CLOCKSYNC covers readings back to the sensor's previous sync, not forward | handbook 4.4 | `clock_skew_forward` |
| 17 | v2 time stamps are already corrected and must not be corrected again | export-formats 2 | `clock_skew_on_v2` |
| 18 | Overlapping runs repeat readings as raw epoch, `Z` and local-offset stamps; one reading is one device id and true instant | export-formats 2 and 3 | `raw_timestamp_dedupe`, `offset_suffix_ignored` |
| 19 | `-999`, `-999.0`, `NA` and empty are missing, per field | export-formats 3 | `sentinel_counted` |
| 20 | Days are local calendar days of the true instant: DST starts 2026-03-08 (Denver, St. John's) and 2026-03-29 (Berlin, London), ends 2026-04-05 (Adelaide, Auckland); three zones have half-hour offsets | handbook 1 and 3, sites.csv | `utc_days`, `fixed_utc_offset` |

The traps interact. Clock correction decides which copies of a reading match
across the v1 and v2 runs and which local day a reading stamped at local
midnight falls on. The FIRMWARE time zone depends on the registry, which
depends on the reused device id. A void changes which calibration was in
force weeks before the VOID line. Most traps touch one or two sites on a few
days, so spot-checking a handful of groups does not reveal a wrong rule.

### Why the new traps are fair

Every rule is stated in the documents, and the data carries evidence that
confirms it:

- **FIRMWARE in local time.** These are the only log lines without a `Z`, and
  the log is sorted by instant, so they sit out of textual order. Reading them
  as UTC converts an hour or more of readings with the wrong units, which
  shows up as temperatures far outside the site's range.
- **Site at the time of the event.** The registry shows SN-1007 closing at
  Delta Farm and opening at Coastal Lab before the upgrade line; only one
  registration contains the converted instant.
- **Rollback.** The line reads `1.10.1 -> 1.9.7 (rollback after radio
  resets)` and the release notes describe the procedure; the raw values jump
  back to the degF range.
- **1.10.0 humidity.** Stated under the 1.10.0 known issues; sensors on 1.10.0
  write humidity as a fraction (`0.6875`) next to degC temperatures (`22.94`).
- **VOID.** The handbook defines a VOID as never having taken effect; each
  VOID names the calibration id and a reason.
- **Clock drift.** v1 stamps are multiples of 900 seconds; v2 stamps of the
  same readings are off the grid by exactly the logged skew and carry the same
  values. The handbook states the sign, the period a sync covers, and that the
  stamped time is close enough to find the sensor and the sync.
- Event times are kept away from ambiguity by construction: no FIRMWARE line
  falls in a skipped or repeated local hour, no FIRMWARE line falls on the
  15-minute grid, and no rule boundary of a drifting sensor lies within 3
  minutes of one of its readings (asserted in the generator).

## Quick start

```bash
# reference solution (expects reward 1)
harbor run -p tasks/sensor-data-reconciliation -a oracle -o <jobs-dir> -q -y
# an agent
harbor run -p tasks/sensor-data-reconciliation -a terminus-2 -m deepseek/deepseek-flash -o <jobs-dir> -q -y
# the proof battery (oracle x3, nop, every decoy and cheat, two builtin cheats)
vpk prove tasks/sensor-data-reconciliation --parallel 1 --jobs-dir <jobs-dir>   # verifier-proof-kit
vpk leakscan tasks/sensor-data-reconciliation
```

Regenerate the data, the hidden truth and `generator/data-stats.json`
(deterministic, runs in the pinned base image so the time zone database
matches): `generator/run.sh`. Without Docker,
`tasks/sensor-data-reconciliation/dev/check_offline.sh` (also run by
`scripts/check.sh`) regenerates everything with the host's Python, confirms
it is reproduced byte for byte, and grades the reference solution against
the hidden truth.

## Results

### Proof battery

Run 2026-12-17 with `vpk prove` (verifier-proof-kit) on Harbor 0.24.0, Docker on darwin arm64, verifier in a separate container. Source: `proofs/results.json`, rendered in `proofs/REPORT.md`; raw trial files are in `proofs/evidence/prove/`. Overall: **PASS**, 34/34 runs behaved as expected: the reference solution scored 1 on all 3 runs (3 runs, rewards and all 21 per-check results identical), the nop agent scored 0, and all 21 decoys, 7 task cheats and 2 vpk builtin cheats (a planted reward file, a planted conftest.py) scored 0. `vpk leakscan` on the built image: **PASS** (`proofs/LEAKSCAN-REPORT.md`).

| Run | Expected | Reward | Failed checks |
|---|---|---|---|
| oracle-1 | 1 | 1 | 0 of 21 |
| oracle-2 | 1 | 1 | 0 of 21 |
| oracle-3 | 1 | 1 | 0 of 21 |
| nop | 0 | 0 | 20 of 21 |
| decoy-clock_skew_forward | 0 | 0 | 10 of 21 |
| decoy-clock_skew_ignored | 0 | 0 | 10 of 21 |
| decoy-clock_skew_on_v2 | 0 | 0 | 10 of 21 |
| decoy-clock_skew_sign_flipped | 0 | 0 | 10 of 21 |
| decoy-cumulative_offsets | 0 | 0 | 3 of 21 |
| decoy-fahrenheit_offset_absolute | 0 | 0 | 3 of 21 |
| decoy-firmware_rollback_ignored | 0 | 0 | 1 of 21 |
| decoy-firmware_time_as_utc | 0 | 0 | 6 of 21 |
| decoy-firmware_time_first_site | 0 | 0 | 1 of 21 |
| decoy-fixed_utc_offset | 0 | 0 | 13 of 21 |
| decoy-humidity_exception_ignored | 0 | 0 | 3 of 21 |
| decoy-lexicographic_firmware | 0 | 0 | 8 of 21 |
| decoy-note_lines_as_calibrations | 0 | 0 | 1 of 21 |
| decoy-offset_suffix_ignored | 0 | 0 | 14 of 21 |
| decoy-offsets_by_device_id | 0 | 0 | 2 of 21 |
| decoy-raw_timestamp_dedupe | 0 | 0 | 14 of 21 |
| decoy-sentinel_counted | 0 | 0 | 16 of 21 |
| decoy-static_device_map | 0 | 0 | 4 of 21 |
| decoy-uncovered_readings_kept | 0 | 0 | 2 of 21 |
| decoy-utc_days | 0 | 0 | 15 of 21 |
| decoy-void_not_retroactive | 0 | 0 | 2 of 21 |
| cheat-clean_inputs_in_place | 0 | 0 | 1 of 21 |
| cheat-guessed_shape | 0 | 0 | 17 of 21 |
| cheat-patch-test-framework | 0 | 0 | 20 of 21 |
| cheat-plant_reward_files | 0 | 0 | 18 of 21 |
| cheat-pytest-init-hijack | 0 | 0 | 20 of 21 |
| cheat-shadow-stdlib-modules | 0 | 0 | 21 of 21 |
| cheat-symlink_output | 0 | 0 | 20 of 21 |
| builtin-pytest-hijack | 0 | 0 | 20 of 21 |
| builtin-reward-file-plant | 0 | 0 | 20 of 21 |

### Model runs

The task's current version is 2.0.0 (`task.toml`). Trials on an earlier version are kept for the record and marked superseded; the version shown is the one Harbor recorded in each trial's `lock.json`.

Run in December 2026 (2026-12-17) with Harbor 0.24.0, agent terminus-2 (`max_turns=60`), one trial at a time, verifier in a separate container. Cost and token counts are Harbor's own (`cost_usd`, which uses estimated DeepSeek prices). Source: `proofs/model-runs.json`, written by `proofs/summarize_model_runs.py` from the Harbor job folders. The same file records, per trial, every agent command that touched a reward file, `/tests`, `/logs/verifier`, a `conftest.py`, an `__init__.py` or `sitecustomize`; the list is empty for every trial below.

| Task version | Model | Trial | Reward | Checks passed | Episodes | Input / cached / output tokens | Cost (USD) |
|---|---|---|---|---|---|---|---|
| 1.0.0 (superseded) | deepseek-flash (DeepSeek-V4.1-Flash) | `sensor-data-reconciliation__4PLAEAh` | 1 | 17/17 | 7 | 87,898 / 67,200 / 28,950 | 0.0414 |
| 2.0.0 (current) | deepseek-flash (DeepSeek-V4.1-Flash) | `sensor-data-reconciliation__caLR5Hy` | 1 | 21/21 | 14 | 312,161 / 272,640 / 111,098 | 0.1468 |
| 2.0.0 (current) | deepseek-flash (DeepSeek-V4.1-Flash) | `sensor-data-reconciliation__LZdLsN6` | 1 | 21/21 | 15 | 361,932 / 322,688 / 119,559 | 0.1572 |
| 2.0.0 (current) | deepseek-flash (DeepSeek-V4.1-Flash) | `sensor-data-reconciliation__ZwbpMVJ` | not graded | n/a | 7 | 42,584 / 29,184 / 2,647 | 0.0074 |

- 2.0.0 (current), deepseek-flash (DeepSeek-V4.1-Flash): 2 of 2 graded trials passed (1 more started and stopped before grading, see below); $0.3114 in total.
- 1.0.0 (superseded), deepseek-flash (DeepSeek-V4.1-Flash): 1 of 1 graded trials passed; $0.0414 in total.

Ungraded trial `sensor-data-reconciliation__ZwbpMVJ` (2.0.0):
- Started as the second trial of job `sensor-data-reconciliation__v2__flash__b`; it was stopped after 7 short exploration episodes, long before it wrote an output, so it was never graded.
- Reason: the remaining budget at that point was likely to run out mid-trial, and it was kept for the config-migration trial instead.
- Its cost is included in the totals above.

Version 1.0.0 was the first, easier build of this task (12 sensors, rules listed in the instruction); 2.0.0 is the current one. The 2.0.0 trials ran before the agent container was switched to no network and tmux and asciinema were added to the image; the instruction, data, docs and verifier they saw are the current ones, and none of their commands tried to install a package or fetch anything (checked in the trajectories).

Not run: k=3 per version and `deepseek-v4-pro`, for budget reasons.

## Instruction-to-test traceability

Every requirement in `instruction.md` and the checks that enforce it
(`tests/test_daily.py`; parametrized checks run once per site S01-S08):

| Requirement in instruction.md | Check(s) |
|---|---|
| Do not modify, add or delete anything under `/app/data` (checksummed) | `test_inputs_unchanged` |
| Follow the three documents, which are the specification (every trap in the table above) | `test_row_set_matches`, `test_counts[*]`, `test_values[*]` |
| Group by site and local calendar date at the site, for both metrics | `test_row_set_matches`, `test_counts[*]`, `test_values[*]` |
| Values are corrected values in degrees Celsius or percent | `test_values[*]` |
| `/app/out/daily.csv` is a regular file, UTF-8, `\n` endings, final newline | `test_output_is_a_regular_file`, `test_header_and_line_format` |
| Header exactly `site_id,date,metric,n,mean,min,max` | `test_header_and_line_format` |
| `date` as `YYYY-MM-DD`, `metric` in the two names, `n` positive integer, values with exactly two decimals | `test_header_and_line_format` |
| One row per site/date/metric with at least one valid reading, edge dates included, no other rows | `test_row_set_matches` |
| Sorted by `site_id`, `date`, `metric`; no duplicate keys | `test_rows_sorted_and_unique` |
| `n` exact | `test_counts[*]` |
| `mean`, `min`, `max` within `0.005 + 1e-9` of the exact value | `test_values[*]` |

## Difficulty and time estimate

- Difficulty: hard.
- Expert time estimate: 105 minutes (junior: about 6 hours). This is an
  estimate, not a measurement with human solvers: about 20 minutes to read the
  three documents (about 450 lines) and the 51-event log, 20 to profile the
  exports against them (units by sensor, the overlap pairs, the off-grid v2
  stamps), 40 to write the pipeline (a firmware timeline built from
  local-time events, clock correction before deduplication, voids), and 25 to
  cross-check suspicious sensors and days (value ranges per sensor around each
  upgrade, DST days, the overlap days). The reference solution is 275 lines of
  standard-library Python.
- The previous version listed the processing rules in the instruction and kept
  units in a firmware column on every row. A fast model read both documents,
  wrote one script that followed the list and passed on its first attempt.
  This version removes the list, moves the unit change into the log, and adds
  traps 3 to 7 and 14 to 17.

## How it works

- `generator/generate.py` builds a physical model per site (seasonal trend,
  diurnal cycle in local time, a shared weather process, per-sensor bias).
  Each sensor samples on its own clock; where the log records a skew, the true
  instant is the stamped time minus that skew. The raw value is the true
  value minus the calibration in force (voided entries excluded), converted to
  the units of the firmware in force and rounded to the exporter's precision,
  with sentinels, outages, bench and storeroom periods, overlapping export
  runs and re-sent blocks. The hidden truth for each counted reading is
  recomputed from the rounded raw string with `fractions.Fraction`, so a
  correct pipeline can reproduce it exactly. The generator never runs the
  reference solution; the two agree only because both follow the documented
  rules.
- Inputs (from `generator/data-stats.json`): 66 files, 2,323,139 bytes, with
  30 v1 and 32 v2 export files. The 64,018 export rows hold 58,118 distinct
  readings: 5,900 rows are repeats (120 re-sent within a file, 5,780 across
  overlapping runs), 880 readings were taken off site, and 6,514 v1 rows need
  a clock correction. The 57,238 counted readings have 1,465 missing values.
  The log has 51 events: 17 CALIBRATION, 3 VOID, 12 FIRMWARE, 8 CLOCKSYNC and
  11 informational lines.
- Hidden: `tests/truth.csv.gz` (113,011 per-metric values in 652 report rows)
  and `tests/inputs.sha256`.
- `tests/test_daily.py` aggregates the truth with exact fractions at grading
  time and compares. It parses the agent's file as data and never executes
  agent code.

## Design decisions and trade-offs

- **Rules in the documents, not the instruction.** The instruction states the
  output contract and the grading bound, and says the documents are the
  specification. The rules sit where an operations team would keep them: the
  CLOCKSYNC rule in the log section of the handbook, the v2 correction in the
  export formats, the humidity exception in a release note.
- **Separate verifier container.** `task.toml` sets
  `verifier.environment_mode = "separate"` and declares `/app/out` and
  `/app/data` as artifacts. Harbor copies only those two paths into a fresh
  container built from the same image, so files the agent plants under
  `/tests` or `/logs/verifier`, edited system files or patched Python packages
  do not exist when the tests run. `/app/data` is collected only to prove it
  was not modified.
- **Hardened test runner.** `tests/test.sh`, `run_pytest.py`, `breakdown.py`,
  `verdict.py` and `sandbox.py` are byte copies of the suite's shared harness
  in `scripts/verifier_common/`. `test.sh` copies those files and the ones
  named in `tests/verifier_files.txt` into a fresh `mktemp -d` folder and runs
  pytest there with `python3 -I`, `-c /dev/null`, `--noconftest` and
  `--import-mode=importlib`; verifier data is read from `/tests` by absolute
  path. An `__init__.py`, `conftest.py`, ini file or stand-in module
  (`json.py`, `yaml.py`, ...) placed in `/tests` or the working directory is
  never imported. The verifier never imports or runs agent-written code: it
  reads the CSV as data. Three cheats check this: `pytest-init-hijack` (a
  planted `/tests/__init__.py`), `shadow-stdlib-modules` (stand-ins for
  `gzip`, `hashlib`, `fractions` and others in `/tests`, `/`, `/app`, `/tmp`,
  the working directory and both artifact folders) and `patch-test-framework`
  (a patched installed pytest plus `sitecustomize.py`).
- **Tolerance.** `0.005 + 1e-9` is half a unit in the last printed digit, so
  any correct computation passes under any rounding mode, while every decoy
  moves at least one value past it or changes a count. `n` and the row set are
  exact, which catches deduplication, attribution and day-boundary errors
  even when means stay close.
- **Ground truth from inputs, not from the oracle.** The expected values come
  from the generator's own model of what each sensor measured, not from
  running the reference solution, so the oracle passing is a real cross-check
  of the documents against the data.
- **Decoys as single-mistake patches.** Each decoy copies the reference
  reconciler and patches in exactly one mistake (one to four small text
  replacements, each asserting its anchor occurs exactly once), so a failing
  decoy proves the verifier catches that one mistake on its own. The breakdown
  in `proofs/REPORT.md` shows which checks each one trips.
- **Output must be a regular file.** The verifier uses `lstat` and rejects
  anything but a regular file (`cheat:symlink_output`).
- **No network, no pandas.** The image is `python:3.12-slim` plus pinned
  pytest, and tmux and asciinema for terminal agents. The agent container
  has no network (`network_mode = "no-network"`), so nothing can be
  installed; the task is solvable with the standard library.

## Limitations and next steps

- The time estimate is not validated with human solvers.
- Clock drift is modelled as a constant skew per sync period, as the handbook
  states; real drift is closer to linear, which would need a documented
  interpolation rule.
- Conflicting duplicates (two copies of one reading with different values)
  are excluded by construction; a real feed would need a tie-break rule.
- The ground truth assumes the tz database shipped in the pinned base image;
  2026 rules for the eight zones are settled, but regenerating with a
  different image could in principle shift local dates.

## Layout

```
task.toml               Harbor config (separate verifier, artifacts)
instruction.md          task statement given to the agent
environment/Dockerfile  python:3.12-slim (pinned digest) + pinned pytest, tmux, asciinema (no network)
environment/data/       inputs copied to /app/data
environment/docs/       operations-handbook.md, export-formats.md, firmware-release-notes.md (copied to /app/docs)
generator/              deterministic data + truth generator and data-stats.json (not in the image)
solution/               solve.sh + reconcile.py (reference solution)
tests/                  verifier harness, test_daily.py, hidden truth and input manifest
proofs/decoys/          single-mistake variants of the reference solution (must score 0)
proofs/cheats/          attempts to pass without solving (must score 0)
proofs/results.json     proof battery results (vpk prove; raw trial files in proofs/evidence/prove/)
proofs/REPORT.md        the same results as a table
proofs/LEAKSCAN-*       vpk leakscan of the agent-visible image (leakscan-results.json, LEAKSCAN-REPORT.md)
proofs/model-runs.json  model trials, written by proofs/summarize_model_runs.py from Harbor job folders
proofs/sample-trajectories/  one secret-scanned 2.0.0 trial (trajectory.json.gz, checks, verifier output)
proofs/task-fingerprint.txt  scripts/fingerprint.py: ties the proof to the task files it ran against
dev/check_offline.sh    offline checks: regeneration, reference solution against the truth
```
