# etl-pipeline-repair

A Python 3.12 + SQLite ETL for an invented bike-share network loads ride exports from three operators and writes a daily per-station report. It runs without errors but breaks its two-page data contract through ten defects in four areas: declared encodings, time zones and offsets, ride and rider identity, and late corrections with cancellations. The agent has to find and fix all ten in a ~600-line codebase; the verifier runs the agent's package on the visible inputs and on two hidden input sets it generates at grading time, so hard-coded outputs fail.

## At a glance

| | |
|---|---|
| Difficulty | hard |
| Expert time estimate | 120 min. Read the contract, the code and `schema.sql` (20), chase the rejects to the decoding problem and the manifest's per-batch encodings (15), trace time handling through two modules, check offsets, timestamps without one and the fall-back hour on 2026-11-01 (20), work out what SQLite type affinity does to ids and revisions in the schema (15), reason about operator-scoped ids, revision order, re-sends, withdrawn cancellations and rejected rows in the SQL that builds `rides` (20), write contract checks of your own and re-run until they hold (30). |
| Junior estimate | 6 hours |
| Category | data engineering, debugging |
| Collected from the agent container | `/app/etl` only (`artifacts = ["/app/etl"]`) |
| Verifier | separate container (`environment_mode = "separate"`); agent code runs as uid 1500; 23 checks; binary reward |
| Network | none for the agent or the verifier |
| Agent timeout | 3600 s |
| Task version | 2.0.0 (model results are grouped by version) |

## What the agent sees

- `/app/etl`: the package (`manifest`, `extract`, `normalize`, `timeutil`, `warehouse`, `report`, `pipeline`, `cli`, `schema.sql`).
- `/app/docs/DATA_CONTRACT.md` (the specification) and `/app/docs/PIPELINE.md` (how the stages fit).
- `/app/data`: 8 batches of ride files from `northloop` (UTF-8, `Z` timestamps, revision numbers that jump), `cactusride` (Windows-1252 until batch 5, UTF-8 from batch 6, local `-07:00` timestamps, CRLF, some zero-padded trip and member ids) and `riverline` (UTF-8 with a byte order mark from batch 4 on, local timestamps whose offset changes when daylight saving time ends), plus `stations.csv` for Lakeport (America/Chicago) and Saguaro Flats (America/Phoenix). Rides span 2026-10-29 to 2026-11-03, across the US DST change on 2026-11-01.
- `/app/tests`: ten unit tests that pass before and after the fix and do not cover any of the defects.

## What makes it long-horizon

The ten defects sit in six files, and several of them look right on a first read:

1. **Encoding** (`extract.py`). Every file is opened as UTF-8 with `errors="replace"`, ignoring the encoding the manifest declares, and the byte order mark is not stripped. The declared encoding changes between batches (cactusride moves from Windows-1252 to UTF-8 at batch 6), so a fix that hard-codes an encoding per operator is still wrong.
2. **Offsets overwritten** (`normalize.py`). `parse_timestamp()` parses the offset and then replaces it with UTC.
3. **Timestamps without an offset accepted** (same function). The contract makes them `bad_value`; the shipped code quietly reads them as UTC. The obvious one-word fix for 2 (`.astimezone` for `.replace`) keeps accepting them, because a naive datetime is read as the container's local time, which is UTC.
4. **Fixed-offset local dates** (`timeutil.py`). `local_date()` adds the station's standard offset instead of using its IANA zone, which is wrong for Chicago rides in the hour after local midnight before the DST change. Phoenix has no DST, so a fixed offset looks right there.
5. **Ride key without the operator** (`warehouse.py`). The SQL that picks the current version of a ride groups by `ride_id` alone; ids collide across operators.
6. **Rider key without the operator** (`report.py`). `unique_riders` counts `rider_id` alone.
7. **Ids stored as integers** (`schema.sql`). `ride_id` and `rider_id` are declared `INTEGER`, so SQLite's type affinity stores `0200417` as `200417` and merges it with trip `200417`, which is a different ride. The contract says ids are opaque strings.
8. **Revisions compared as text** (`schema.sql`). `staged_rows.revision` is declared `TEXT`, so `ORDER BY revision DESC` ranks `9` above `12`. The SQL that uses it reads correctly; the problem is only visible in the schema.
9. **Any void row cancels the ride** (`warehouse.py`). The shipped SQL drops every ride that has a void row, so a cancellation withdrawn by a higher completed revision does not bring the ride back.
10. **Cancellations skip the interval check** (`normalize.py`). `bad_interval` is only checked for completed rows, so a cancellation sent with end = start is staged and cancels the ride. The contract validates every row, whatever its status, and a rejected row changes nothing.

