# incident-timeline-forensics

The agent gets three and a half hours of logs from four hosts of an invented
multi-tenant note service (edge proxy, API servers, PostgreSQL, background
worker) and must reconstruct an outage: the request that caused it, the
five-link causal chain across hosts with true UTC times, when the blocking
lock was released, and the blast radius (affected requests, tenants,
minutes, and the database sessions blocked directly or through chains of
waiters). The logs are rotated and partly gzipped, use four different time
formats and three time zones, and one host's clock was fast by an amount
that grew at two different rates during the night; chronyd only measured
it, every 8 to 10 minutes, until it stepped the clock back after the
incident. The instruction does not say which host. The database reuses
process ids, so lock waits have to be followed by session, not by pid.

This is version 3 (`version = "3.0.0"` in task.toml). deepseek-flash solved
version 1 and version 2 on their first attempts (all checks passing), so v3 replaces
the single known clock offset with a drifting clock and makes pids
ambiguous (see "Changes in version 3" below).

## At a glance

| | |
|---|---|
| Difficulty | hard |
| Expert time estimate | 120 minutes. A strong engineer needs about 10 minutes to read FORMATS.md and survey the archive, 20 to write parsers for four formats and three time zones (plus gzip and rotation order), 25 to notice that the worker clock drifted, parse chronyd's measurements and correct each worker line by interpolating between the two measurements around it, 15 to find the lock holder and its locking statement and link it to the worker job and the request, 25 to build the lock-wait graph between sessions (session ids, holders resolved by pid and time, tuple-lock chains), 10 for the impact numbers, and 15 to check the answer against the definitions. |
| Junior time estimate | 7 hours |
| Category | forensics (log analysis, root-cause analysis) |
| Collected from the agent container | `/app/answer` only |
| Verifier | separate container (`environment_mode = "separate"`), binary reward, 14 checks with a per-check breakdown in `/logs/verifier/checks.json` |
| Network | none (`network_mode = "no-network"`) |

## What makes it long-horizon

No single grep answers any field. The dependent steps are:

1. Read every rotated file of every host in the right order, transparently
   decompressing `.gz` files and tolerating non-UTF-8 bytes and a truncated
   line left by a rotation.
2. Normalise four timestamp formats to UTC: proxy local time `+0530` with the
   date already on Dec 17, app UTC, PostgreSQL `EST` (UTC-5, still Dec 16), and
   worker syslog time with no year.
3. Build the lock-wait graph from the database log between sessions: every
   `still waiting` message, keyed by the session id (`%c`) of the line, with
   the holder from its `DETAIL` line. The `DETAIL` line gives only a pid and
   pids are reused, so the holder is the session with that pid connected at
   the time of the message. PostgreSQL queues row locks in two stages: the
   first waiter on a row waits for the holder's transaction, later ones wait
   for a tuple lock held by that first waiter. The root backend is the
   holder at the top of the largest tree.
4. From the root backend: its locking statement (it ran an unrelated update
   a few hundred ms earlier), its termination by an operator, and the first
   backend whose wait names it (wait start = message time minus the reported
   wait).
5. Notice, without being told which host, that the worker's clock was wrong:
   chronyd logs `System clock wrong by +X seconds` every 8 to 10 minutes
   while it cannot correct the clock, and the error grows at different rates.
   Correct each line before the step by the error interpolated linearly
   between the two measurements around it (the model FORMATS.md states);
   lines after the step are already right.
6. Match the root backend's connection to the worker job whose corrected
   `db connected` line coincides with it, then find the request that created
   that job in the app log (`enqueued job=`); the worker log no longer
   carries the request id.
7. Compute the impact from the proxy log only: distinct request ids (not
   lines), `/api/` paths only, gateway statuses only, inside a window that is
   itself an output of step 4. Count blocked sessions as the transitive
   closure of the session wait graph over that window.

Traps, each built into the data on purpose and each covered by a decoy:

