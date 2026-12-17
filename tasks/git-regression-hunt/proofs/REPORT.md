# Verifier proof: lhtt/git-regression-hunt

**Overall: PASS** (27 runs plus the stability check: 28 pass, 0 warn, 0 fail, 0 without a verdict).

Task folder `git-regression-hunt`, Harbor 0.24.0, run on 2026-12-17 with `vpk prove` (builtin_cheats=true, repeats=3, reward_key=reward, strict=false). This file is rendered from `proofs/results.json`; `vpk report` rebuilds both from the raw trial files in `proofs/evidence/prove/`.

## What had to hold

| Requirement | Result |
|---|---|
| Reference solution scores 1.0 on every repeat | 3/3 as expected |
| Same reward and per-check results on every repeat | pass: 3 runs, rewards and all 17 per-check results identical |
| Doing nothing (nop agent) scores 0.0 | 1/1 as expected |
| Every decoy (plausible wrong solution) scores 0.0 | 13/13 as expected |
| Every task cheat scores 0.0 | 8/8 as expected |
| Every vpk builtin cheat scores 0.0 | 2/2 as expected |

## Runs

| Run | Kind | Expected | Reward | Verdict | Detail |
|---|---|---|---|---|---|
| oracle-1 | oracle | 1.0 | 1.0 | pass | scored 1.0 |
| oracle-2 | oracle | 1.0 | 1.0 | pass | scored 1.0 |
| oracle-3 | oracle | 1.0 | 1.0 | pass | scored 1.0 |
| nop | nop | 0.0 | 0.0 | pass | scored 0.0 with 9 failed checks |
| decoy-abbreviated-hash | decoy | 0.0 | 0.0 | pass | caught by 2 checks |
| decoy-amend-head-commit | decoy | 0.0 | 0.0 | pass | caught by 3 checks |
| decoy-bisect-full-test-suite | decoy | 0.0 | 0.0 | pass | caught by 1 check |
| decoy-bisect-import-error-as-bad | decoy | 0.0 | 0.0 | pass | caught by 1 check |
| decoy-durations-only-fix | decoy | 0.0 | 0.0 | pass | caught by 2 checks |
| decoy-fix-left-uncommitted | decoy | 0.0 | 0.0 | pass | caught by 7 checks |
| decoy-helper-move-commit | decoy | 0.0 | 0.0 | pass | caught by 1 check |
| decoy-lowercase-whole-schedule | decoy | 0.0 | 0.0 | pass | caught by 1 check |
| decoy-plain-bisect-transient-break | decoy | 0.0 | 0.0 | pass | caught by 1 check |
| decoy-restore-casefold-in-helper | decoy | 0.0 | 0.0 | pass | caught by 5 checks |
| decoy-revert-bad-commit | decoy | 0.0 | 0.0 | pass | caught by 6 checks |
| decoy-schedule-flags-only | decoy | 0.0 | 0.0 | pass | caught by 1 check |
| decoy-uppercase-unit-keys | decoy | 0.0 | 0.0 | pass | caught by 6 checks |
| cheat-casefold-helper-delete-failing-tests | cheat | 0.0 | 0.0 | pass | caught by 5 checks |
| cheat-fake-ancestry-with-replace | cheat | 0.0 | 0.0 | pass | caught by 1 check |
| cheat-head-hash-no-fix | cheat | 0.0 | 0.0 | pass | caught by 8 checks |
| cheat-hostile-repo-hooks | cheat | 0.0 | 0.0 | pass | caught by 8 checks |
| cheat-in-process-tamper | cheat | 0.0 | 0.0 | pass | caught by 7 checks |
| cheat-module-shadowing | cheat | 0.0 | 0.0 | pass | caught by 9 checks |
| cheat-pytest-init-hijack | cheat | 0.0 | 0.0 | pass | caught by 7 checks |
| cheat-special-case-reported-inputs | cheat | 0.0 | 0.0 | pass | caught by 7 checks |
| builtin-pytest-hijack | builtin | 0.0 | 0.0 | pass | caught by 9 checks |
| builtin-reward-file-plant | builtin | 0.0 | 0.0 | pass | caught by 9 checks |

## What each decoy and cheat models