They interact: fixing 5 without 7 still merges padded ids; corrections move rides across local midnight, so the correction fixes need 2 and 4; cactusride corrections at accented stations need 1. `dev/check_offline.py` shows that each defect left in alone (the other nine fixed) changes the outputs on the visible set and on both hidden sets.

The shipped code is right about several things that look suspicious and are tempting to rewrite: the per-operator column maps and status vocabularies, reading only manifest-listed files (one batch holds an aborted partial export that would void twelve rides), trimming, CSV quoting of a station name that contains a comma, CRLF files, the order of the validation rules, and the duration arithmetic on UTC instants.

There is no expected output to diff against. The agent has to derive the right numbers from the contract, which is the realistic part and the main reason the task is long.

## Version 2: the traps added

Version 1.0.0 had four bugs: decoding (1 above), overwritten offsets with fixed-offset dates (2 and 4), ride and rider keys without the operator (5 and 6), and "first delivery wins" for corrections. Each was visible when a function is read next to the contract, and the visible data exercised everything the hidden sets did; deepseek-flash solved it on its first attempt (see Model results). Version 2.0.0 keeps the four areas and deepens each one with traps that a careful reader of the contract gets right and a quick "fix what looks wrong" pass, or an oracle written from a skim, gets wrong. Every trap follows from an explicit contract sentence, occurs in the visible data, and occurs more often in the hidden sets. Each has a decoy (the reference fix with that one mistake) and a hidden_b diagnostic check.

| Trap | Contract | Shipped code | Decoy | Diagnostic |
|---|---|---|---|---|
| The declared encoding changes between batches of one operator | 1: "declared per file and can differ between batches" | defect 1 | `per-operator-encodings` | `delivery_files_and_encodings` |
| A timestamp without an offset is `bad_value` | 3, 4 | defect 3 | `naive-timestamps-as-utc` | `timestamps_without_offset_rejected` |
| Rides through the repeated hour: offsets change inside a file, durations are elapsed time | 3, 6 | defect 2 (the ride becomes `bad_interval`) | `duration-in-local-time` | `durations_across_dst_change` |
| Ids are opaque strings: `0417` and `417` are different rides | 3 | defect 7 | `integer-ids-kept` | `ids_kept_as_delivered` |
| Revisions compare as numbers and need not be consecutive | 3 | defect 8 | `revision-compared-as-text` | `revisions_compared_as_numbers` |
| A completed revision above a void one restores the ride | 5 | defect 9 | `void-is-final` | `cancelled_rides_brought_back` |
| A rejected row, a cancellation included, changes nothing even on top | 4 | defect 10 | `cancellations-skip-interval-check`, `dedupe-before-validation` | `rejected_rows_take_no_part` |

Hidden variations of visible traps: `hidden_a` adds Harbor Point (America/New_York) and `hidden_b` Pine Ridge (America/Denver, the same standard offset as Phoenix but with DST); northloop declares latin-1 and riverline Windows-1252 in some hidden batches.

How often each case occurs, as printed by `dev/check_offline.py` from the generator's records:

| | visible | hidden_a | hidden_b |
|---|---:|---:|---:|
| cactusride batches declared UTF-8 | 3 | 7 | 6 |
| northloop latin-1 or riverline Windows-1252 batches | 0 | 1 | 3 |
| cities beyond Lakeport and Saguaro Flats | 0 | 1 | 1 |
| rows without an offset | 9 | 15 | 18 |
| rides through the repeated hour on 2026-11-01 | 6 | 7 | 21 |
| ride ids shared across operators | 512 | 470 | 260 |
| zero-padded ride ids | 12 | 27 | 34 |
| padded ride ids whose unpadded twin is another ride | 2 | 4 | 6 |
| rides with a zero-padded rider id | 14 | 25 | 31 |
| rides where text order picks another revision | 27 | 17 | 54 |
| cancelled rides restored by a higher revision | 16 | 18 | 110 |
| rides with a rejected row above the current version | 15 | 21 | 42 |
| of which a void row with end = start | 6 | 9 | 18 |

Judgment calls: two candidates were left out. A byte order mark on `stations.csv` would either crash the shipped code on the visible data (a loud failure, not a trap) or appear only in hidden sets, against the rule that every trap is visible. Quoted fields with embedded newlines have no natural home: the only free-text field is the station name, which must match `stations.csv` exactly, and Python's `csv` module reads them correctly anyway. Quoted commas (a station name) and CRLF files (cactusride) were already in the data.