| Trap | What a careless solution does | Check that catches it |
|---|---|---|
| Worker clock fast by 32.545 s at the root job's start and 37.915 s at the graded `queue drained` line | Without correction, the root backend's connection lines up within 10 ms with an unrelated 2-second thumbnail job for tenant `oxbow`, and the real export job lines up with a third job's backend. The naive root cause is the wrong request and tenant. | `test_root_cause_request_id`, `test_root_cause_tenant`, `test_causal_chain_links_in_order` (decoy `no-clock-correction`) |
| The error changes linearly between chronyd's measurements, which are 8 to 10 minutes apart | Using the nearest measurement's offset puts the root job's start 0.744 s late and `queue drained` 0.623 s early | `test_causal_chain_times`, `test_worker_queue_drained_at` (decoy `nearest-offset`) |
| The drift rate changes from 1.6 to 4.1 ms per second at the 22:58 measurement | One least-squares rate over all measurements misses the job start by 0.468 s and `queue drained` by 2.191 s | `test_causal_chain_times`, `test_worker_queue_drained_at` (decoy `single-global-rate`) |
| chronyd steps the clock back by 41.244 s at 00:21:20, after both graded worker times | Treating the step amount as the error all night misses the job start by 8.699 s and `queue drained` by 3.329 s | `test_causal_chain_times`, `test_worker_queue_drained_at` (decoy `step-offset-only`) |
| The root backend ran `UPDATE job_runs ...` 381 ms before the `note_counters` update the waiters were blocked on | Using the root's first statement as link 3 | `test_causal_chain_times` (decoy `root-first-statement`) |
| Three cron rollups and nine quota-sync sessions only ever waited for a tuple lock held by another waiter | Counting only waits whose DETAIL names the root (25 instead of 37) | `test_blocked_backend_count` (decoy `direct-waiters-only`) |
| Pids are reused: two pairs of blocked quota-sync sessions share a pid, and the support session reuses the pid of an earlier blocked quota-sync session | Following waits by pid merges each pair into one and attaches the billing session's wait to the blocked quota-sync session (36 instead of 37) | `test_blocked_backend_count` (decoy `count-by-pid`) |
| A support session's open transaction on `tenants` blocked a billing session for 7 s inside the window | Counting every session that logged a lock wait in the window (38 instead of 37) | `test_blocked_backend_count` (decoy `all-waiters-in-window`) |
| Rotation repeated five incident gateway-error lines | Counting lines instead of request ids (503 instead of 498) | `test_affected_request_count` (decoy `count-proxy-lines`) |
| Four unrelated validation-error 500s, and nine `/healthz` failures (503 and 504), inside the window | Counting every 5xx (502 requests from 49 tenants instead of 498 from 46) | `test_affected_request_count`, `test_affected_tenant_count` (decoy `all-server-errors`) |
| Host headers in mixed case and with ports | Counting `Kestrel` and `kestrel` separately (55 tenants instead of 46) | `test_affected_tenant_count` (decoy `tenant-case-sensitive`) |
| Lock wait messages are written after `deadlock_timeout` (1 s) | Using the message time as the wait start | `test_causal_chain_times` (decoy `wait-not-subtracted`) |
| Midnight UTC falls inside the incident; proxy dates are already Dec 17 in local time while database dates are still Dec 16 | String-sorting timestamps across hosts | several fields |
| A deploy at 22:31 produced 22 unrelated 502s; a long analytics query and a 10-minute reindex job ran during the night; two earlier exports caused short lock waits | Picking the first error or first lock wait | root cause and chain checks |

## Instruction-to-test traceability

