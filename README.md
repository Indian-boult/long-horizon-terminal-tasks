# long-horizon-terminal-tasks

**Six long terminal tasks for agent RL, each with a verifier that was attacked with wrong answers and cheats before it was trusted.**

Original long-horizon terminal tasks in Harbor format: each needs 75 to 120
minutes from a strong engineer (estimates recorded in each `task.toml`), takes
many dependent steps and states exactly what a correct result is. Each ships
a reference solution, plausible wrong solutions (decoys) and cheating
attempts that are all run against the verifier, plus measured runs of an LLM
agent.

## At a glance

| Number | What it stands for |
|:---:|:---|
| **6** | original Harbor tasks, 75 to 120 expert minutes each |
| **9&nbsp;to&nbsp;21** | plausible wrong solutions (decoys) per task, every one scored 0 |
| **6&nbsp;to&nbsp;10** | cheats per task, plus 2 vpk builtin cheats, every one scored 0 |
| **3/3** | reference solution runs scoring 1 on every task, same per-check results each time |
| **18&nbsp;of&nbsp;18** | graded DeepSeek-V4.1-Flash trials passed: well-proved tasks, not yet hard for the model |
| **2.9201&nbsp;USD** | total model spend across every trial |

## How it works

```mermaid
flowchart TB
    A["Build the task<br/>environment and reference solution"] --> B["Write wrong answers<br/>decoys and cheats"]
    B --> C["Prove the verifier with vpk<br/>oracle scores 1, wrong runs score 0"]
    C --> D["Run the model<br/>DeepSeek-V4.1-Flash, turn-capped"]
    D -->|"model passed"| E["Make the task harder<br/>new traps and decoys, new version"]
    E --> B
    D -->|"final version"| F["Commit the results<br/>scripts/check.sh re-tallies every number"]
```

## Why it matters for post-training

An RL environment or an agent benchmark is only as good as its reward: a
verifier that accepts a shortcut teaches the shortcut, and an ambiguous
answer punishes correct work. Every task here answers three questions.

- **Can it be solved from what the agent sees?** The reference solution
  derives every answer from the environment, never from hidden data, and is
  run three times.
- **Does the verifier fail the wrong answers people actually give?** Each
  task has 9 to 21 decoys (counts in the proof table below), each modelling
  one specific plausible mistake, and each must score 0.