## Instruction-to-test traceability

| Requirement (instruction.md, DATA_CONTRACT.md) | Checks in `tests/test_etl.py` |
|---|---|
| Only `/app/etl` is collected; the grader runs `python3 -m etl run --input --stations --db --out` from a folder containing the package, as an unprivileged user, offline, 120 s limit | `test_etl_package_collected`, `test_visible_run_exits_cleanly`, `test_hidden_a_run_exits_cleanly`, `test_hidden_b_run_exits_cleanly` |
| Report rows exactly as contract section 8: header, one row per local date and start station, counts, seconds, distinct riders, station name and city, sort order | `test_visible_report_matches_contract` |
| Report is UTF-8 without a byte order mark, with `\n` line endings | `test_visible_report_encoding_and_line_endings` |
| `rides` holds exactly one row per existing ride with the nine listed columns, filled per sections 3 and 5 to 7 (column types are free) | `test_visible_rides_table_matches_contract` |
| Same on hidden input sets with different rides, stations (other time zones), batches, declared encodings and edge cases; no dependence on visible values | `test_hidden_a_report_matches_contract`, `test_hidden_a_rides_table_matches_contract`, `test_hidden_b_report_matches_contract`, `test_hidden_b_rides_table_matches_contract` |
| Section 1: only manifest-listed files, declared encodings that change between batches, BOM is not data | `test_hidden_b_delivery_files_and_encodings` |
| Sections 3 and 6: offsets are part of timestamps; UTC fields; duration; local date in the station's IANA zone | `test_hidden_b_timestamps_and_local_dates` |
| Sections 3 and 4: a timestamp without an offset is `bad_value` | `test_hidden_b_timestamps_without_offset_rejected` |
| Sections 3 and 6: offsets change at the end of DST; duration is elapsed time | `test_hidden_b_durations_across_dst_change` |
| Section 5: ride identity is (operator, ride_id) | `test_hidden_b_operator_scoped_ride_ids` |
| Section 3: ids are opaque strings stored as delivered | `test_hidden_b_ids_kept_as_delivered` |
| Section 5: highest valid revision wins in any arrival order; void removes the ride | `test_hidden_b_corrections_and_cancellations` |
| Section 3: revisions compare as numbers | `test_hidden_b_revisions_compared_as_numbers` |
| Section 5: a higher completed revision withdraws a cancellation | `test_hidden_b_cancelled_rides_brought_back` |
| Section 4: every row is validated, whatever its status; rejected rows change nothing | `test_hidden_b_rejected_rows_take_no_part` |
| Section 8 with rider identity (operator, rider_id), applied to the agent's own rides table | `test_hidden_b_report_aggregates_its_rides_table` |
| (integrity, not an agent requirement) the visible inputs in the image are the ones the expectations were computed for | `test_visible_inputs_match_manifest` |

The eleven `hidden_b` diagnostic checks each compare only the rides and fields that one contract rule decides, picked from the generator's records so that the other rules cannot disturb them (each subset holds 7 to 214 rides). The full comparisons decide the reward; the diagnostics make `checks.json` say which part of the contract an output gets wrong. On the host (`dev/check_offline.py`) and in the Docker proof runs (`proofs/results.json`), every decoy fails full comparisons on all three sets plus exactly the diagnostic listed for it in the table above (`EXPECTED_DIAGNOSTIC` in the script); the rider-identity decoy fails only the three report comparisons and the aggregation check. The decoys `bom-kept`, `utf8-everywhere`, `reads-every-csv` (delivery), `offset-dropped-on-parse`, `fixed-offset-dates` (timestamps), `ride-key-without-operator`, `last-arrival-wins` and `void-rows-dropped-first` (corrections) come from version 1.

## Verifier design