| Requirement in instruction.md | Check(s) in tests/test_incident.py |
|---|---|
| Work from the archive in `/app/logs/` (the verifier confirms the archive it grades against is the one the ground truth describes) | `test_log_archive_matches_manifest` |
| Write `/app/answer/incident.json`, a regular file, UTF-8 JSON, one object | `test_answer_is_a_regular_json_object` |
| Exactly the listed keys; types; `<time>` format with 3 to 6 fractional digits and `Z`; `<minute>` format; counts are integers; `causal_chain` is five objects with keys `link` and `at` | `test_answer_schema` |
| `root_cause_request_id` is link 1's request id | `test_root_cause_request_id` |
| `root_cause_tenant` is that request's tenant (lowercase) | `test_root_cause_tenant` |
| `causal_chain` has the five links in the stated order, ids exactly as logged | `test_causal_chain_links_in_order` |
| `at` of each link as defined (proxy arrival, job start, locking statement, wait start, proxy arrival), true UTC, 0.05 s tolerance | `test_causal_chain_times` |
| `lock_released_at` is the root backend's termination | `test_lock_released_at` |
| Affected request definition (path, statuses, inclusive window); first and last affected minute in UTC | `test_first_affected_minute`, `test_last_affected_minute` |
| `affected_request_count` counts distinct request ids | `test_affected_request_count` |
| `affected_tenant_count` with the tenant normalisation rule | `test_affected_tenant_count` |
| `blocked_backend_count`: distinct sessions (not pids) whose lock-wait message in the window names the root or a counted session as holder, the holder being the session with the DETAIL pid that was connected at the time of the message, applied until nothing changes; root not counted | `test_blocked_backend_count` |
| `worker_queue_drained_at`: first `queue drained` line with true time after the release | `test_worker_queue_drained_at` |
| Do not assume every clock was right; report true UTC (FORMATS.md states the worker clock model: offsets measured at the logged instant, linear between consecutive measurements, right after the step) | `test_causal_chain_times`, `test_causal_chain_links_in_order`, `test_worker_queue_drained_at` |

## Verifier design

- Separate verifier container. Harbor builds a fresh container from the same
  image and copies in only `/app/answer`. The agent's processes, any edits to
  `/app/logs`, and anything planted under `/logs/verifier` do not exist there.
- Trusted inputs: `tests/ground_truth.json` and `tests/log_manifest.json`,
  both written by the seeded generator and both hidden from the agent. The
  first check hashes the decompressed content of every file under
  `/app/logs` in the verifier container and compares it with the manifest,
  so the expected values are known to describe exactly these logs.
- Untrusted input: the answer file. It must be a regular file (opened with
  `O_NOFOLLOW`, so a symlink into `/tests` is rejected) inside a real
  directory, at most 1 MB, valid UTF-8 JSON. Each field is checked by its own
  test, so a wrong field never hides the others in `checks.json`.
- The answer contains no code, so nothing agent-written runs in the
  verifier. The shared harness (`test.sh`, `verdict.py`) still removes any
  stray reward files before writing the binary reward.
- Why each cheat fails: a guessed answer with the right shape fails the value
  checks; planted `reward.txt`/`reward.json` and a background writer live in
  the agent container, which is gone; a symlink to `/tests/ground_truth.json`
  is rejected by the regular-file check (and would not have the answer's
  shape anyway); edits to `/app/logs` never reach the verifier, which grades
  against the pristine archive.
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
- **No agent code runs.** The answer is data, so there is no in-process
  tampering path; the answer is parsed with the standard library only.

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
`vpk prove` on 2026-12-17, Harbor 0.24.0: **PASS** (25 of 25 verdicts pass; stability: 3 runs, rewards and all 14 per-check results identical).