- **Can it be gamed?** Each task has 6 to 10 cheats plus the kit's builtin
  cheats, all of which must score 0 (the cheat types are listed under
  [Proof method](#task-format-verifier-and-proof-method)).

## Quick start

```bash
scripts/check.sh            # every offline check: secrets, static checks, data
                            # regeneration, reference implementations, re-tally
                            # of all reported numbers (no Docker, no API key)

harbor run -p tasks/git-regression-hunt -a oracle -o "$PWD/jobs/demo" -q -y   # reference solution
harbor run -p tasks/git-regression-hunt -a nop    -o "$PWD/jobs/demo" -q -y   # must score 0

# full proof of one task (verifier-proof-kit, a sibling project)
vpk prove tasks/etl-pipeline-repair --timeout-sec 4500 --parallel 2
vpk leakscan tasks/etl-pipeline-repair

# model runs (needs DEEPSEEK_API_KEY in your environment, never committed)
scripts/run_llm.sh incident-timeline-forensics deepseek/deepseek-flash 3 40
scripts/tally.py --write    # regenerate the tables below from results/
```

Requirements: Harbor 0.24.0, Docker, `uv` (check.sh creates a Python 3.12
virtualenv with pytest 8.4.1, PyYAML 6.0.2 and jsonschema 4.23.0), and a C
compiler for the C library task's offline check (skipped without one).

## Contents

- [Tasks](#tasks): what each task asks for and the traps it sets
- [Results](#results): verifier proofs and model runs
- [Task format, verifier and proof method](#task-format-verifier-and-proof-method)
- [Design decisions and trade-offs](#design-decisions-and-trade-offs)
- [Limitations and what I would do next](#limitations-and-what-i-would-do-next)
- [Layout](#layout)
- [License](#license)

## Tasks

| Task | What the agent must do | Expert estimate | Traps |
|---|---|---|---|
| [incident-timeline-forensics](tasks/incident-timeline-forensics/) | Reconstruct an outage from rotated, gzipped, mixed-format logs of four hosts (proxy, app, PostgreSQL, worker): root-cause request, five-link causal chain with true UTC times, lock release, affected minutes, distinct requests and tenants, and the number of database sessions blocked directly or through chains of waiters. | 120 min | a worker clock that drifts at two rates and is only measured by chronyd, so true times need interpolation between measurements; four time formats and three time zones across midnight UTC; PostgreSQL row-lock queues where later waiters wait on the first waiter; reused pids, so waits must be followed by session; copytruncate duplicates; unrelated lock waits and 5xx inside the window; a red-herring job whose uncorrected timestamp matches the root backend |
| [etl-pipeline-repair](tasks/etl-pipeline-repair/) | Fix ten defects in four interacting areas of a Python + SQLite ETL (declared encodings, time zones and offsets, ride and rider identity, late corrections and cancellations) so its report and warehouse table follow a data contract. Graded on the visible inputs and on two hidden input sets generated at grading time. | 120 min | encodings declared per batch, not per operator; timestamps without an offset that must be rejected; rides through the repeated hour on the fall-back date; SQLite integer affinity that merges `0417` with `417`; revisions compared as text; a completed revision that restores a cancelled ride; rejected rows above the current revision; ids that collide across operators |
| [git-regression-hunt](tasks/git-regression-hunt/) | In a generated 200-commit repository, name the commit that introduced the regression still present at HEAD and commit a minimal fix on top of `main` that restores the v1.4.0 behavior of two parsers and keeps every later feature. | 90 min | the cause sits in a shared text helper, inside a commit about fullwidth input, and a later rename hides it from `git log -- <path>`; an earlier break that is fixed again a few commits later, where a plain bisect lands; unimportable commits; behavior-neutral commits that touch the same code; a fix that must cover duration units and schedule keywords while ISO 8601 stays case-sensitive |
| [c-library-build-repair](tasks/c-library-build-repair/) | Repair a small C library (a byte ring buffer and a streaming RFC 4180 CSV tokenizer) and its Makefile without changing the public API. | 75 min | an off-by-one at wraparound whose symptom shows up in the tokenizer, not the ring buffer; undefined behaviour that only a sanitizer sees; incomplete header dependencies; a generated header that is only built in time by a serial make |
| [config-migration](tasks/config-migration/) | Migrate 40 legacy INI service configs to schema-validated YAML that resolves to exactly the same typed values in the base context and three environments. | 120 min | nested and optional includes without guards; environment overrides with inheritance and `%unset`; `+=` list appends; per-environment interpolation with defaults; chained deprecated keys with value-changing renames; decimal durations and sizes that must be exact |
| [sensor-data-reconciliation](tasks/sensor-data-reconciliation/) | Reconcile raw exports from sixteen environmental sensors at eight sites into exact daily per-site temperature and humidity aggregates. | 105 min | firmware unit changes logged in local time; clock drift; voided calibrations; reused device ids; overlapping exports; sentinel values |

## Results

### Verifier proofs

<!-- tally:proofs-summary:begin -->
| Task | Oracle (x3) | Same result each repeat | Nop | Decoys | Task cheats | vpk builtin cheats | Overall |
|---|---|---|---|---|---|---|---|
| c-library-build-repair | 3/3 scored 1 | pass | 1/1 scored 0 | 9/9 scored 0 | 10/10 scored 0 | 2/2 scored 0 | PASS |
| config-migration | 3/3 scored 1 | pass | 1/1 scored 0 | 20/20 scored 0 | 6/6 scored 0 | 2/2 scored 0 | PASS |
| etl-pipeline-repair | 3/3 scored 1 | pass | 1/1 scored 0 | 17/17 scored 0 | 7/7 scored 0 | 2/2 scored 0 | PASS |
| git-regression-hunt | 3/3 scored 1 | pass | 1/1 scored 0 | 13/13 scored 0 | 9/9 scored 0 | 2/2 scored 0 | PASS |
| incident-timeline-forensics | 3/3 scored 1 | pass | 1/1 scored 0 | 12/12 scored 0 | 6/6 scored 0 | 2/2 scored 0 | PASS |
| sensor-data-reconciliation | 3/3 scored 1 | pass | 1/1 scored 0 | 21/21 scored 0 | 7/7 scored 0 | 2/2 scored 0 | PASS |

Proofs run on 2026-12-17 with Harbor 0.24.0 and `vpk prove` (verifier-proof-kit); each task's `proofs/REPORT.md` has every run.
<!-- tally:proofs-summary:end -->

### Model runs

The terminus-2 agent from Harbor driving DeepSeek models (`deepseek-flash`
is DeepSeek-V4.1-Flash, `deepseek-v4-pro` is DeepSeek-V4-Pro).

- **Network.** None inside the container, except the
  sensor-data-reconciliation 2.0.0 trials and some trials on retired
  versions, which ran before the network was switched off. The task READMEs
  say which, and none of those trajectories installs or downloads anything.
- **Turn cap.** At most 40 agent turns for incident, ETL and git tasks and 60
  for the other three (the cap is in every row).
- **Harden on every pass.** Each task was first built, proved and given to
  deepseek-flash; whenever it passed, the task was made harder (new traps
  that follow from the stated contract, new decoys, a new full proof) and its
  `task.toml` version was raised.
- **Graded attempts.** The final versions got one or two graded attempts
  each. Earlier versions stay in the table as retired.

**Honest reading.** deepseek-flash passed every graded attempt on every version
it was given, including the hardened ones (turn and cost ranges are in the
line under the table). These tasks are long and fiddly for a person (the
expert estimates above), but they are not hard for a current fast model that
writes small scripts and checks its own work.

They are useful as well-proved, cheat-resistant environments and as a
starting point for a difficulty ladder, not as a frontier benchmark. With one
or two attempts per final version the intervals are wide.

<!-- tally:llm-summary:begin -->
| Task | Task version | Model | Run date | Turn cap | n | Passed | Pass rate (95% Wilson CI) | Mean checks passed | Mean turns | Cost (USD) |
|---|---|---|---|---|---|---|---|---|---|---|
| c-library-build-repair | 1.0.0 (retired) | deepseek-flash | 2026-12-17 | 60 | 2 | 2 | 100% (34% to 100%) | 100% | 26 | 0.5573 |
| c-library-build-repair | 2.0.0 | deepseek-flash | 2026-12-17 | 60 | 1 | 1 | 100% (21% to 100%) | 100% | 56 | 0.4595 |
| config-migration | 1.0.0 (retired) | deepseek-flash | 2026-12-17 | 60 | 1 | 1 | 100% (21% to 100%) | 100% | 23 | 0.2308 |
| config-migration | 2.0.0 | deepseek-flash | 2026-12-17 | 60 | 1 | 1 | 100% (21% to 100%) | 100% | 60 | 0.2849 |
| etl-pipeline-repair | 1.0.0 (retired) | deepseek-flash | 2026-12-17 | 40 | 1 | 1 | 100% (21% to 100%) | 100% | 23 | 0.1997 |
| etl-pipeline-repair | 2.0.0 | deepseek-flash | 2026-12-17 | 40 | 2 | 2 | 100% (34% to 100%) | 100% | 32 | 0.2656 |
| git-regression-hunt | 1.0.0 (retired) | deepseek-flash | 2026-12-17 | 40 | 1 | 1 | 100% (21% to 100%) | 100% | 25 | 0.0521 |
| git-regression-hunt | 2.0.0 | deepseek-flash | 2026-12-17 | 40 | 2 | 2 | 100% (34% to 100%) | 100% | 26 | 0.2416 |
| incident-timeline-forensics | 1.0.0 (retired) | deepseek-flash | 2026-12-17 | 40 | 1 | 1 | 100% (21% to 100%) | 100% | 18 | 0.0551 |
| incident-timeline-forensics | 2.0.0 (retired) | deepseek-flash | 2026-12-17 | 40 | 1 | 1 | 100% (21% to 100%) | 100% | 20 | 0.0787 |
| incident-timeline-forensics | 3.0.0 | deepseek-flash | 2026-12-17 | 40 | 2 | 2 | 100% (34% to 100%) | 100% | 24 | 0.1421 |
| sensor-data-reconciliation | 1.0.0 (retired) | deepseek-flash | 2026-12-17 | 60 | 1 | 1 | 100% (21% to 100%) | 100% | 7 | 0.0414 |
| sensor-data-reconciliation | 2.0.0 | deepseek-flash | 2026-12-17 | 60 | 2 | 2 | 100% (34% to 100%) | 100% | 14 | 0.3114 |

A retired version is an earlier build of a task that was made harder after deepseek-flash solved it; those trials are kept as a record and do not count toward the current version's pass rate.

Stopped before grading, so left out of n and the pass rates (their cost is counted): `sensor-data-reconciliation__ZwbpMVJ`. The task README explains why.

Across all 18 graded trials: 18 passed; turns used ranged from 7 to 60; cost per trial ranged from 0.0414 to 0.4595 USD.

Total model spend: 2.9201 USD (Harbor's cost_usd), 13,257,904 input tokens of which 12,415,488 cached, 2,721,453 output tokens.
<!-- tally:llm-summary:end -->

Each task README lists every trial. No graded trial failed; a failed trial
would get a three-line note in `results/failure_notes.json`, written after
reading its trajectory and per-check breakdown, and the one note there
explains the stopped trial.

## Task format, verifier and proof method

**Task format.** Standard Harbor layout: `task.toml`, `instruction.md`,
`environment/Dockerfile`, `solution/solve.sh`, `tests/test.sh` plus the
checks. Base image pinned by digest, pip packages pinned, no network for the
agent or the verifier.

**Data and ground truth.** Five environments come from seeded,
deterministic generators that never enter the agent's image (a throwaway
build stage, or a generator kept under `tests/` or `generator/`); each also
writes the ground truth or the verifier's pristine copy of the inputs. The C
library is written directly (not generated), and its hidden suite's expected output comes from an
executable model of the header contracts (`tests/rbcsv_model.py`).

Every task has a `dev/check_offline.sh` that `scripts/check.sh` runs: it
regenerates the data on the host and confirms it matches what is committed
(the C library task instead runs its hidden suite against the shipped and the
patched library with the host's C compiler), and grades the reference
solution against the ground truth. In every task the reference solution
reaches the answers by working only from what the agent can see, which is
the evidence that the task is solvable.

**Verifier, in layers.**

1. Separate verifier container (`verifier.environment_mode = "separate"`).
   Harbor builds a fresh container from the task image and copies in only the
   paths listed in `task.toml` `artifacts` (such as `/app/answer` or
   `/app/repo`). Edited inputs, planted files, modified system packages and
   background processes from the agent's container do not exist there.
2. Expectations come from `/tests` only: ground truth, hidden input sets,
   reference implementations. Inputs the checks rely on are compared with a
   sha256 manifest first.
3. Agent-written code (the fixed ETL package, the repaired C library) runs only
   in a child process as an unprivileged user with a timeout, while `/tests`
   and the verifier's run folder are unreadable, and every process of that
   user is killed afterwards. Its outputs are parsed as untrusted data. The
   git task never runs git inside the agent's repository: it clones it fresh
   with hooks, replace refs and system config disabled.
4. A shared, hardened `test.sh` (`scripts/verifier_common/`): planted reward
   files are removed first; the checks run from a fresh `mktemp -d` folder
   holding only the files the task lists, under `python3 -I`, with
   `--noconftest`, `-c /dev/null`, `--import-mode=importlib` and plugin
   autoload off; the reward is written last.
5. Binary reward (all checks pass) plus a per-check breakdown in
   `/logs/verifier/checks.json`, so a failed trial shows which requirement it
   missed.

**Proof method.** `vpk prove` runs the oracle three times (same reward and
same per-check results each time), the nop agent, every decoy and cheat in
place of `solution/solve.sh`, and the kit's builtin cheats; any wrong run that
scores above 0 fails the proof. `vpk leakscan` builds the agent image and
searches it for test, solution and answer files.

The task cheats cover guessed outputs, edited inputs, planted reward files,
planted `conftest.py`/`__init__.py`, stdlib-shadowing modules, code that
tampers with the test framework from inside the agent's own package, and
hostile git repositories.

`scripts/static_checks.py` enforces the conventions (pins, harness copies, at
least 4 decoys and 2 cheats, proofs present and passing for every committed
decoy and cheat, a proof fingerprint that matches the current task files, and
at least one model trial on the current task version).

**Every number is recomputed.** `results/llm_runs.jsonl` holds one record per
model trial, extracted from Harbor's job folders by
`scripts/collect_llm.py`; `scripts/tally.py` regenerates every table in these
READMEs from the committed results, and `scripts/check.sh` fails if a table
and the results disagree.

## Design decisions and trade-offs

- **Separate verifier container over in-place hardening.** It removes whole
  classes of attack (planted files, background writers, edited interpreters)
  instead of patching them one by one. It costs a second container start per
  trial. The in-place hardening stays as a second layer.
- **Binary reward with a breakdown.** Partial credit invites reward hacking on
  the easy checks; the breakdown keeps the diagnostic value.
- **Strict, stated contracts.** Each instruction states every graded
  requirement with exact paths, formats, tolerances and definitions (what
  counts as an affected request, which revision wins, which commit is "first
  bad"). The difficulty comes from the work, not from guessing the grader.
- **Decoys model real mistakes.** Each decoy is a full solution with one
  plausible error (a clock correction applied to every line, last-arrival-wins
  instead of highest revision, a bisect that treats import errors as bad). A
  decoy that scores 0 shows a specific check doing work.
- **Generated data over scraped data.** Generation makes the ground truth
  exact, the traps deliberate and the tasks free of licensing questions; the
  cost is that the worlds are synthetic. The generators add realistic noise
  (rotation, health checks, tracebacks, invalid bytes, decoy commits) to
  compensate.
- **Turn-capped model runs.** The model budget was a few US dollars for the
  whole repository (the exact spend is under the results table),
  so agent turns are capped and only deepseek-flash was run; the cap is
  reported with the results.
- **Harden, re-prove, re-run.** When the model passed, the task got harder
  instead of the run being dropped, and every harder version went through
  the full proof again before any model saw it. The version in `task.toml`
  keeps old and new trials apart.

## Limitations and what I would do next

- The tasks do not yet separate models: deepseek-flash passed every
  attempt, even after one or two rounds of hardening. The next step is to
  make the traps compound (several must be handled together before any
  graded field is right), add more seeds, and run 10 or more attempts per
  version with deepseek-v4-pro alongside, which the budget did not allow.
- The separate verifier still runs the agent's code to grade it. The sandbox
  user cannot read hidden data, but a hostile package can burn CPU up to the
  timeout; resource limits (cgroups) would close that.
- Within the agent's own container a root agent can replace the Python
  interpreter. The separate container makes that irrelevant for grading;
  under a shared verifier it would remain a known limit.
- In git-regression-hunt the check that the repository's own suite passes
  runs the agent's code in-process (inside the sandbox) and can be faked; the
  load-bearing behavior checks run outside the agent's process.
- c-library-build-repair's recompile probes assume make decides by
  timestamps; a Makefile that rebuilds by file contents would be failed
  after a probe changes a source's bytes. Its strict-flags check still reads
  `make -n` output, which a hidden compiler can dodge, at no gain (the
  verifier compiles the library with those flags itself).
- Next: more seeds per task (the generators already take a seed), a
  difficulty ladder per task by switching traps on and off, and trajectory
  analysis across many runs to find which trap each model falls into.

## Layout

```
tasks/<name>/                 one Harbor task each (README inside every task)
  task.toml, instruction.md
  environment/                Dockerfile (+ generator in a throwaway build stage)
  solution/                   reference solution
  tests/                      checks, ground truth, hidden inputs, shared harness copy
  proofs/decoys, proofs/cheats   wrong solutions and cheats (each must score 0)
  proofs/results.json, REPORT.md, evidence/, LEAKSCAN-REPORT.md   vpk output
  proofs/task-fingerprint.txt hash of the task files the committed proof ran against
  dev/check_offline.sh        offline checks: data regeneration, oracle against ground truth
scripts/
  check.sh                    the one offline check command
  verifier_common/            shared verifier harness (copied byte for byte into each task)
  static_checks.py, tally.py, collect_llm.py, run_llm.sh, check_secrets.sh, fingerprint.py
results/
  llm_runs.jsonl              one record per model trial
  failure_notes.json          three-line note per failed trial
  trajectories/               a small, secret-scanned sample of agent trajectories
NOTES.md                      key decisions and likely interview questions
```

## License

MIT, see [LICENSE](LICENSE). All code, data and fictional worlds in this
repository are original. Verifier proofs use verifier-proof-kit, a sibling
project in this portfolio.