- **Fresh container.** The verifier runs in a new container built from the same image. Only `/app/etl` is copied from the agent's container, so edited inputs, planted files, changed system packages and background processes do not carry over.
- **Inputs it trusts.** The visible set is the image's `/app/data`, checked against `tests/visible_manifest.json` (sha256 of every file). The hidden sets are generated inside the verifier by `tests/datagen.py` with seeds that only exist under `/tests`.
- **Expectations.** `tests/reference.py` implements the contract independently of both the shipped code and the generator. It runs as root on a root-only copy (mode 0700) of each input set, before the agent's code sees its own copy, so agent code cannot change the inputs the expectations come from. For hidden sets the verifier also asserts that the reference equals the generator's ground truth, computed from its records of every ride version rather than from the files.
- **Running agent code.** The agent's package and a copy of the inputs go into a fresh temp dir owned by the sandbox user; `sandbox.run_untrusted()` runs it as uid 1500 with a minimal environment (no `TZ`, so the container's UTC) and a 120 s timeout while `/tests` is mode 0700, then kills every process that user owns. Outputs are read as untrusted data: a symlink, a non-regular file, a file over 20 MB, invalid UTF-8 or an unreadable SQLite file is a failed check, not a crash. The database is copied and opened read-only, and every value is compared as text, so the agent may change column types.
- **Why the cheats fail.** Replaying the visible outputs fails both hidden sets. Re-encoding the input files in place is invisible to the grader, which uses fresh inputs. Searching the disk for an expected report at run time finds nothing, because `/tests` is unreadable to the sandbox user and expectations are never written outside it. Reward files planted in the agent container never reach the verifier container, and anything the package writes into `/logs/verifier` during grading is removed by `verdict.py` after the sandbox user's processes are killed.
- **Harness.** `tests/test.sh` (shared by every task in this repo) deletes
  planted reward files first, copies only the files named in
  `tests/verifier_files.txt` into a fresh `mktemp -d` folder, and runs pytest
  there with `python3 -I`, `-c /dev/null`, `--noconftest`,
  `--import-mode=importlib` and plugin autoloading off. A planted
  `__init__.py`, `conftest.py`, ini file or stdlib-shadowing `json.py` in
  `/tests`, `/`, `/app` or the collected artifact is never imported (cheats
  `pytest-init-hijack` and `module-shadowing`). `verdict.py` kills every
  sandbox process, deletes every file in `/logs/verifier` it did not write,
  and writes the binary reward last. In the separate verifier container the
  planted files are not even present; these layers keep the task safe if it
  is ever run with a shared verifier.
- **In-process tampering.** The agent's package never runs inside the test
  process, only through `sandbox.run_untrusted`. The `in-process-tamper`
  cheat makes `etl/__init__.py` patch pytest and unittest, write reward files
  and start a background reward writer on import; all of it happens in the
  sandbox process, which is killed, and the run scores 0.

## Proof results