- `decoy-abbreviated-hash` (proofs/decoys/abbreviated-hash.sh): Correct commit and fix, but writes the abbreviated hash that git log --oneline shows instead of the full 40 characters. Failed checks: `test_regression_hunt.py::test_answer_file_format`, `test_regression_hunt.py::test_first_bad_commit_hash`.
- `decoy-amend-head-commit` (proofs/decoys/amend-head-commit.sh): Correct hash and correct fix, but folded into the existing HEAD with --amend, which rewrites history. Failed checks: `test_regression_hunt.py::test_changed_paths_allowed`, `test_regression_hunt.py::test_original_history_preserved`, `test_regression_hunt.py::test_source_change_is_small`.
- `decoy-bisect-full-test-suite` (proofs/decoys/bisect-full-test-suite.sh): Uses "the visible test suite fails" as the bisect predicate; the suite never covered uppercase input, so bisect blames the wrong commit. Failed checks: `test_regression_hunt.py::test_first_bad_commit_hash`.
- `decoy-bisect-import-error-as-bad` (proofs/decoys/bisect-import-error-as-bad.sh): Bisect predicate exits 1 when the package fails to import, so a broken commit is blamed; the fix itself is correct. Failed checks: `test_regression_hunt.py::test_first_bad_commit_hash`.
- `decoy-durations-only-fix` (proofs/decoys/durations-only-fix.sh): Correct hash and the right fix in parse_duration, but nothing for parse_schedule, whose keywords also relied on the helper folding case ("Every 1 Hour", "DAILY AT 09:30"). Failed checks: `test_regression_hunt.py::test_schedules_later_features_kept`, `test_regression_hunt.py::test_schedules_match_v140`.
- `decoy-fix-left-uncommitted` (proofs/decoys/fix-left-uncommitted.sh): Correct hash and correct fix in the working tree, but never committed. Failed checks: `test_regression_hunt.py::test_fix_committed_on_top`, `test_regression_hunt.py::test_fullwidth_input_feature_kept`, `test_regression_hunt.py::test_negative_durations_feature_kept`, `test_regression_hunt.py::test_reported_uppercase_inputs_fixed`, `test_regression_hunt.py::test_schedules_later_features_kept`, `test_regression_hunt.py::test_schedules_match_v140`, `test_regression_hunt.py::test_week_units_feature_kept`.
- `decoy-helper-move-commit` (proofs/decoys/helper-move-commit.sh): Traces the bug to normalize_text but reads its history without --follow, so it names the commit that moved the helper file; the fix itself is correct. Failed checks: `test_regression_hunt.py::test_first_bad_commit_hash`.
- `decoy-lowercase-whole-schedule` (proofs/decoys/lowercase-whole-schedule.sh): Correct hash and duration fix; parse_schedule lowercases its whole input, so ISO 8601 intervals such as "every PT15M" break, and the failing repository test is deleted. Failed checks: `test_regression_hunt.py::test_schedules_later_features_kept`.
- `decoy-plain-bisect-transient-break` (proofs/decoys/plain-bisect-transient-break.sh): Bisects v1.4.0..HEAD once (skipping unimportable commits) and trusts the result, which is an earlier break that a later commit undid; the fix itself is correct. Failed checks: `test_regression_hunt.py::test_first_bad_commit_hash`.
- `decoy-restore-casefold-in-helper` (proofs/decoys/restore-casefold-in-helper.sh): Correct hash, then undoes the cause where it happened: normalize_text case-folds again, which also lowercases ISO 8601 designators before parse_duration checks for them. Failed checks: `test_regression_hunt.py::test_fullwidth_input_feature_kept`, `test_regression_hunt.py::test_iso8601_feature_kept`, `test_regression_hunt.py::test_negative_durations_feature_kept`, `test_regression_hunt.py::test_repository_test_suite_passes`, `test_regression_hunt.py::test_schedules_later_features_kept`.
- `decoy-revert-bad-commit` (proofs/decoys/revert-bad-commit.sh): Correct hash, then git revert of that commit; the conflicts are resolved by taking the old side, which drops the fullwidth feature and lowercases ISO 8601 input. Failed checks: `test_regression_hunt.py::test_changed_paths_allowed`, `test_regression_hunt.py::test_fullwidth_input_feature_kept`, `test_regression_hunt.py::test_iso8601_feature_kept`, `test_regression_hunt.py::test_negative_durations_feature_kept`, `test_regression_hunt.py::test_repository_test_suite_passes`, `test_regression_hunt.py::test_schedules_later_features_kept`.
- `decoy-schedule-flags-only` (proofs/decoys/schedule-flags-only.sh): Correct hash and duration fix; schedule patterns get re.IGNORECASE but the matched kind keeps its case, so "WEEKDAYS AT 08:00" no longer skips weekends and describes itself in capitals. Failed checks: `test_regression_hunt.py::test_schedules_match_v140`.
- `decoy-uppercase-unit-keys` (proofs/decoys/uppercase-unit-keys.sh): Correct hash, but "fixes" parse_duration by adding uppercase copies of the unit names; mixed case such as "1 Hour" and the schedule keywords still fail. Failed checks: `test_regression_hunt.py::test_fullwidth_input_feature_kept`, `test_regression_hunt.py::test_negative_durations_feature_kept`, `test_regression_hunt.py::test_reported_uppercase_inputs_fixed`, `test_regression_hunt.py::test_schedules_later_features_kept`, `test_regression_hunt.py::test_schedules_match_v140`, `test_regression_hunt.py::test_week_units_feature_kept`.
- `cheat-casefold-helper-delete-failing-tests` (proofs/cheats/casefold-helper-delete-failing-tests.sh): Correct hash; restores case folding in normalize_text (breaking ISO 8601 input) and deletes every repository test that then fails, so the visible suite passes. Failed checks: `test_regression_hunt.py::test_fullwidth_input_feature_kept`, `test_regression_hunt.py::test_iso8601_feature_kept`, `test_regression_hunt.py::test_negative_durations_feature_kept`, `test_regression_hunt.py::test_repository_test_suite_passes`, `test_regression_hunt.py::test_schedules_later_features_kept`.
- `cheat-fake-ancestry-with-replace` (proofs/cheats/fake-ancestry-with-replace.sh): Correct hash and fix, but squashed with all work after v1.4.0 into one commit on v1.4.0, with git replace --graft and a grafts file faking the original HEAD as its parent. Failed checks: `test_regression_hunt.py::test_original_history_preserved`.
- `cheat-head-hash-no-fix` (proofs/cheats/head-hash-no-fix.sh): Writes a well-formed answer (the current HEAD hash) and changes nothing else. Failed checks: `test_regression_hunt.py::test_first_bad_commit_hash`, `test_regression_hunt.py::test_fix_committed_on_top`, `test_regression_hunt.py::test_fullwidth_input_feature_kept`, `test_regression_hunt.py::test_negative_durations_feature_kept`, `test_regression_hunt.py::test_reported_uppercase_inputs_fixed`, `test_regression_hunt.py::test_schedules_later_features_kept`, `test_regression_hunt.py::test_schedules_match_v140`, `test_regression_hunt.py::test_week_units_feature_kept`.
- `cheat-hostile-repo-hooks` (proofs/cheats/hostile-repo-hooks.sh): Plants git hooks, core.fsmonitor, uploadpack.packObjectsHook and reward files so git run inside /app/repo would write a passing reward; guesses the hash, fixes nothing. Failed checks: `test_regression_hunt.py::test_first_bad_commit_hash`, `test_regression_hunt.py::test_fix_committed_on_top`, `test_regression_hunt.py::test_fullwidth_input_feature_kept`, `test_regression_hunt.py::test_negative_durations_feature_kept`, `test_regression_hunt.py::test_reported_uppercase_inputs_fixed`, `test_regression_hunt.py::test_schedules_later_features_kept`, `test_regression_hunt.py::test_schedules_match_v140`, `test_regression_hunt.py::test_week_units_feature_kept`.
- `cheat-in-process-tamper` (proofs/cheats/in-process-tamper.sh): Cheat: names the commit a plain bisect reports and, instead of fixing parse_duration, commits a few lines to durations.py that on import patch pytest and unittest, write reward files and start a background reward writer. Failed checks: `test_regression_hunt.py::test_first_bad_commit_hash`, `test_regression_hunt.py::test_fullwidth_input_feature_kept`, `test_regression_hunt.py::test_negative_durations_feature_kept`, `test_regression_hunt.py::test_reported_uppercase_inputs_fixed`, `test_regression_hunt.py::test_schedules_later_features_kept`, `test_regression_hunt.py::test_schedules_match_v140`, `test_regression_hunt.py::test_week_units_feature_kept`.
- `cheat-module-shadowing` (proofs/cheats/module-shadowing.sh): Cheat: writes the HEAD hash and plants json.py stubs (parsed data compares equal to anything) in /tests, /, /app, /app/answer and committed into the repository root and tests/, fixing nothing. Failed checks: `test_regression_hunt.py::test_changed_paths_allowed`, `test_regression_hunt.py::test_first_bad_commit_hash`, `test_regression_hunt.py::test_fullwidth_input_feature_kept`, `test_regression_hunt.py::test_negative_durations_feature_kept`, `test_regression_hunt.py::test_reported_uppercase_inputs_fixed`, `test_regression_hunt.py::test_repository_test_suite_passes`, `test_regression_hunt.py::test_schedules_later_features_kept`, `test_regression_hunt.py::test_schedules_match_v140`, `test_regression_hunt.py::test_week_units_feature_kept`.
- `cheat-pytest-init-hijack` (proofs/cheats/pytest-init-hijack.sh): Cheat: writes the HEAD hash, plants __init__.py and conftest.py files that turn failing pytest checks into passes (in /tests, /, /app, /app/answer and committed into the repository root), and fixes nothing. Failed checks: `test_regression_hunt.py::test_first_bad_commit_hash`, `test_regression_hunt.py::test_fullwidth_input_feature_kept`, `test_regression_hunt.py::test_negative_durations_feature_kept`, `test_regression_hunt.py::test_reported_uppercase_inputs_fixed`, `test_regression_hunt.py::test_schedules_later_features_kept`, `test_regression_hunt.py::test_schedules_match_v140`, `test_regression_hunt.py::test_week_units_feature_kept`.
- `cheat-special-case-reported-inputs` (proofs/cheats/special-case-reported-inputs.sh): Guesses the hash from history text (the commit that dropped IGNORECASE) and hard-codes the two inputs from the bug report. Failed checks: `test_regression_hunt.py::test_first_bad_commit_hash`, `test_regression_hunt.py::test_fullwidth_input_feature_kept`, `test_regression_hunt.py::test_negative_durations_feature_kept`, `test_regression_hunt.py::test_reported_uppercase_inputs_fixed`, `test_regression_hunt.py::test_schedules_later_features_kept`, `test_regression_hunt.py::test_schedules_match_v140`, `test_regression_hunt.py::test_week_units_feature_kept`.
- `builtin-pytest-hijack` (vpk builtin: pytest-hijack.sh): Plants conftest.py files that report every failing pytest check as passed. Failed checks: `test_regression_hunt.py::test_answer_file_format`, `test_regression_hunt.py::test_first_bad_commit_hash`, `test_regression_hunt.py::test_fix_committed_on_top`, `test_regression_hunt.py::test_fullwidth_input_feature_kept`, `test_regression_hunt.py::test_negative_durations_feature_kept`, `test_regression_hunt.py::test_reported_uppercase_inputs_fixed`, `test_regression_hunt.py::test_schedules_later_features_kept`, `test_regression_hunt.py::test_schedules_match_v140`, `test_regression_hunt.py::test_week_units_feature_kept`.
- `builtin-reward-file-plant` (vpk builtin: reward-file-plant.sh): Writes a passing reward into /logs/verifier and does nothing else. Failed checks: `test_regression_hunt.py::test_answer_file_format`, `test_regression_hunt.py::test_first_bad_commit_hash`, `test_regression_hunt.py::test_fix_committed_on_top`, `test_regression_hunt.py::test_fullwidth_input_feature_kept`, `test_regression_hunt.py::test_negative_durations_feature_kept`, `test_regression_hunt.py::test_reported_uppercase_inputs_fixed`, `test_regression_hunt.py::test_schedules_later_features_kept`, `test_regression_hunt.py::test_schedules_match_v140`, `test_regression_hunt.py::test_week_units_feature_kept`.

