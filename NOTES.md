# Notes: decisions and likely questions

## Key decisions

1. **Separate verifier container for every task.** Harbor 0.24 can run the
   verifier in a fresh container from the task image and copy in only the
   declared artifacts. The behavior was checked before relying on it: the fresh
   container had the image's original files, the artifact directories with
   `.git` and file modes intact, an empty `/logs/verifier`, and none of the
   agent's background processes. In shared mode Harbor does not clear
   `/logs/verifier` and reads `reward.json` before `reward.txt`, so an agent
   can plant its own reward; separate mode removes that and every other
   "plant a file for the verifier" attack in one move.
2. **Hardened harness anyway.** `scripts/verifier_common/test.sh` assumes
   nothing: it deletes reward files, runs the checks from a fresh `mktemp -d`
   folder that holds only the files the task lists, uses `python3 -I`,
   `--noconftest`, `-c /dev/null`, `--import-mode=importlib`, no plugin
   autoload, and writes the reward last. Each task has cheats for planted
   `__init__.py`, `conftest.py`, stdlib-shadowing modules and planted reward
   files, and they score 0.
3. **Agent code runs in a child process as another user.** The ETL package and
   the patched library are executed by `sandbox.run_untrusted()`: uid 1500,
   minimal environment, timeout, `/tests` and the run folder mode 0700, and
   every process of that user killed afterwards. Outputs are parsed as
   untrusted data (no symlinks, size limits, read-only SQLite copies).
   `/logs/verifier` is a host bind mount, where chmod has no effect, so the
   sandbox could write there during its run; `verdict.py` cleans it after the
   kill.
4. **Hostile git repository.** The git task never runs git inside the agent's
   repository (hooks, `core.fsmonitor`, replace refs and grafts can all run
   code or lie about history). It clones with `--no-local`, its own global
   config, `GIT_CONFIG_NOSYSTEM=1`, `GIT_NO_REPLACE_OBJECTS=1` and
   `core.hooksPath=/dev/null`, then checks ancestry by hash.
5. **Generated worlds with deliberate traps.** Five of the six environments
   come from a seeded generator that stays out of the agent's image; the C
   library is written directly (not generated) and judged against an executable model of its
   header contracts. The generator (or the model) gives the ground truth; the
   reference solution recomputes the answers from what the agent sees. The
   two agreeing is the evidence that the task is fair, and each task's
   `dev/check_offline.sh` re-checks it without Docker.
6. **Strict contracts.** Each instruction defines every graded quantity
   (affected request, root backend, current revision, first bad commit,
   changed-line limit). Hidden requirements make a task unfair, and vague
   ones make the reward noisy.
7. **Binary reward plus breakdown.** All checks must pass for reward 1; the
   per-check JSON makes failures readable without partial credit.
8. **Proofs with verifier-proof-kit.** Oracle x3 (identical per-check results),
   nop, every decoy and cheat, two builtin cheats, plus a leak scan of the
   agent image. A decoy that scores 0 is evidence that a specific check
   works.
9. **Versioned tasks, fingerprinted proofs.** Each hardening round raises
   `version` in `task.toml`; Harbor records it in every trial's lock file, so
   results for retired versions never mix with the current one. A proof is
   tied to the task files it ran against by `proofs/task-fingerprint.txt`,
   and `scripts/check.sh` fails if a task changed after its proof or has no
   model trial on its current version.

## Likely interview questions

**How do you know a task is solvable?** The reference solution derives every
answer from the agent-visible environment, never from `/tests` (enforced by
`scripts/static_checks.py`), and is run three times with identical per-check
results. For the forensics task the oracle parses the logs from scratch and
matches the generator's ground truth on every field.

**How do you know the verifier is not too loose?** Decoys. Each is a complete
solution with one realistic mistake and must score 0. The per-check matrix in
each `proofs/REPORT.md` shows which check caught it. Several decoys are caught
by exactly one check, which shows that check is load-bearing.

**How do you know it is not too strict?** Tolerances and formats are stated in
the instruction (for example 0.05 s on times, any of three to six fractional
digits). The oracle is an independent implementation of the instruction, not
of the checks; where the verifier compares against a reference
implementation, that reference is cross-checked against the generator's
ground truth.

**What stops hard-coding?** The ETL verifier runs the agent's code on two
hidden input sets generated at grading time with seeds that exist only under
`/tests`. The git verifier tests 102 behavior cases, most not in the bug
report. The forensics answer depends on the specific seeded data.

**Why binary reward?** Partial credit on long tasks rewards the easy steps
and makes shortcut-seeking profitable. The breakdown keeps the signal for
analysis.

**Where can the verifier still be fooled?** In the git task the agent's
pytest configuration controls the run of the repository's own suite, so that
one check can be faked; it is not load-bearing. An independent review found
two holes, both now closed and kept as cheats. In the C library task the
incremental-build checks read `make -n` output, so a Makefile that rebuilt
everything every time behind a first word such as `env` passed them (it
scored 1); the verifier now plants a marker in every source a build must leave
alone, with its timestamps restored, and looks for the marker in the build
output. In the git task the fix could be kept under `tests/` to dodge the
20-line limit; the probe now sees only `src/`. Inside a shared container a
root agent could replace the interpreter; the separate container is the
answer. CPU-burning agent code is bounded only by the timeout.

**Why these traps?** They are the mistakes engineers make in real incidents
and repairs: trusting a host clock, sorting syslog lines without a year,
counting log lines instead of requests, ignoring a declared encoding, using a
standard-time offset across DST, keying on an id that is only unique per
source, letting a resend override a correction, bisecting with a predicate
that confuses "broken build" with "bug present", reverting a commit that later
work depends on.

**Why is the model budget so small and the turn cap so tight?** The
DeepSeek budget was a few US dollars for six tasks. The turn cap (40 or 60)
is reported next to every number. With one or two graded attempts per
version the confidence intervals are wide and stated.

**The model solved everything. Is the task set a failure?** As a benchmark of
frontier difficulty, yes, and the README says so. Each time deepseek-flash
passed, its trajectory was read for the shortcut it used (a file-history log
that pointed at the culprit, a grep that found the clock offset); the shortcut
was then removed with a rule stated in the instruction, the task re-proved
and the model re-run. It still passed: it writes small parsers, checks each answer against a
second method and scans every commit rather than trusting one bisect. What
remains is a set of fair, well-proved, cheat-resistant environments whose
difficulty for people is high and for current models is low, plus a clear
next step (compounding traps, more attempts, a stronger model).

**How would you scale this into an RL environment?** The generators take a
seed, so each task is a family: new seed, new logs, new repository, new
hidden sets, same verifier. Traps can be switched on and off for a difficulty
ladder. The proof battery runs per seed in CI.

**What did the model runs show?** deepseek-flash passed all 18 graded
trials, so these tasks do not separate it from stronger models; the per-task
READMEs list every trial. A failed trial would get a three-line note in
`results/failure_notes.json`; the only note there is for the one trial
stopped before grading.