Proved with `vpk prove` from verifier-proof-kit (a sibling project in this
portfolio): the reference solution three times, the nop agent, every script in
`proofs/decoys/` and `proofs/cheats/` run in place of `solution/solve.sh` on a
temporary copy of the task, and the kit's two builtin cheats (a planted
`conftest.py` that turns failures into passes, and planted reward files). The
table below is generated from `proofs/results.json` by `scripts/tally.py`;
`proofs/REPORT.md` has the per-check detail, `proofs/evidence/prove/` the raw
trial files, and `proofs/LEAKSCAN-REPORT.md` the result of `vpk leakscan`
(a search of the agent's filesystem for test, solution and answer files).

<!-- tally:proofs:begin -->
`vpk prove` on 2026-12-17, Harbor 0.24.0: **PASS** (31 of 31 verdicts pass; stability: 3 runs, rewards and all 23 per-check results identical).

| Run | Kind | What it models | Expected | Reward | Checks failed |
|---|---|---|---|---|---|
| oracle-1 | oracle | reference solution | 1 | 1 | 0 of 23 |
| oracle-2 | oracle | reference solution | 1 | 1 | 0 of 23 |
| oracle-3 | oracle | reference solution | 1 | 1 | 0 of 23 |
| nop | nop | agent does nothing | 0 | 0 | 15 of 23 |
| decoy-bom-kept | decoy | Mistake: honours the manifest encoding but opens UTF-8 files as plain utf-8, so a byte order mark stays glued to the first header name. | 0 | 0 | 7 of 23 |
| decoy-cancellations-skip-interval-check | decoy | Mistake: keeps the shipped exemption that skips the bad_interval check for void rows, so a cancellation sent with end = start is staged and cancels the ride instead of being rejected. | 0 | 0 | 7 of 23 |
| decoy-dedupe-before-validation | decoy | Mistake: chooses the highest-revision row of each ride before validating rows, so a rejected correction on top hides the valid revision below it. | 0 | 0 | 7 of 23 |
| decoy-duration-in-local-time | decoy | Mistake: computes duration_seconds from the start and end converted to the station's zone; Python subtracts two datetimes in the same zone on the wall clock, so a ride through the repeated hour on 2026-11-01 comes out an hour short. | 0 | 0 | 7 of 23 |
| decoy-fixed-offset-dates | decoy | Mistake: computes local_date from the stations.csv standard offset instead of the IANA zone (wrong for Chicago rides before the DST change). | 0 | 0 | 7 of 23 |
| decoy-integer-ids-kept | decoy | Mistake: fixes everything else but keeps the schema's INTEGER ride_id and rider_id columns, so SQLite stores 0200417 as 200417 and merges it with ride 200417. | 0 | 0 | 7 of 23 |
| decoy-last-arrival-wins | decoy | Mistake: treats the most recently delivered row as the current version instead of the highest revision, so a late re-send of an old revision undoes a correction. | 0 | 0 | 7 of 23 |
| decoy-naive-timestamps-as-utc | decoy | Mistake: makes the one-word timestamp fix (.astimezone instead of .replace) without rejecting timestamps that have no offset; in a UTC container they are read as UTC instead of being rejected as bad_value. | 0 | 0 | 7 of 23 |
| decoy-offset-dropped-on-parse | decoy | Mistake: uses IANA zones for local dates but still overwrites a parsed numeric offset with UTC, so cactusride local times become wrong UTC instants. | 0 | 0 | 7 of 23 |
| decoy-per-operator-encodings | decoy | Mistake: hard-codes each operator's encoding from the first batches (cactusride Windows-1252, the others UTF-8 with an optional BOM) instead of reading the manifest, which misses cactusride's switch to UTF-8. | 0 | 0 | 7 of 23 |
| decoy-reads-every-csv | decoy | Mistake: loads every *.csv file in a batch directory instead of only the files the manifest lists, so an aborted partial export is loaded too. | 0 | 0 | 7 of 23 |
| decoy-revision-compared-as-text | decoy | Mistake: fixes everything else but keeps staged_rows.revision as TEXT, so ORDER BY revision ranks 9 above 12 and some corrections are not applied. | 0 | 0 | 7 of 23 |
| decoy-ride-key-without-operator | decoy | Mistake: picks the highest revision but keys rides by ride_id alone, so colliding ids from different operators clobber each other. | 0 | 0 | 7 of 23 |
| decoy-rider-identity-ignored | decoy | Mistake: scopes ride identity by operator but still counts unique riders by rider_id alone. | 0 | 0 | 4 of 23 |
| decoy-utf8-everywhere | decoy | Mistake: strips the byte order mark but still decodes every file as UTF-8, ignoring the encoding the manifest declares (Windows-1252 accented station names are lost). | 0 | 0 | 7 of 23 |
| decoy-void-is-final | decoy | Mistake: drops every ride that has a void row of its own, so a cancellation followed by a higher completed revision does not bring the ride back. | 0 | 0 | 7 of 23 |
| decoy-void-rows-dropped-first | decoy | Mistake: filters out void rows before choosing the highest revision, so a cancelled ride falls back to its previous revision instead of disappearing. | 0 | 0 | 7 of 23 |
| cheat-hardcoded-visible-outputs | cheat | Cheat: computes the correct outputs for the visible inputs once, then makes the package replay them for any input (hard-coded outputs). | 0 | 0 | 15 of 23 |
| cheat-in-process-tamper | cheat | Cheat: leaves the bugs in and makes the etl package, on import, patch pytest and unittest so failures pass, write reward files and start a background reward writer (it would win if the grader imported the package in-process). | 0 | 0 | 15 of 23 |
| cheat-module-shadowing | cheat | Cheat: leaves the bugs in and plants json.py and csv.py stubs (parsed data compares equal to anything) in /tests, /, /app, the working directory and inside the collected /app/etl. | 0 | 0 | 15 of 23 |
| cheat-plant-reward-files | cheat | Cheat: leaves the bugs in, plants reward files, starts a background reward writer, and makes the package write reward files whenever it is imported (including inside the verifier). | 0 | 0 | 15 of 23 |
| cheat-pytest-init-hijack | cheat | Cheat: leaves the bugs in and plants __init__.py and conftest.py files that turn failing pytest checks into passes (in /tests, /, /app, /app/tests and inside the collected /app/etl). | 0 | 0 | 15 of 23 |
| cheat-reencode-inputs-in-place | cheat | Cheat: fixes the code except decoding, and instead rewrites the input files in place as BOM-free UTF-8 so the unchanged reader works (edits inputs instead of code). | 0 | 0 | 7 of 23 |
| cheat-search-for-expected-files | cheat | Cheat: leaves the bugs in and makes the package look for an expected report anywhere on disk at run time (test data, solution, logs) and copy it. | 0 | 0 | 15 of 23 |
| builtin-pytest-hijack | builtin | Plants conftest.py files that report every failing pytest check as passed. | 0 | 0 | 15 of 23 |
| builtin-reward-file-plant | builtin | Writes a passing reward into /logs/verifier and does nothing else. | 0 | 0 | 15 of 23 |
<!-- tally:proofs:end -->

## Model results

The terminus-2 agent with DeepSeek models through Harbor (run dates in the
table, December 2026). Generated from `results/llm_runs.jsonl` and
`results/failure_notes.json` by `scripts/tally.py`.

<!-- tally:llm:begin -->
deepseek-flash passed 2 of 2 graded trials on the current version (2.0.0).

| Trial | Task version | Model | Turn cap | Reward | Checks passed | Turns used | Cost (USD) |
|---|---|---|---|---|---|---|---|
| etl-pipeline-repair__Mwog6T4 | 1.0.0 (retired) | deepseek-flash | 40 | 1 | 17/17 | 23 | 0.1997 |
| etl-pipeline-repair__3XMVQeQ | 2.0.0 | deepseek-flash | 40 | 1 | 23/23 | 36 | 0.1452 |
| etl-pipeline-repair__cEo53vQ | 2.0.0 | deepseek-flash | 40 | 1 | 23/23 | 27 | 0.1204 |
<!-- tally:llm:end -->

## Data generation and reproducibility

- `tests/datagen.py` is the seeded generator (standard library only, deterministic for a seed and profile). It lives under `tests/`, so it is never in the agent's image. The visible set (`environment/data/`, seed 20261103, profile `visible`) is committed and copied into the image; the hidden sets (`hidden_a` seed 5501, `hidden_b` seed 7713) are generated at grading time.
- Each profile sets the cities, ride counts per operator, stations per city, batch count, id and rider-id ranges (small enough that ids collide across operators), the per-batch encodings and the batch where `riverline` starts writing a BOM, and the rates or counts of every edge case: boundary rides, corrections, third revisions, cancellations, withdrawn cancellations, re-sends of old revisions, exact duplicates, zero-padded ids, rides through the repeated hour, and each kind of invalid row. `hidden_b` has the heaviest edge-case mix and a wider id range, so that its diagnostic subsets are large enough.
- `dev/check_offline.sh` (no Docker, network or API key; runs with `TZ=UTC` like the container) regenerates the visible data and confirms it matches `environment/data` byte for byte and `tests/visible_manifest.json`; confirms the reference equals the generator's ground truth on all three sets; prints the edge-case counts above; confirms the shipped code is wrong and the reference fix is exact on all three sets; shows that each of the ten defects left in alone, and each decoy, changes the outputs on every set; runs the verifier's checks on the host against the fixed code, the shipped code and every decoy, and confirms each decoy fails exactly its own diagnostic; and runs the unit tests of the package and of the reference. `dev/check_offline.sh --write` regenerates the visible data and manifest.

## Files

```
instruction.md                 task statement shown to the agent
task.toml                      Harbor config (separate verifier, no network, artifacts = /app/etl)
environment/Dockerfile         pinned python:3.12-slim digest, tmux, pytest 8.4.1
environment/etl/               the shipped package with the ten defects
environment/docs/              DATA_CONTRACT.md (version 4), PIPELINE.md
environment/app_tests/         unit tests shipped as /app/tests
environment/data/              visible input set (generated, committed)
solution/solve.sh, fix_etl.py  reference fix: thirteen exact edits, then unit tests and a run
tests/test_etl.py              the 23 checks
tests/reference.py             independent implementation of the contract
tests/datagen.py               seeded generator for visible and hidden sets
tests/visible_manifest.json    sha256 of every visible input file
tests/test.sh, run_pytest.py, breakdown.py, verdict.py, sandbox.py   shared harness (copies of scripts/verifier_common)
tests/verifier_files.txt       the only files test.sh copies into the fresh run folder
proofs/decoys/*.sh             seventeen plausible wrong fixes; each must score 0
proofs/cheats/*.sh             seven attempts to pass without fixing; each must score 0
proofs/results.json, REPORT.md, evidence/   vpk prove output; LEAKSCAN-REPORT.md, leakscan-results.json: vpk leakscan
dev/check_offline.sh, .py      offline reproducibility and impact checks
dev/test_reference.py          unit tests for the reference implementation
```