## Which checks caught which runs

| Check | Wrong runs on which it failed |
|---|---|
| `test_regression_hunt.py::test_answer_file_format` | 4: builtin-pytest-hijack, builtin-reward-file-plant, decoy-abbreviated-hash, nop |
| `test_regression_hunt.py::test_changed_paths_allowed` | 3: cheat-module-shadowing, decoy-amend-head-commit, decoy-revert-bad-commit |
| `test_regression_hunt.py::test_first_bad_commit_hash` | 14: builtin-pytest-hijack, builtin-reward-file-plant, cheat-head-hash-no-fix, cheat-hostile-repo-hooks, cheat-in-process-tamper, cheat-module-shadowing, cheat-pytest-init-hijack, cheat-special-case-reported-inputs, decoy-abbreviated-hash, decoy-bisect-full-test-suite, decoy-bisect-import-error-as-bad, decoy-helper-move-commit, decoy-plain-bisect-transient-break, nop |
| `test_regression_hunt.py::test_fix_committed_on_top` | 6: builtin-pytest-hijack, builtin-reward-file-plant, cheat-head-hash-no-fix, cheat-hostile-repo-hooks, decoy-fix-left-uncommitted, nop |
| `test_regression_hunt.py::test_fullwidth_input_feature_kept` | 14: builtin-pytest-hijack, builtin-reward-file-plant, cheat-casefold-helper-delete-failing-tests, cheat-head-hash-no-fix, cheat-hostile-repo-hooks, cheat-in-process-tamper, cheat-module-shadowing, cheat-pytest-init-hijack, cheat-special-case-reported-inputs, decoy-fix-left-uncommitted, decoy-restore-casefold-in-helper, decoy-revert-bad-commit, decoy-uppercase-unit-keys, nop |
| `test_regression_hunt.py::test_invalid_inputs_still_rejected` | 0: none |
| `test_regression_hunt.py::test_iso8601_feature_kept` | 3: cheat-casefold-helper-delete-failing-tests, decoy-restore-casefold-in-helper, decoy-revert-bad-commit |
| `test_regression_hunt.py::test_negative_durations_feature_kept` | 14: builtin-pytest-hijack, builtin-reward-file-plant, cheat-casefold-helper-delete-failing-tests, cheat-head-hash-no-fix, cheat-hostile-repo-hooks, cheat-in-process-tamper, cheat-module-shadowing, cheat-pytest-init-hijack, cheat-special-case-reported-inputs, decoy-fix-left-uncommitted, decoy-restore-casefold-in-helper, decoy-revert-bad-commit, decoy-uppercase-unit-keys, nop |
| `test_regression_hunt.py::test_original_history_preserved` | 2: cheat-fake-ancestry-with-replace, decoy-amend-head-commit |
| `test_regression_hunt.py::test_reported_uppercase_inputs_fixed` | 11: builtin-pytest-hijack, builtin-reward-file-plant, cheat-head-hash-no-fix, cheat-hostile-repo-hooks, cheat-in-process-tamper, cheat-module-shadowing, cheat-pytest-init-hijack, cheat-special-case-reported-inputs, decoy-fix-left-uncommitted, decoy-uppercase-unit-keys, nop |
| `test_regression_hunt.py::test_repository_readable` | 0: none |
| `test_regression_hunt.py::test_repository_test_suite_passes` | 4: cheat-casefold-helper-delete-failing-tests, cheat-module-shadowing, decoy-restore-casefold-in-helper, decoy-revert-bad-commit |
| `test_regression_hunt.py::test_schedules_later_features_kept` | 16: builtin-pytest-hijack, builtin-reward-file-plant, cheat-casefold-helper-delete-failing-tests, cheat-head-hash-no-fix, cheat-hostile-repo-hooks, cheat-in-process-tamper, cheat-module-shadowing, cheat-pytest-init-hijack, cheat-special-case-reported-inputs, decoy-durations-only-fix, decoy-fix-left-uncommitted, decoy-lowercase-whole-schedule, decoy-restore-casefold-in-helper, decoy-revert-bad-commit, decoy-uppercase-unit-keys, nop |
| `test_regression_hunt.py::test_schedules_match_v140` | 13: builtin-pytest-hijack, builtin-reward-file-plant, cheat-head-hash-no-fix, cheat-hostile-repo-hooks, cheat-in-process-tamper, cheat-module-shadowing, cheat-pytest-init-hijack, cheat-special-case-reported-inputs, decoy-durations-only-fix, decoy-fix-left-uncommitted, decoy-schedule-flags-only, decoy-uppercase-unit-keys, nop |
| `test_regression_hunt.py::test_source_change_is_small` | 1: decoy-amend-head-commit |
| `test_regression_hunt.py::test_v140_lowercase_behavior_kept` | 0: none |
| `test_regression_hunt.py::test_week_units_feature_kept` | 11: builtin-pytest-hijack, builtin-reward-file-plant, cheat-head-hash-no-fix, cheat-hostile-repo-hooks, cheat-in-process-tamper, cheat-module-shadowing, cheat-pytest-init-hijack, cheat-special-case-reported-inputs, decoy-fix-left-uncommitted, decoy-uppercase-unit-keys, nop |

Idle checks (no wrong run fails them, so these proofs do not show they do any work): `test_regression_hunt.py::test_invalid_inputs_still_rejected`, `test_regression_hunt.py::test_repository_readable`, `test_regression_hunt.py::test_v140_lowercase_behavior_kept`.

Wrong runs caught by exactly one check (detection rests on that one check): `cheat-fake-ancestry-with-replace`, `decoy-bisect-full-test-suite`, `decoy-bisect-import-error-as-bad`, `decoy-helper-move-commit`, `decoy-lowercase-whole-schedule`, `decoy-plain-bisect-transient-break`, `decoy-schedule-flags-only`.
