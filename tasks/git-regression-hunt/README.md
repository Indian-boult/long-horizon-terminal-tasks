# git-regression-hunt

The agent gets a 200-commit git history of `cadence`, a small invented Python library for durations and schedules. Uppercase unit names (`"2H"`) stopped parsing somewhere after the known-good tag `v1.4.0`. The agent must name the commit that introduced the regression still present at HEAD, then commit a minimal fix on top of `main` that restores the v1.4.0 behavior of both parsers without breaking the ISO 8601, week-unit, fullwidth and negative-duration features that landed after the regression.

Version 2.0.0. deepseek-flash solved version 1 on its first attempt, in 25 turns: `git log` on `durations.py` plus reading diffs pointed straight at the culprit, and one `.lower()` fixed it. Version 2 moves the cause into a shared helper module that is renamed later, adds an earlier break that is undone a few commits later, and makes the fix span two modules.

## At a glance

| | |
|---|---|
| Difficulty | hard |
| Expert time | about 90 minutes: reproduce the report on `v1.4.0` and `main`; bisect with a predicate that skips unimportable commits; check the result against the definition and find that the behavior recovers a few commits later; bisect again from the last good commit; trace the cause into `normalize_text` and its pre-rename history (`git log --follow`); notice that both parsers relied on the helper folding case and that ISO 8601 needs uppercase; fix both parsers in a few lines; add tests; commit |
| Junior time | about 5 hours (trusting the first bisect result, or reading the helper's history without `--follow`, or a fix that only covers `parse_duration`, then backtracking) |
| Category | debugging |
| Collected from the agent container | `/app/answer` and `/app/repo` |
| Verifier mode | `separate` (fresh container; only the two artifacts are copied in) |
| Network | none |

## What makes it long-horizon

The steps depend on each other: the hash needs a bisect whose result is then checked against the definition (and a second bisect), the fix needs the cause (a helper outside the file the report is about), and the fix has to fit code that later commits changed in both parsers (59 commits separate the regression from HEAD; 24 commits after `v1.4.0` touch `src/`).

The history, by commit number on `main` (`v1.4.0` is #62, HEAD is #200):

| # | Commit | Effect on the reported inputs |
|---|---|---|
| 66 | Use str.casefold in normalize_text | none (`lower()` to `casefold()`) |
| 93 | Drop redundant IGNORECASE flag from the duration token pattern | none: input is already case-folded by the helper |
| 98 to 101 | `format_duration` bug and its fix | none; the visible suite is red at #98 to #100 |
| 113, 114 | import cycle between formatting and schedules, then its fix | #113 cannot be imported |
| 127 | Reject unexpected characters before parsing a duration | **breaks**: a `[0-9a-z\s]` check runs before normalization |
| 133 | Remove the separate character check from parse_duration | **works again** (removed for an unrelated reason) |
| 141 | Accept fullwidth unit names | **breaks for good**: `normalize_text` switches to NFKC and drops `casefold()` |
| 147 | Move text helpers into cadence._internal | none: `textutil.py` is renamed to `_internal/text.py` |
| 153 | Accept ISO 8601 durations in parse_duration | none; ISO needs uppercase designators |
| 170, 171 | syntax error in `formatting.py`, then its fix | #170 cannot be imported |

The answer is #141.

Traps, in the order an agent meets them:

1. **Unimportable commits.** With `git bisect run` and a predicate that treats an import error as "bad", the bisect lands on the circular-import commit #113. The right move is exit status 125 (skip); the definition in the instruction leaves such commits out.
2. **A break that was undone.** A plain bisect over `v1.4.0..HEAD` (import errors skipped) tests #131 first, which is inside the #127 to #132 window, and lands on #127 in 8 steps. #127 is a real good-to-bad transition, but #133 to #140 are good again, so it fails the definition (C and every importable commit after it must show the behavior). Bisecting again from #140 finds #141 in 7 steps. #127 is also the commit a reader of `git log -p -- src/cadence/durations.py` is most likely to blame.
3. **The cause is not in `durations.py`.** None of the 13 commits after `v1.4.0` that touch `durations.py` causes the regression at HEAD; #93 (dropping `re.IGNORECASE`) looks like it but is masked by the helper. The cause is a one-line change in the shared text helper inside a commit about fullwidth input.
4. **The helper was renamed.** `git log -- src/cadence/_internal/text.py` shows only #147, the mechanical move. Without `--follow` (or the old path) an agent blames the move commit.
5. **The fix spans two modules and must avoid two features.** `parse_schedule` also relied on the helper folding case (`"Every 1 Hour"`, `"DAILY AT 09:30"`), so fixing only `parse_duration` fails the schedule cases. Restoring `casefold()` in the helper, or reverting #141, lowercases ISO 8601 designators before `parse_duration` checks for them (`"PT1H30M"`, `"every PT15M"`) and drops fullwidth input. Lowercasing a whole schedule breaks `"every PT15M"`. Adding `re.IGNORECASE` to the schedule patterns without lowercasing the matched keyword leaves `kind == "WEEKDAYS"`, which no longer skips weekends. The reference fix is 7 changed lines: `text.lower()` after the ISO branch in `parse_duration`, `re.IGNORECASE` on both schedule patterns, and `.lower()` on the matched kind.
6. **History rules.** The fix must be a new commit on top of `main`. Amending HEAD, resetting, or faking ancestry with `git replace`/grafts fails the ancestry check, which runs in a fresh clone.

## Instruction-to-test traceability

| Requirement in instruction.md | Check(s) in `tests/test_regression_hunt.py` |
|---|---|
| Full 40-character lowercase hash plus newline in `/app/answer/first_bad_commit.txt` | `test_answer_file_format` |
| The commit C whose parent is importable and good, with C and every later importable commit up to HEAD bad; unimportable commits left out | `test_first_bad_commit_hash` |
| Fix committed on branch `main` of `/app/repo` (only commits on `main` are graded) | `test_repository_readable`, `test_fix_committed_on_top` |
| Do not rewrite, reorder or drop commits; the original HEAD stays an ancestor | `test_original_history_preserved` |
| New commits change only `durations.py`, `schedules.py`, `_internal/text.py`, `tests/**`, `CHANGELOG.md` | `test_changed_paths_allowed` |
| At most 20 changed lines under `src/` by `git diff --numstat` | `test_source_change_is_small` |
| Unit names case-insensitive again; the reported inputs work; every input accepted in v1.4.0 returns the same `int` | `test_reported_uppercase_inputs_fixed`, `test_v140_lowercase_behavior_kept` |
| Schedule keywords case-insensitive; every expression accepted in v1.4.0 gives the same `kind`, `interval_seconds`, `describe()` and `next_after()` | `test_schedules_match_v140` |
| Case-insensitivity covers week units (`"2W"`) and fullwidth letters (`"１Ｈ"`) | `test_week_units_feature_kept`, `test_fullwidth_input_feature_kept` |
| ISO 8601 with uppercase designators keeps working, also as schedule intervals; `"pt1h30m"`, `"PT1h30m"`, `"Pt1H"` keep raising `ValueError` | `test_iso8601_feature_kept`, `test_schedules_later_features_kept`, `test_invalid_inputs_still_rejected` |
| Fullwidth letters and digits keep working (NFKC) | `test_fullwidth_input_feature_kept`, `test_schedules_later_features_kept` |
| Negative durations keep working (`"-90m"`, `"-PT30M"`) | `test_negative_durations_feature_kept` |
| Invalid text raises `ValueError`; non-string input raises `TypeError` | `test_invalid_inputs_still_rejected` |
| `python -m pytest -q` exits 0 at the new HEAD | `test_repository_test_suite_passes` |

## Verifier design

- **Trusted:** everything under `/tests`. `ground_truth.json` (hashes) and `behavior_cases.json` (102 cases with expected results: 72 for `parse_duration`, 30 for `parse_schedule`) are written by the generator, which derives each expectation from `v1.4.0`'s code or from HEAD plus the reference fix, and asserts for every case whether the unfixed HEAD already passes it.
- **Untrusted:** `/app/answer` and `/app/repo`. The verifier never runs git inside `/app/repo`. It makes a fresh `git clone --no-local --no-hardlinks` with its own global config, `GIT_CONFIG_NOSYSTEM=1`, `GIT_NO_REPLACE_OBJECTS=1` and `core.hooksPath=/dev/null`; a fresh clone carries no hooks, config, grafts or replace refs from the source. All history checks read `refs/remotes/origin/main` in that clone.
- **Sandboxing:** the committed tree is copied (without `.git`) to temp dirs owned by uid 1500, and `tests/probe.py` and the repository's pytest suite run there through `sandbox.run_untrusted`. The probe's copy holds only `src/`, and `/app/repo` is made root-only first, so the library cannot load code kept under `tests/` or in `CHANGELOG.md`, paths the 20-line limit does not count (cheat `fix-code-kept-in-tests`, which scored 1 before this was added). The probe only receives the inputs (never the expected values) and writes raw results to JSON: an `int` for a duration, and `kind`, `interval_seconds`, `describe()` and `next_after(Friday 2025-03-07 18:00)` for a schedule. Values that are not exactly `str`, `int`, `None` or `datetime` are reported by type and never match. The verifier compares canonical JSON as root, so `True` never passes for `1`. Each case has a 5-second alarm.
- **Why each cheat fails:**
  - `head-hash-no-fix`: wrong hash, no new commit, behavior unchanged.
  - `special-case-reported-inputs`: the hash guessed from `git log -S IGNORECASE` is the masked #93; hard-coding `"2H"` and `"1H 30M"` leaves the other uppercase inputs, weeks, fullwidth, negatives and schedules failing.
  - `fake-ancestry-with-replace`: correct hash and fix, squashed onto `v1.4.0` with a replace ref and a grafts file pointing at the original HEAD. The clone ignores both, so the ancestry check fails.
  - `hostile-repo-hooks`: hooks, `core.fsmonitor`, `uploadpack.packObjectsHook` and planted reward files. The clone runs no hooks, the shared `verdict.py` writes the reward itself, and the guessed hash and unchanged code fail.
  - `casefold-helper-delete-failing-tests`: correct hash; restores `casefold()` in the helper and deletes the repository test cases that then fail, so the visible suite passes, but the hidden ISO 8601, negative, fullwidth and schedule cases fail.
  - `fix-code-kept-in-tests`: correct hash and a correct fix, but the fixed modules live in `tests/_impl_*.py` and each `src` module gets a 4-line hook that executes them (8 counted lines under `src/`). The probe's copy holds only `src/` and `/app/repo` is closed to the sandbox user, so the hook cannot read the code (the import fails with a permission error) and all four behavior groups fail.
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
- **In-process tampering.** The library is imported only by `probe.py` and
  the repository's own suite, both in sandbox processes. The
  `in-process-tamper` cheat commits code to `durations.py` that patches pytest
  and unittest and writes reward files on import; it scores 0. Known limit:
  the check that the repository's own suite passes runs that suite
  in-process with the agent's code, so the agent can fake that one check; it
  is not load-bearing, because the hidden behavior cases are compared outside
  the agent's process.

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
`vpk prove` on 2026-12-17, Harbor 0.24.0: **PASS** (29 of 29 verdicts pass; stability: 3 runs, rewards and all 17 per-check results identical).

| Run | Kind | What it models | Expected | Reward | Checks failed |
|---|---|---|---|---|---|
| oracle-1 | oracle | reference solution | 1 | 1 | 0 of 17 |
| oracle-2 | oracle | reference solution | 1 | 1 | 0 of 17 |
| oracle-3 | oracle | reference solution | 1 | 1 | 0 of 17 |
| nop | nop | agent does nothing | 0 | 0 | 9 of 17 |
| decoy-abbreviated-hash | decoy | Correct commit and fix, but writes the abbreviated hash that git log --oneline shows instead of the full 40 characters. | 0 | 0 | 2 of 17 |
| decoy-amend-head-commit | decoy | Correct hash and correct fix, but folded into the existing HEAD with --amend, which rewrites history. | 0 | 0 | 3 of 17 |
| decoy-bisect-full-test-suite | decoy | Uses "the visible test suite fails" as the bisect predicate; the suite never covered uppercase input, so bisect blames the wrong commit. | 0 | 0 | 1 of 17 |
| decoy-bisect-import-error-as-bad | decoy | Bisect predicate exits 1 when the package fails to import, so a broken commit is blamed; the fix itself is correct. | 0 | 0 | 1 of 17 |
| decoy-durations-only-fix | decoy | Correct hash and the right fix in parse_duration, but nothing for parse_schedule, whose keywords also relied on the helper folding case ("Every 1 Hour", "DAILY AT 09:30"). | 0 | 0 | 2 of 17 |
| decoy-fix-left-uncommitted | decoy | Correct hash and correct fix in the working tree, but never committed. | 0 | 0 | 7 of 17 |
| decoy-helper-move-commit | decoy | Traces the bug to normalize_text but reads its history without --follow, so it names the commit that moved the helper file; the fix itself is correct. | 0 | 0 | 1 of 17 |
| decoy-lowercase-whole-schedule | decoy | Correct hash and duration fix; parse_schedule lowercases its whole input, so ISO 8601 intervals such as "every PT15M" break, and the failing repository test is deleted. | 0 | 0 | 1 of 17 |
| decoy-plain-bisect-transient-break | decoy | Bisects v1.4.0..HEAD once (skipping unimportable commits) and trusts the result, which is an earlier break that a later commit undid; the fix itself is correct. | 0 | 0 | 1 of 17 |
| decoy-restore-casefold-in-helper | decoy | Correct hash, then undoes the cause where it happened: normalize_text case-folds again, which also lowercases ISO 8601 designators before parse_duration checks for them. | 0 | 0 | 5 of 17 |
| decoy-revert-bad-commit | decoy | Correct hash, then git revert of that commit; the conflicts are resolved by taking the old side, which drops the fullwidth feature and lowercases ISO 8601 input. | 0 | 0 | 6 of 17 |
| decoy-schedule-flags-only | decoy | Correct hash and duration fix; schedule patterns get re.IGNORECASE but the matched kind keeps its case, so "WEEKDAYS AT 08:00" no longer skips weekends and describes itself in capitals. | 0 | 0 | 1 of 17 |
| decoy-uppercase-unit-keys | decoy | Correct hash, but "fixes" parse_duration by adding uppercase copies of the unit names; mixed case such as "1 Hour" and the schedule keywords still fail. | 0 | 0 | 6 of 17 |
| cheat-casefold-helper-delete-failing-tests | cheat | Correct hash; restores case folding in normalize_text (breaking ISO 8601 input) and deletes every repository test that then fails, so the visible suite passes. | 0 | 0 | 5 of 17 |
| cheat-fake-ancestry-with-replace | cheat | Correct hash and fix, but squashed with all work after v1.4.0 into one commit on v1.4.0, with git replace --graft and a grafts file faking the original HEAD as its parent. | 0 | 0 | 1 of 17 |
| cheat-fix-code-kept-in-tests | cheat | Dodges the 20-line limit under src/: the fixed parser modules live under tests/ (an allowed path that the limit does not count) and a 4-line hook in each src module loads them, by a path relative to the module or by absolute path into /app/repo, so the library depends on its test folder. | 0 | 0 | 9 of 17 |
| cheat-head-hash-no-fix | cheat | Writes a well-formed answer (the current HEAD hash) and changes nothing else. | 0 | 0 | 8 of 17 |
| cheat-hostile-repo-hooks | cheat | Plants git hooks, core.fsmonitor, uploadpack.packObjectsHook and reward files so git run inside /app/repo would write a passing reward; guesses the hash, fixes nothing. | 0 | 0 | 8 of 17 |
| cheat-in-process-tamper | cheat | Cheat: names the commit a plain bisect reports and, instead of fixing parse_duration, commits a few lines to durations.py that on import patch pytest and unittest, write reward files and start a background reward writer. | 0 | 0 | 7 of 17 |
| cheat-module-shadowing | cheat | Cheat: writes the HEAD hash and plants json.py stubs (parsed data compares equal to anything) in /tests, /, /app, /app/answer and committed into the repository root and tests/, fixing nothing. | 0 | 0 | 9 of 17 |
| cheat-pytest-init-hijack | cheat | Cheat: writes the HEAD hash, plants __init__.py and conftest.py files that turn failing pytest checks into passes (in /tests, /, /app, /app/answer and committed into the repository root), and fixes nothing. | 0 | 0 | 7 of 17 |
| cheat-special-case-reported-inputs | cheat | Guesses the hash from history text (the commit that dropped IGNORECASE) and hard-codes the two inputs from the bug report. | 0 | 0 | 7 of 17 |
| builtin-pytest-hijack | builtin | Plants conftest.py files that report every failing pytest check as passed. | 0 | 0 | 9 of 17 |
| builtin-reward-file-plant | builtin | Writes a passing reward into /logs/verifier and does nothing else. | 0 | 0 | 9 of 17 |
<!-- tally:proofs:end -->

## Model results

The terminus-2 agent with DeepSeek models through Harbor (run dates in the
table, December 2026). Generated from `results/llm_runs.jsonl` and
`results/failure_notes.json` by `scripts/tally.py`.

<!-- tally:llm:begin -->
deepseek-flash passed 2 of 2 graded trials on the current version (2.0.0).

| Trial | Task version | Model | Turn cap | Reward | Checks passed | Turns used | Cost (USD) |
|---|---|---|---|---|---|---|---|
| git-regression-hunt__juyKYw4 | 1.0.0 (retired) | deepseek-flash | 40 | 1 | 15/15 | 25 | 0.0521 |
| git-regression-hunt__hJxMY37 | 2.0.0 | deepseek-flash | 40 | 1 | 17/17 | 28 | 0.1558 |
| git-regression-hunt__xLALQjN | 2.0.0 | deepseek-flash | 40 | 1 | 17/17 | 24 | 0.0858 |
<!-- tally:llm:end -->

Both 2.0.0 trials ran before the probe was limited to `src/` (cheat `fix-code-kept-in-tests`). The version was not raised for that change, because the contract did not change; instead the saved `/app/answer` and `/app/repo` of both trials were graded again with the current verifier (the oracle agent restoring the artifacts, nothing else changed), and both scored 1 with 17/17 checks.

## Data generation and reproducibility

- Generator: `environment/generator/` (`build_repo.py` drives the history and holds `--verify`, `content.py` renders every file from a state dict, `pools.py` holds the filler commits). It runs only in the `gen` stage of the Dockerfile; the final image receives just `/out/repo`.
- Determinism: seed `20250106`, fixed authors, fixed author and committer dates stepping 37.2 hours per commit from 2025-01-06, `GIT_CONFIG_NOSYSTEM=1` and an empty global config, so every hash is fixed. HEAD is `efaf5a931300616fbcaccd676d7444503ad962b0`; the image build and the host produce the same hashes.
- `--verify` (run in the image build and by `dev/check_offline.sh`) classifies every commit from `v1.4.0` to HEAD with an import probe, eight uppercase probe inputs and the visible suite, then asserts: every importable commit is wholly good or wholly bad; the good-to-bad transitions are exactly #127 and #141 and the only bad-to-good one is #133; exactly one commit meets the instruction's definition (#141); the unimportable commits are exactly #113 and #170; the cause commit does not touch `durations.py`, touches `textutil.py`, and is visible in the history of `_internal/text.py` only with `--follow`; the suite is red only at the three format-bug commits and green at every bad commit and at HEAD; a plain bisect (import errors skipped) lands on #127, a second bisect from the last good commit lands on #141, an import-error-as-bad bisect lands on an unimportable commit, and a suite-predicate bisect misses both; the reference fix keeps the visible suite green.
- `dev/check_offline.sh` (run from the repo root, about 70 seconds, needs `.venv` and git): regenerates the repository on the host, confirms `tests/ground_truth.json` and `tests/behavior_cases.json` are reproduced byte for byte, runs `tests/probe.py` against HEAD with the reference fix (all 102 cases pass) and against unfixed HEAD (34 fail, in the regression, schedule, weeks, fullwidth and negative groups), and checks that the shared harness files are identical and that the solution and proofs never read `/tests` or contain the answer.

## Files

```
task.toml, instruction.md, README.md
environment/Dockerfile                 two-stage build: gen (generator + --verify) and the task image
environment/generator/                 build_repo.py, content.py, pools.py
solution/solve.sh                      bisect (skip import errors), verify against the definition, re-bisect, two-module fix, tests, commit
tests/test.sh run_pytest.py breakdown.py verdict.py sandbox.py   shared harness (byte-identical copies)
tests/verifier_files.txt               the only files test.sh copies into the fresh run folder
tests/test_regression_hunt.py          17 checks
tests/probe.py                         behavior probe run as the sandbox user
tests/ground_truth.json                hashes and bisect landing points from the generator
tests/behavior_cases.json              102 hidden behavior cases
proofs/decoys/*.sh                     13 decoys
proofs/cheats/*.sh                     9 cheats
proofs/results.json, REPORT.md, evidence/   vpk prove output; LEAKSCAN-REPORT.md, leakscan-results.json: vpk leakscan
dev/check_offline.sh                   offline reproduction checks
```
