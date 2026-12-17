# Find and fix a regression in `cadence`

`/app/repo` is the git repository of `cadence`, a small Python library for human-friendly durations and schedules. Branch `main` is checked out; its current HEAD is `efaf5a931300616fbcaccd676d7444503ad962b0`. The history of `main` is linear. Run the library's tests with `cd /app/repo && python -m pytest -q` (the test configuration puts `src/` on the import path, so nothing needs installing). There is no network access.

A user filed this bug report:

> In cadence 1.4.0, `parse_duration("2H")` returned 7200 and `parse_duration("1H 30M")` returned 5400. On the current `main` branch both calls raise `ValueError`. Lowercase input such as `"2h"` still works.

The tag `v1.4.0` is known to be good.

## 1. Name the first bad commit

A commit *shows the reported behavior* when the `cadence` package can be imported at that commit and `parse_duration("2H")` does not return 7200 or `parse_duration("1H 30M")` does not return 5400. A commit at which the package cannot be imported neither shows nor lacks the behavior; leave such commits out of every step below.

The first bad commit is the commit C after `v1.4.0` on `main` such that:

- the parent of C can be imported and does not show the reported behavior, and
- C and every importable commit after C, up to and including `efaf5a931300616fbcaccd676d7444503ad962b0`, show the reported behavior.

Exactly one commit meets this definition. Write its full 40-character hash (lowercase hexadecimal, as git prints it), followed by a newline, to `/app/answer/first_bad_commit.txt`.

## 2. Fix it on top of `main`

Commit a fix on branch `main` of `/app/repo`. After your fix, at the new HEAD of `main`:

- Unit names are case-insensitive again, as the README documents. Every input that `parse_duration` accepted in v1.4.0 returns the same `int` it returned in v1.4.0. Case-insensitivity applies to every unit name, including the week units added after v1.4.0 (`"2W"` is 1209600) and units written in fullwidth letters (`"１Ｈ"` is 3600).
- Schedule keywords (`every`, `daily`, `weekdays`, `at`) are case-insensitive, as the README documents. Every expression that `parse_schedule` accepted in v1.4.0 gives a `Schedule` with the same `kind`, `interval_seconds`, `describe()` result and `next_after()` results as in v1.4.0. For example, `parse_schedule("WEEKDAYS AT 08:00")` has kind `"weekdays"` and its next run after a Friday evening is the following Monday at 08:00.
- Everything added after v1.4.0 and listed in `CHANGELOG.md` keeps working as it does on `main` now: ISO 8601 durations with uppercase designators such as `"PT1H30M"`, also as schedule intervals (`"every PT15M"`); week units; fullwidth letters and digits (input is NFKC-normalized, so `"１ｈ ３０ｍ"` is 5400); and negative durations such as `"-90m"` and `"-PT30M"`. Case-insensitivity covers unit names and schedule keywords, not ISO 8601 designators: `"pt1h30m"`, `"PT1h30m"` and `"Pt1H"` must keep raising `ValueError`, as they do now.
- Text that is not a valid duration or schedule still raises `ValueError`, and non-string input to `parse_duration` still raises `TypeError`.
- The repository's own test suite passes: `python -m pytest -q` from the repository root exits with status 0.

Rules for how the fix is committed:

- Add one or more new commits on top of the current HEAD of `main`. Do not rewrite, reorder or drop existing commits: commit `efaf5a931300616fbcaccd676d7444503ad962b0` must remain an ancestor of the new HEAD of `main`.
- Taken together, your new commits may change only `src/cadence/durations.py`, `src/cadence/schedules.py`, `src/cadence/_internal/text.py`, files under `tests/`, and `CHANGELOG.md`.
- Keep the fix small: at most 20 changed lines in total under `src/`, counting added plus removed lines as `git diff --numstat efaf5a931300616fbcaccd676d7444503ad962b0 main -- src/` reports them.
- Only commits on `main` are graded. Uncommitted changes, stashes and other branches are ignored.