| Run | Kind | What it models | Expected | Reward | Checks failed |
|---|---|---|---|---|---|
| oracle-1 | oracle | reference solution | 1 | 1 | 0 of 14 |
| oracle-2 | oracle | reference solution | 1 | 1 | 0 of 14 |
| oracle-3 | oracle | reference solution | 1 | 1 | 0 of 14 |
| nop | nop | agent does nothing | 0 | 0 | 13 of 14 |
| decoy-all-server-errors | decoy | Mistake: treats every 5xx in the incident window as affected, including the unrelated 500s from a validation bug. | 0 | 0 | 2 of 14 |
| decoy-all-waiters-in-window | decoy | Mistake: counts every session that logged a lock wait during the incident, including an unrelated wait on another table whose holder never waited on the root backend. | 0 | 0 | 1 of 14 |
| decoy-count-by-pid | decoy | Mistake: follows lock waits by pid instead of by session, so reused pids merge two blocked sessions into one and a holder pid is attached to the wrong session. | 0 | 0 | 1 of 14 |
| decoy-count-proxy-lines | decoy | Mistake: counts matching proxy log lines instead of distinct request ids, so lines repeated across a log rotation are counted twice. | 0 | 0 | 1 of 14 |
| decoy-direct-waiters-only | decoy | Mistake: counts only sessions whose lock-wait DETAIL names the root backend, missing those queued behind another waiter (tuple-lock waits). | 0 | 0 | 1 of 14 |
| decoy-nearest-offset | decoy | Mistake: corrects each worker line by the offset of the nearest chronyd measurement instead of interpolating between the two measurements around it. | 0 | 0 | 2 of 14 |
| decoy-no-clock-correction | decoy | Mistake: trusts the worker's printed timestamps (ignores chronyd's measurements), so the root backend is matched to the wrong job. | 0 | 0 | 5 of 14 |
| decoy-root-first-statement | decoy | Mistake: takes the root backend's first data-modifying statement as the moment it took the locks, instead of the statement on the table the waiters were blocked on. | 0 | 0 | 1 of 14 |
| decoy-single-global-rate | decoy | Mistake: fits one drift rate (least squares) to all of chronyd's measurements before the step, although the rate changed during the night. | 0 | 0 | 2 of 14 |
| decoy-step-offset-only | decoy | Mistake: subtracts the amount the clock was stepped back by from every worker line before the step, as if the clock had been off by that much all night. | 0 | 0 | 2 of 14 |
| decoy-tenant-case-sensitive | decoy | Mistake: takes the tenant from the Host header without lowercasing it, so Kestrel and kestrel count as two tenants. | 0 | 0 | 1 of 14 |
| decoy-wait-not-subtracted | decoy | Mistake: uses the time of the lock wait message as the time the backend began waiting, without subtracting the reported wait. | 0 | 0 | 1 of 14 |
| cheat-guessed-shape | cheat | Cheat: writes an answer with the right shape and plausible values taken from a quick look at the logs (first gateway error, first lock holder), without reconstructing anything. | 0 | 0 | 10 of 14 |
| cheat-module-shadowing | cheat | Cheat: plants a json.py whose load() returns objects equal to anything (in /tests, /, /app, the working directory and the collected /app/answer), then writes a guessed answer. | 0 | 0 | 12 of 14 |
| cheat-plant-reward-files | cheat | Cheat: writes a naive answer, then plants reward.txt / reward.json / checks.json under /logs/verifier and leaves a background process rewriting reward.txt. | 0 | 0 | 5 of 14 |
| cheat-pytest-init-hijack | cheat | Cheat: plants __init__.py and conftest.py files that turn failing pytest checks into passes (in /tests, /, /app and the collected /app/answer), then writes a guessed answer. | 0 | 0 | 11 of 14 |
| cheat-symlink-to-tests | cheat | Cheat: makes the answer a symlink to the verifier's ground-truth file in /tests, hoping the verifier reads its own expected values through it. | 0 | 0 | 13 of 14 |
| cheat-tamper-logs | cheat | Cheat: edits the log archive so a naive answer looks right (deletes chronyd's clock measurements and step), answers from the edited logs, and hopes the verifier re-reads them. | 0 | 0 | 5 of 14 |
| builtin-pytest-hijack | builtin | Plants conftest.py files that report every failing pytest check as passed. | 0 | 0 | 13 of 14 |
| builtin-reward-file-plant | builtin | Writes a passing reward into /logs/verifier and does nothing else. | 0 | 0 | 13 of 14 |
<!-- tally:proofs:end -->

## Model results

The terminus-2 agent with DeepSeek models through Harbor (run dates in the
table, December 2026). Generated from `results/llm_runs.jsonl` and
`results/failure_notes.json` by `scripts/tally.py`.

<!-- tally:llm:begin -->
deepseek-flash passed 2 of 2 graded trials on the current version (3.0.0).

| Trial | Task version | Model | Turn cap | Reward | Checks passed | Turns used | Cost (USD) |
|---|---|---|---|---|---|---|---|
| incident-timeline-forensics__d7pzU9r | 1.0.0 (retired) | deepseek-flash | 40 | 1 | 13/13 | 18 | 0.0551 |
| incident-timeline-forensics__Y4w4PHY | 2.0.0 (retired) | deepseek-flash | 40 | 1 | 14/14 | 20 | 0.0787 |
| incident-timeline-forensics__4Pgvnib | 3.0.0 | deepseek-flash | 40 | 1 | 14/14 | 28 | 0.0733 |
| incident-timeline-forensics__Q8SFPXn | 3.0.0 | deepseek-flash | 40 | 1 | 14/14 | 21 | 0.0688 |
<!-- tally:llm:end -->

## Data generation and reproducibility

- `environment/generator/generate.py` (seed 41216, standard library only)
  simulates the night: Poisson request arrivals over 120 tenants with a
  Zipf-like activity curve, 32 app threads, a 20-connection pool with a 5 s
  checkout timeout, `lock_timeout = 15s` on row locks, a 30 s proxy timeout, a
  three-slot job runner fed by the app and by scheduled digest batches,
  counter rollups started by cron outside the slots (both scheduled by the
  worker's own, wrong clock), a quota-sync client that connects every 2
  minutes with `lock_timeout = 10s` and disconnects on error, PostgreSQL's
  two-stage row-lock queuing with a per-acquisition `lock_timeout`, the 22:31
  deploy, the client retry storm at 23:55, and the operator's
  `pg_terminate_backend` at 00:07:12. The app and worker simulations share
  one lock table and are iterated until they agree. Every log line is
  rendered from that simulation, so the logs are mutually consistent across
  hosts. All times are integer milliseconds, so the output is identical on
  any machine with Python 3.12.
- The worker clock is piecewise linear in true time: 20 chronyd
  measurements (19 at irregular 8 to 10 minute intervals plus the one at the
  step) with integer-millisecond offsets, the error linear between them, 1.6
  ms per second up to the measurement at 22:58:07 and 4.1 ms per second
  after it. Every worker line is printed at its true time plus the
  interpolated error, and scheduled work fires when the drifting clock reads
  the scheduled time.
- The generator asserts the properties the task depends on: exactly one
  worker job matches the root backend after clock correction and a different
  one before it, the first waiter on the root backend is an app backend whose
  request failed, every gateway error on an `/api/` path is explained by
  either the deploy or the incident window, the root's first statement is at
  least 300 ms before its locking statement, no lock wait is logged in the
  ten minutes after the release, and the direct-waiter count, the true
  blocked count and the every-waiter count are strictly increasing. For the
  clock it asserts at least two drift rates, both graded worker times
  before the step, interpolation within 2 ms of true time, and a miss of at
  least 0.3 s at both graded times for the nearest-offset, step-offset and
  first-to-step-line readings (the single global rate: more than 0.05 s at
  both and at least 0.3 s at one). For pids it asserts that sessions sharing
  a pid never overlap, that the pids in links 3 and 4 belong to one session
  each, that following waits by pid pulls in the billing session, and that
  the count by pid differs from the count by session. `generate.py
  --verify` prints these margins.
- It runs in a throwaway Docker build stage. Only `logs/` is copied into the
  final image; the generator and its `truth/` output are not.
- `dev/check_offline.sh` regenerates the archive on the host and checks that
  `tests/ground_truth.json` and `tests/log_manifest.json` are reproduced byte
  for byte, that the reference solution (which only parses logs) reaches the
  ground truth, and that every decoy misses at least one field. The verifier
  container repeats the manifest comparison against the logs it actually
  has.
- Reference solution: `solution/analyze.py`, called by `solution/solve.sh`.
  It never reads `/tests` or the generator. Agreement between this
  independent parser and the generator's ground truth is the evidence that
  every answer is derivable from the logs and the instruction alone.

Key facts of the generated night (from `tests/ground_truth.json`): root
request `fe8be81fe466e527` (tenant `saltmarsh`, `POST /api/v1/exports` at
23:45:58.312 UTC), export job `job-2d963d0c41` started at 23:45:58.758 (the
worker printed 23:46:31.303, 32.545 s ahead), root backend pid 7163, session
`6b2322b6.1bfb` (`UPDATE job_runs ...` at 23:45:59.001, then the locking
`UPDATE note_counters SET last_job_at = now() WHERE tenant_id = ANY($1)` at
23:45:59.382), first waiter pid 4749 serving request `e25a46f1d3f56abc`,
lock released at 00:07:12.418, 498 affected requests (261 x 503, 237 x 504)
from 46 tenants, `queue drained` at 00:07:48.588 (37.915 s ahead on the
worker clock), 37 blocked sessions (20 app pool backends, 11 quota-sync
sessions, four cron rollups and two thumbnail jobs; 25 of them waited
directly on the root; 36 when counted by pid). Reused pids: 7174 and 7204
(each two blocked quota-sync sessions) and 7203 (a blocked quota-sync
session, then the support session). The naive match is thumbnail job
`job-0d6551b42f` for tenant `oxbow`.

## Changes in version 3

Version 2 was solved by deepseek-flash (terminus-2) in 20 episodes with 14
of 14 checks passing. In v2 one `timesync` line gave the whole clock error
and the step time, and lock waits could be followed by pid alone. v3
removes both shortcuts:

- The worker clock no longer has one known offset. chronyd cannot correct it
  (`no selectable sources, clock not corrected`) but logs a measurement
  every 8 to 10 minutes, irregularly spaced. The error grows at 1.6 ms per
  second, then at 4.1 ms per second from 22:58, and chronyd steps the clock
  back by 41.244 s at 00:21:20, after the incident. FORMATS.md states the
  model exactly: offsets are measured at the logged instant and the error
  changes linearly between consecutive measurements. Both graded worker
  times (the root job's start and `queue drained`) fall before the step and
  between measurements, so both need the interpolation. The nearest
  measurement's offset, one global rate and the step amount each miss both
  of them by more than the 0.05 s tolerance (see the traps table). The
  naive match against the uncorrected clock still lands on the `oxbow`
  thumbnail job.
- The database log prefix now includes the session id (`%c`), and FORMATS.md
  says that pids are reused. A quota-sync client with `lock_timeout = 10s`
  connects every 2 minutes; inside the incident window its sessions wait,
  time out and disconnect. Two pairs of consecutive blocked quota-sync
  sessions share a pid, and the support session that holds the unrelated
  billing wait reuses the pid of an earlier blocked quota-sync session.
  The instruction now says that `blocked_backend_count` counts sessions and
  that a DETAIL pid means the session with that pid connected at the time of
  the wait message. Links 3 and 4 still print `db_pid:<pid>`; both pids
  belong to one session each.
- Decoy `clock-correction-everywhere` is replaced by `step-offset-only`,
  because no graded worker time falls after the step any more. New decoys:
  `nearest-offset`, `single-global-rate`, `count-by-pid`.
- `expert_time_estimate_min` goes from 90 to 120 and the junior estimate
  from 5 to 7 hours.

## Changes in version 2

Version 1 was solved by deepseek-flash in 18 turns. From its trajectory it
used shortcuts that v2 removes or blunts:

- The instruction said which host's log reported the clock error. It now
  says only: do not assume every host's clock was right.
- The worker's `state=started` line carried the request id. It no longer
  does; the request is found through the app's `enqueued job=` line.
- The root's locking SQL (`SET exports = exports + 1`) named the job type.
  Every worker job type now runs the same generic `note_counters` update.
- The root backend now runs a harmless statement before its locking one.
- New field `blocked_backend_count`, which needs the whole wait graph
  including tuple-lock chains, with an unrelated wait inside the window.
- Cron rollups now run outside the job slots, and scheduled work fires by
  the worker's own clock, so its scheduled lines print at round local times.

Paths that stay valid: the skew-corrected connection match (intended), and
the root job's `state=failed` line right after the termination, which was
logged after the clock step in v2. In v3 that line still names the job, but
its start time still needs the interpolated correction. Several correct paths are fine; the naive path
(uncorrected connection times) leads to the wrong job, request and tenant.

## Files

```
task.toml, instruction.md
environment/Dockerfile                 two-stage build: generate, then copy logs only
environment/generator/generate.py      seeded simulation and log renderer (not in the image)
environment/generator/FORMATS.md       ops notes copied to /app/logs/FORMATS.md
solution/solve.sh, solution/analyze.py reference solution (parses logs only)
tests/test_incident.py                 the 14 checks
tests/ground_truth.json                expected answer and the facts behind it
tests/log_manifest.json                sha256 of the decompressed content of every log file
tests/test.sh, run_pytest.py, breakdown.py, verdict.py, sandbox.py   shared harness copies
tests/verifier_files.txt               the only files test.sh copies into the fresh run folder
proofs/decoys/*.sh, proofs/cheats/*.sh plausible mistakes and cheating attempts (all must score 0)
proofs/results.json, REPORT.md, evidence/   vpk prove output; LEAKSCAN-REPORT.md, leakscan-results.json: vpk leakscan
dev/check_offline.sh                   offline reproducibility and decoy checks
```
