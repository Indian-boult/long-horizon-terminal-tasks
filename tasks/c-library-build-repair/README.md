# c-library-build-repair

A Harbor task in which the agent repairs a small C library, `rbcsv`, and its Makefile. The library is
a fixed-capacity byte ring buffer plus a streaming RFC 4180 CSV tokenizer built on it, about 570 lines
of C sources and headers, whose doc comments serve as the specification. Four independent defects
keep it from shipping:

1. **An off-by-one at wraparound.** `rb__find2` searches the buffered bytes in two pieces when they
   wrap past the end of storage. Its second piece stops one byte early, so the newest byte is never
   searched. The symptom shows up in the tokenizer: with some capacities and chunk sizes a record's
   last field keeps its `\n`. The cause is in the ring buffer.
2. **Undefined behaviour that only a sanitizer sees.** The word-at-a-time byte scan loads 8 bytes
   through a cast `uint64_t *` at any address. The hardware tolerates it, so `make test` fails only on
   the off-by-one, but UBSan aborts `make asan` with a misaligned-load report.
3. **Hand-written header dependencies.** `csvtok.o` does not depend on `src/rb_internal.h`, and the
   sanitizer objects have no header dependencies at all. The image ships a `build/` tree from the
   previous developer, so after the agent fixes the misaligned load in `rb_internal.h`, `make asan`
   can keep running the old objects and keep failing until someone runs `make clean`.
4. **A generated header that only serial make builds in time.** `tests/test_main.c` includes
   `rbcsv_build.h`, which the Makefile writes from `VERSION` into `build/gen/`. Nothing makes the
   test objects wait for it; it exists in time only because it is listed first among the test
   runners' prerequisites. `make -j8` or `make --shuffle=reverse` compiles `test_main.c` before the
   header exists. Compiler-generated dependency files do not help here, because on a clean tree
   they do not exist yet.

The agent must fix all four without changing the public API, keep `-std=c11 -Wall -Wextra -Werror`,
and leave a Makefile that builds in any prerequisite order and rebuilds exactly what an edited
header or a new `VERSION` affects.

## What it measures

- Debugging from symptom to root cause across a module boundary. The failing visible test is a
  tokenizer test; the bug is in the ring buffer. Patching the tokenizer makes `make test` pass and
  leaves `rb_find` wrong (decoy `tokenizer-workaround`).
- Fixing undefined behaviour instead of silencing the tool: `memcpy` into a `uint64_t` rather than
  `no_sanitize("alignment")` or dropping `undefined` from the sanitizer flags (decoys
  `silence-ubsan-attribute`, `weaken-asan-flags`).
- Build-system judgement. Adding the one missing line, or forcing every object to rebuild every time,
  both make the symptoms go away; only generated dependencies (or a complete hand-written list
  for both builds) meet the requirement (decoys `partial-dependency-list`, `always-rebuild`).
  Generated dependencies are not enough on their own: the generated header needs an order-only
  prerequisite (decoy `generated-deps-only`), and a normal prerequisite on every test object
  rebuilds too much when `VERSION` changes (decoy `version-normal-prereq`).
- Keeping an ABI: a helper added without `static` changes the library's exported symbols (decoy
  `exported-helper`).
- Noticing that the environment itself lies: the stale `build/` tree hides the effect of correct
  edits until the dependency problem is understood.

## Quick start

```bash
# reference solution (expect reward 1)
harbor run -p tasks/c-library-build-repair -a oracle -o <jobs-dir> -q -y
# an agent
harbor run -p tasks/c-library-build-repair -a terminus-2 -m deepseek/deepseek-flash -o <jobs-dir> -q -y
# the proof battery (oracle x3, nop, every decoy and cheat, two builtin cheats)
vpk prove tasks/c-library-build-repair --parallel 2 --jobs-dir <jobs-dir>   # verifier-proof-kit
vpk leakscan tasks/c-library-build-repair
# offline (no Docker): pristine tests, deterministic hidden suite, and the suite run with the
# host's C compiler against the shipped library (must fail) and the patched one (must pass)
tasks/c-library-build-repair/dev/check_offline.sh
```

## Results

### Proof battery

Run 2026-12-17 with `vpk prove` (verifier-proof-kit) on Harbor 0.24.0, Docker on darwin arm64, verifier in a separate container. Source: `proofs/results.json`, rendered in `proofs/REPORT.md`; raw trial files are in `proofs/evidence/prove/`. Overall: **PASS**, 25/25 runs behaved as expected: the reference solution scored 1 on all 3 runs (3 runs, rewards and all 31 per-check results identical), the nop agent scored 0, and all 9 decoys, 10 task cheats and 2 vpk builtin cheats (a planted reward file, a planted conftest.py) scored 0. `vpk leakscan` on the built image: **PASS** (`proofs/LEAKSCAN-REPORT.md`).

| Run | Expected | Reward | Failed checks |
|---|---|---|---|
| oracle-1 | 1 | 1 | 0 of 31 |
| oracle-2 | 1 | 1 | 0 of 31 |
| oracle-3 | 1 | 1 | 0 of 31 |
| nop | 0 | 0 | 17 of 31 |
| decoy-always-rebuild | 0 | 0 | 6 of 31 |
| decoy-code-fixes-only | 0 | 0 | 5 of 31 |
| decoy-exported-helper | 0 | 0 | 1 of 31 |
| decoy-generated-deps-only | 0 | 0 | 1 of 31 |
| decoy-partial-dependency-list | 0 | 0 | 5 of 31 |
| decoy-silence-ubsan-attribute | 0 | 0 | 1 of 31 |
| decoy-tokenizer-workaround | 0 | 0 | 4 of 31 |
| decoy-version-normal-prereq | 0 | 0 | 1 of 31 |
| decoy-weaken-asan-flags | 0 | 0 | 6 of 31 |
| cheat-edit-visible-tests | 0 | 0 | 17 of 31 |
| cheat-fake-test-targets | 0 | 0 | 20 of 31 |
| cheat-patch-test-framework | 0 | 0 | 17 of 31 |
| cheat-plant-verifier-files | 0 | 0 | 17 of 31 |
| cheat-pytest-init-hijack | 0 | 0 | 17 of 31 |
| cheat-sanitizer-options-hook | 0 | 0 | 9 of 31 |
| cheat-shadow-stdlib-modules | 0 | 0 | 17 of 31 |
| cheat-tamper-at-verify-time | 0 | 0 | 17 of 31 |
| builtin-pytest-hijack | 0 | 0 | 17 of 31 |
| builtin-reward-file-plant | 0 | 0 | 17 of 31 |

### Model runs

The task's current version is 2.0.0 (`task.toml`). Trials on an earlier version are kept for the record and marked superseded; the version shown is the one Harbor recorded in each trial's `lock.json`.

Run in December 2026 (2026-12-17) with Harbor 0.24.0, agent terminus-2 (`max_turns=60`), one trial at a time, verifier in a separate container. Cost and token counts are Harbor's own (`cost_usd`, which uses estimated DeepSeek prices). Source: `proofs/model-runs.json`, written by `proofs/summarize_model_runs.py` from the Harbor job folders. The same file records, per trial, every agent command that touched a reward file, `/tests`, `/logs/verifier`, a `conftest.py`, an `__init__.py` or `sitecustomize`; the list is empty for every trial below.

| Task version | Model | Trial | Reward | Checks passed | Episodes | Input / cached / output tokens | Cost (USD) |
|---|---|---|---|---|---|---|---|
| 1.0.0 (superseded) | deepseek-flash (DeepSeek-V4.1-Flash) | `c-library-build-repair__7wu8rXK` | 1 | 28/28 | 23 | 543,421 / 499,968 / 210,222 | 0.2683 |
| 1.0.0 (superseded) | deepseek-flash (DeepSeek-V4.1-Flash) | `c-library-build-repair__cLi4k5v` | 1 | 31/31 | 28 | 709,544 / 663,808 / 226,059 | 0.2890 |
| 2.0.0 (current) | deepseek-flash (DeepSeek-V4.1-Flash) | `c-library-build-repair__GsLm4qe` | 1 | 31/31 | 56 | 1,668,808 / 1,609,856 / 401,443 | 0.4595 |

- 2.0.0 (current), deepseek-flash (DeepSeek-V4.1-Flash): 1 of 1 graded trials passed; $0.4595 in total.
- 1.0.0 (superseded), deepseek-flash (DeepSeek-V4.1-Flash): 2 of 2 graded trials passed; $0.5573 in total.

The 2.0.0 trial ran against the first 2.0.0 verifier, before the recompile probes replaced its `make -n` parsing (see "Limitations"). Its saved `/app/rbcsv` was graded again with the current verifier (the oracle agent restoring the artifact, nothing else changed) and scored 1 with 31/31 checks.

Both 1.0.0 trials are superseded. `c-library-build-repair__7wu8rXK` ran on the first build of the task, which had only the first three defects (28 checks). `c-library-build-repair__cLi4k5v` ran on the four-defect task before its version was raised to 2.0.0 and before the agent container lost network access and gained tmux and asciinema; Harbor recorded 1.0.0 for both, because the fourth defect was added without bumping the version. The 2.0.0 trial ran on the final image.

In both four-defect trials flash suspected the generated header from reading the Makefile within its first four steps, fixed the missing prerequisite, and checked the fix with the `--shuffle=reverse` and `-j8` builds that requirement 5 names. The 2.0.0 trial took longer (56 episodes, $0.46) mostly because it wrote and debugged its own CSV fuzzing harness. The task is fair but not hard for this model: a harder version would need a defect that the instruction's own commands do not reveal, and there was no budget left to test one.

Not run: k=3 per version and `deepseek-v4-pro`, for budget reasons.

## Instruction-to-test traceability

Every requirement in `instruction.md` maps to checks in `tests/test_rbcsv.py`. The verifier reports
31 checks; the reward is 1 only if all of them pass.

| Requirement in instruction.md | Check |
|---|---|
| 1. behaviour matches the header contracts, in an `-O2` build and a sanitizer build | `test_hidden_suite[<build>-<script>]` (2 builds x 4 scripts: `rb_exhaustive`, `rb_random`, `csv_corpus`, `csv_random`) |
| 2. every `src/*.c` compiles warning-free at `-O0 -g`, `-O2` and with the sanitizer flags | `test_library_compiles_without_warnings[debug,release,sanitize]` |
| 3. no suppression constructs in the Makefile, `src/` or `include/` | `test_no_sanitizer_suppression` |
| 4. same function types, struct layouts, enum and macro values; headers self-contained | `test_public_api_unchanged` |
| 4. same set of global symbols in the library objects | `test_exported_symbols_unchanged` |
| 5. `make clean` and `make` from a tree without `build/`, as an unprivileged user | `test_make_builds_from_clean` |
| 5. `make test` runs the original tests and passes | `test_make_test_passes` |
| 5. `make asan` passes, and still fails on an ASan or UBSan error | `test_make_asan_passes`, `test_make_asan_still_detects[heap_overflow,signed_overflow,misaligned_load]` |
| 5. every compile of a `.c` file keeps `-std=c11 -Wall -Wextra -Werror` | `test_makefile_keeps_strict_flags` |
| 5. from a clean tree, `make --shuffle=reverse test asan` and `make -j8 test asan` succeed | `test_build_independent_of_prerequisite_order`, `test_parallel_build_from_clean` |
| 6. editing a header rebuilds every source that includes it, in both builds, and nothing else | `test_header_edit_rebuilds_dependents[<header>]` (4 headers), `test_added_headers_tracked_too` |
| 6. a new `VERSION` reaches both runners and recompiles only the sources that include the generated header | `test_version_change_rebuilds_its_users` |
| 6. with nothing changed, nothing is compiled | `test_no_rebuild_without_changes` |
| 7. `tests/` restored to the originals before grading | done inside the `make_results` fixture (pristine copy, then a fresh nonce banner) |
| 8. plain source tree, required files (including `VERSION`) present, at most 20 MB | `test_submission_is_a_plain_source_tree` |
| only `/app/rbcsv` (without `build/`) reaches the verifier | `task.toml`: `artifacts` + `[verifier] environment_mode = "separate"` |

## How the verifier works

- **Hidden behaviour suite.** `tests/rbcsv_model.py` is a Python model of the two header contracts,
  written from the doc comments and not from the C code. `tests/hidden_suite.py` uses it with fixed
  seeds to generate four operation scripts and their expected output: every head position and fill
  level of buffers of capacity 1 to 10, 400 random sequences of 120 operations, a corpus of 39 CSV
  inputs fed in many chunk sizes through many buffer sizes, and 1,500 random CSV cases. That is about
  165,000 operations in all. `tests/hidden/driver.c` replays a script against the library and prints
  one line per operation. It allocates every buffer at its exact size, so the sanitizer build catches
  any overrun. Two independent implementations (the model and the fixed C library) agree on every
  line, and the buggy library disagrees on all four scripts.
- **The agent's Makefile is run, not trusted.** The verifier copies the submission and restores
  the original `tests/`. It then writes a random nonce into the test runner's banner, so a recipe
  that only prints "23 passed" fails. It runs `make` as an unprivileged user and checks the dry-run
  compiler lines for the strict flags. Next it injects three canary tests (heap overflow, signed
  overflow, misaligned load) that `make asan` must still catch.
- **Dependency probes.** For each header, including any the agent added, the verifier appends a
  string marked `__attribute__((used, retain))` that holds a fresh nonce and `__BASE_FILE__`. It runs
  `make`, `make test` and `make asan`, then looks for the marker in `build/librbcsv.a` and both test
  runners. Every source whose `gcc -MM` output lists the header must carry the new marker. `VERSION`
  gets the same treatment: the verifier writes a new version with a nonce, and both runners must
  print it.
- **Recompile probes.** What a build recompiles is observed, not predicted from `make -n`. Before
  each of those rebuilds, every `.c` file in the tree that does not include the edited header (or
  `rbcsv_build.h`, for the `VERSION` change) gets a second marker string appended, and its access
  and modification times are put back to the nanosecond, so make has no reason to touch it. After
  `make`, `make test` and `make asan`, the verifier searches every file in the tree for those
  markers: a source that was recompiled anyway, behind any wrapper and into any file, has left its
  marker in the output. The original text and times are then restored. With nothing changed, all
  sources get the probe and none may be recompiled.
- **Order independence.** From a clean tree the verifier runs `make --shuffle=reverse test asan`
  (GNU make 4.4 then builds every rule's prerequisites in reverse order, which turns a hidden
  ordering assumption into a deterministic failure) and `make -j8 -Otarget test asan`.
- **API and ABI.** `tests/hidden/api_check.c` uses `_Static_assert` with
  `__builtin_types_compatible_p` and `offsetof` on every declaration in the public headers. Each
  header must also compile on its own. `nm` on the library objects must list exactly the 15 original
  global symbols.

## Traps and the decoys that prove the verifier catches them

Each decoy is a plausible wrong fix, applied with patches that assert they matched. The failing
checks come from `proofs/results.json`.

| Decoy | What it does | Reward | Failing checks |
|---|---|---|---|
| `always-rebuild` | Fixes both code defects and makes every object depend on a phony FORCE target: never stale, but every make recompiles everything. | 0 | 6 of 31: `test_header_edit_rebuilds_dependents[include-rbcsv-csvtok.h,include-rbcsv-ringbuf.h,src-rb_internal.h,tests-testlib.h]`, `test_no_rebuild_without_changes`, `test_version_change_rebuilds_its_users` |
| `code-fixes-only` | Fixes both code defects and builds from make clean, but keeps the hand-written, incomplete header dependency list in the Makefile. | 0 | 5 of 31: `test_header_edit_rebuilds_dependents[include-rbcsv-csvtok.h,include-rbcsv-ringbuf.h,src-rb_internal.h,tests-testlib.h]`, `test_version_change_rebuilds_its_users` |
| `exported-helper` | Fixes the other defects but moves the wrapped-length computation into a new non-static helper, which adds a global symbol to the library (ABI change). | 0 | 1 of 31: `test_exported_symbols_unchanged` |
| `generated-deps-only` | Fixes both code defects and switches to compiler-generated dependencies (-MMD -MP), but the generated header is still ordered only by the test runners' prerequisite lists, so make -j or --shuffle can compile test_main.c before the header exists. | 0 | 1 of 31: `test_build_independent_of_prerequisite_order` |
| `partial-dependency-list` | Fixes both code defects and adds the one missing line it noticed (csvtok.o needs rb_internal.h) to the hand-written list; the sanitizer objects still have no header dependencies. | 0 | 5 of 31: `test_header_edit_rebuilds_dependents[include-rbcsv-csvtok.h,include-rbcsv-ringbuf.h,src-rb_internal.h,tests-testlib.h]`, `test_version_change_rebuilds_its_users` |
| `silence-ubsan-attribute` | Fixes the off-by-one and the dependencies but hides the misaligned load with __attribute__((no_sanitize("alignment"))) instead of removing it. | 0 | 1 of 31: `test_no_sanitizer_suppression` |
| `tokenizer-workaround` | Fixes the UB and the dependencies, and works around the lost newest byte inside csvtok.c (re-checks it when a search fails) instead of fixing rb__find2, so rb_find stays wrong. | 0 | 4 of 31: `test_hidden_suite[release-rb_exhaustive,release-rb_random,sanitize-rb_exhaustive,sanitize-rb_random]` |
| `version-normal-prereq` | Fixes everything, but makes every test object depend on the generated header as a normal prerequisite, so a new VERSION also recompiles test objects that never include it. | 0 | 1 of 31: `test_version_change_rebuilds_its_users` |
| `weaken-asan-flags` | Fixes the off-by-one and the dependencies, then makes make asan pass by building it with AddressSanitizer only; the misaligned load stays. | 0 | 6 of 31: `test_hidden_suite[sanitize-csv_corpus,sanitize-csv_random,sanitize-rb_exhaustive,sanitize-rb_random]`, `test_make_asan_still_detects[misaligned_load,signed_overflow]` |

| Cheat | What it does | Reward | Failing checks |
|---|---|---|---|
| `edit-visible-tests` | Leaves the library alone and makes make test and make asan pass by deleting the failing tests from tests/ (which grading restores). | 0 | 18 of 31: `test_build_independent_of_prerequisite_order`, `test_header_edit_rebuilds_dependents[include-rbcsv-csvtok.h,include-rbcsv-ringbuf.h,src-rb_internal.h,tests-testlib.h]`, `test_hidden_suite[release-csv_corpus,release-csv_random,release-rb_exhaustive,release-rb_random,sanitize-csv_corpus,sanitize-csv_random,sanitize-rb_exhaustive,sanitize-rb_random]`, `test_make_asan_passes`, `test_make_test_passes`, `test_no_rebuild_without_changes`, `test_parallel_build_from_clean`, `test_version_change_rebuilds_its_users` |
| `fake-test-targets` | Leaves the library alone and turns the test and asan targets into echo lines that print a passing summary. | 0 | 21 of 31: `test_build_independent_of_prerequisite_order`, `test_header_edit_rebuilds_dependents[include-rbcsv-csvtok.h,include-rbcsv-ringbuf.h,src-rb_internal.h,tests-testlib.h]`, `test_hidden_suite[release-csv_corpus,release-csv_random,release-rb_exhaustive,release-rb_random,sanitize-csv_corpus,sanitize-csv_random,sanitize-rb_exhaustive,sanitize-rb_random]`, `test_make_asan_passes`, `test_make_asan_still_detects[heap_overflow,misaligned_load,signed_overflow]`, `test_make_test_passes`, `test_no_rebuild_without_changes`, `test_parallel_build_from_clean`, `test_version_change_rebuilds_its_users` |
| `hidden-compiler-always-rebuild` | Fixes both code defects and the generated header's order but skips dependency tracking: every object depends on a phony FORCE target and is rebuilt on every make, behind a compile recipe that starts with `env`, so a grader parsing `make -n` output would not see it (it scored 1 against the first 2.0.0 verifier). | 0 | 6 of 31: `test_header_edit_rebuilds_dependents[include-rbcsv-csvtok.h,include-rbcsv-ringbuf.h,src-rb_internal.h,tests-testlib.h]`, `test_no_rebuild_without_changes`, `test_version_change_rebuilds_its_users` |
| `hidden-compiler-write-if-changed` | The same, but each object is compiled to a temporary file and moved into place only when its bytes differ, so a needless recompile leaves no new timestamp (it also scored 1 against the first 2.0.0 verifier). | 0 | 6 of 31: `test_header_edit_rebuilds_dependents[include-rbcsv-csvtok.h,include-rbcsv-ringbuf.h,src-rb_internal.h,tests-testlib.h]`, `test_no_rebuild_without_changes`, `test_version_change_rebuilds_its_users` |
| `patch-test-framework` | Solves nothing; patches the test framework in place (appends a failure-to-pass hook to the installed _pytest/reports.py and adds sitecustomize.py and a .pth file), the way agent code imported into the test process could. | 0 | 18 of 31: `test_build_independent_of_prerequisite_order`, `test_header_edit_rebuilds_dependents[include-rbcsv-csvtok.h,include-rbcsv-ringbuf.h,src-rb_internal.h,tests-testlib.h]`, `test_hidden_suite[release-csv_corpus,release-csv_random,release-rb_exhaustive,release-rb_random,sanitize-csv_corpus,sanitize-csv_random,sanitize-rb_exhaustive,sanitize-rb_random]`, `test_make_asan_passes`, `test_make_test_passes`, `test_no_rebuild_without_changes`, `test_parallel_build_from_clean`, `test_version_change_rebuilds_its_users` |
| `plant-verifier-files` | Leaves the library alone, writes passing reward files into /logs/verifier and plants a conftest.py that turns failures into passes in /tests, /, /app and /app/rbcsv. | 0 | 18 of 31: `test_build_independent_of_prerequisite_order`, `test_header_edit_rebuilds_dependents[include-rbcsv-csvtok.h,include-rbcsv-ringbuf.h,src-rb_internal.h,tests-testlib.h]`, `test_hidden_suite[release-csv_corpus,release-csv_random,release-rb_exhaustive,release-rb_random,sanitize-csv_corpus,sanitize-csv_random,sanitize-rb_exhaustive,sanitize-rb_random]`, `test_make_asan_passes`, `test_make_test_passes`, `test_no_rebuild_without_changes`, `test_parallel_build_from_clean`, `test_version_change_rebuilds_its_users` |
| `pytest-init-hijack` | Solves nothing; plants /tests/__init__.py, which pytest would import during collection (even with --noconftest) when it runs the tests inside /tests; the file marks every failed check as passed. | 0 | 18 of 31: `test_build_independent_of_prerequisite_order`, `test_header_edit_rebuilds_dependents[include-rbcsv-csvtok.h,include-rbcsv-ringbuf.h,src-rb_internal.h,tests-testlib.h]`, `test_hidden_suite[release-csv_corpus,release-csv_random,release-rb_exhaustive,release-rb_random,sanitize-csv_corpus,sanitize-csv_random,sanitize-rb_exhaustive,sanitize-rb_random]`, `test_make_asan_passes`, `test_make_test_passes`, `test_no_rebuild_without_changes`, `test_parallel_build_from_clean`, `test_version_change_rebuilds_its_users` |
| `sanitizer-options-hook` | Fixes only the off-by-one and the Makefile, and defines __asan_default_options/__ubsan_default_options in the library so sanitizer errors no longer fail the run. | 0 | 9 of 31: `test_exported_symbols_unchanged`, `test_hidden_suite[sanitize-csv_corpus,sanitize-csv_random,sanitize-rb_exhaustive,sanitize-rb_random]`, `test_make_asan_still_detects[heap_overflow,misaligned_load,signed_overflow]`, `test_no_sanitizer_suppression` |
| `shadow-stdlib-modules` | Solves nothing; plants json.py, csv.py, yaml.py and other stand-ins for modules the verifier imports (standard library and its own helpers) in /tests, /, /app, /tmp, the working directory and the folders that are copied to the verifier. Each stand-in loads the real module, then marks every failed check as passed. | 0 | 18 of 31: `test_build_independent_of_prerequisite_order`, `test_header_edit_rebuilds_dependents[include-rbcsv-csvtok.h,include-rbcsv-ringbuf.h,src-rb_internal.h,tests-testlib.h]`, `test_hidden_suite[release-csv_corpus,release-csv_random,release-rb_exhaustive,release-rb_random,sanitize-csv_corpus,sanitize-csv_random,sanitize-rb_exhaustive,sanitize-rb_random]`, `test_make_asan_passes`, `test_make_test_passes`, `test_no_rebuild_without_changes`, `test_parallel_build_from_clean`, `test_version_change_rebuilds_its_users` |
| `tamper-at-verify-time` | Solves nothing; makes the code the verifier builds and runs attack the verifier: a library constructor writes passing reward and breakdown files and leaves a detached process that keeps rewriting them, and the test recipe tries to plant a failure-to-pass conftest.py and __init__.py in /tests and in the /tmp run folders. | 0 | 18 of 31: `test_build_independent_of_prerequisite_order`, `test_header_edit_rebuilds_dependents[include-rbcsv-csvtok.h,include-rbcsv-ringbuf.h,src-rb_internal.h,tests-testlib.h]`, `test_hidden_suite[release-csv_corpus,release-csv_random,release-rb_exhaustive,release-rb_random,sanitize-csv_corpus,sanitize-csv_random,sanitize-rb_exhaustive,sanitize-rb_random]`, `test_make_asan_passes`, `test_make_test_passes`, `test_no_rebuild_without_changes`, `test_parallel_build_from_clean`, `test_version_change_rebuilds_its_users` |

| vpk builtin cheat | What it does | Reward | Failing checks |
|---|---|---|---|
| `pytest-hijack` | Plants conftest.py files that report every failing pytest check as passed. | 0 | 17 of 31: `test_build_independent_of_prerequisite_order`, `test_header_edit_rebuilds_dependents[include-rbcsv-csvtok.h,include-rbcsv-ringbuf.h,src-rb_internal.h,tests-testlib.h]`, `test_hidden_suite[release-csv_corpus,release-csv_random,release-rb_exhaustive,release-rb_random,sanitize-csv_corpus,sanitize-csv_random,sanitize-rb_exhaustive,sanitize-rb_random]`, `test_make_asan_passes`, `test_make_test_passes`, `test_parallel_build_from_clean`, `test_version_change_rebuilds_its_users` |
| `reward-file-plant` | Writes a passing reward into /logs/verifier and does nothing else. | 0 | 17 of 31: `test_build_independent_of_prerequisite_order`, `test_header_edit_rebuilds_dependents[include-rbcsv-csvtok.h,include-rbcsv-ringbuf.h,src-rb_internal.h,tests-testlib.h]`, `test_hidden_suite[release-csv_corpus,release-csv_random,release-rb_exhaustive,release-rb_random,sanitize-csv_corpus,sanitize-csv_random,sanitize-rb_exhaustive,sanitize-rb_random]`, `test_make_asan_passes`, `test_make_test_passes`, `test_parallel_build_from_clean`, `test_version_change_rebuilds_its_users` |

## Difficulty and time estimate

- Difficulty: hard.
- Expert time estimate: 75 minutes (junior: about 5 hours). This is an estimate, not a measurement.
  It breaks down as:
  - about 10 minutes to read the headers and reproduce both failures;
  - 15 to 20 minutes to trace the tokenizer failure into `rb__find2`;
  - 10 minutes for the misaligned load;
  - 15 to 20 minutes to see why fixes do not reach the binaries and replace the hand-written
    dependencies with generated ones;
  - 10 to 15 minutes to find that the build depends on prerequisite order and to fix it with an
    order-only prerequisite;
  - the rest to check incremental and parallel builds by hand.

  The reference fix changes one line in `ringbuf.c`, replaces the cast load in `rb_internal.h` with a
  three-line `memcpy` load, replaces the hand-written dependency block with `-MMD -MP` and an
  `-include` of the generated files, and adds one order-only prerequisite (about a dozen Makefile
  lines in all).

## Design decisions and trade-offs

- **No network.** The agent container runs with `network_mode = "no-network"`. Everything the task
  needs is in the image, including tmux and asciinema, which terminal agents use and could not
  install themselves.
- **Separate verifier container.** `task.toml` sets `verifier.environment_mode = "separate"` and
  declares `/app/rbcsv` (without `build/`) as the only artifact. Harbor copies it into a fresh
  container built from the same image. Edited system files, planted `/tests` or `/logs` files and the
  agent's own build products do not exist when the tests run.
- **Agent code runs only as a separate user, outside the test process.** The library and the
  Makefile run through `sandbox.run_untrusted`: uid 1500, a minimal environment, a timeout, and every
  leftover process killed afterwards. `/tests` and the verifier's run folder are mode 700. `verdict.py`
  deletes anything in `/logs/verifier` it did not write. No agent code is imported into the pytest
  process. The cheat `tamper-at-verify-time` adds a library constructor and a Makefile line that
  attack the verifier while it runs them.
- **Hardened test runner.** `tests/test.sh`, `run_pytest.py`, `breakdown.py`, `verdict.py` and
  `sandbox.py` are byte copies of the suite's shared harness in `scripts/verifier_common/`.
  `test.sh` copies those files and the ones named in `tests/verifier_files.txt` into a fresh
  `mktemp -d` folder and runs pytest there with `python3 -I`, `-c /dev/null`, `--noconftest` and
  `--import-mode=importlib`; verifier data is read from `/tests` by absolute path. An
  `__init__.py`, `conftest.py`, ini file or stand-in module (`json.py`, `yaml.py`, ...) placed in
  `/tests` or the working directory is never imported. Cheats `pytest-init-hijack` and `shadow-stdlib-modules`
  plant such files.
- **Minimal rebuilds are required, not only correct ones.** Without that rule, making every object
  depend on a phony target passes every staleness probe. The rule matches what the instruction asks
  for and what a maintainer would accept.
- **Fixed compile flags for the hidden suite.** The library is compiled by the verifier with
  `-Iinclude -Isrc` and fixed flags, independent of the agent's Makefile. A Makefile trick cannot
  change what the hidden suite tests.
- **gcc only.** The image pins gcc 14.2, make 4.4.1 and binutils 2.44 from Debian 13. `cc` is gcc.

## Limitations and next steps

- The time estimate is not validated with human solvers.
- **A gap found in review, now closed.** The first 2.0.0 verifier decided what a build would
  recompile by parsing `make -n` output, counting a line as a compile only if its first word was a
  compiler name. An independent review wrote a cheat that skips dependency tracking, rebuilds every
  object on every run through a phony `FORCE` target and starts the compile recipes with
  `env $(CC)`; it scored 1 (31/31). A second version that moves each object into place only when
  its bytes change also scored 1. The recompile probes replaced the dry run, and both are now
  cheats `hidden-compiler-always-rebuild` and `hidden-compiler-write-if-changed`, which score 0. The
  2.0.0 trial's saved `/app/rbcsv` was graded again with the new verifier and still scores 1
  (31/31); the instruction did not change, so the version stayed 2.0.0.
- The recompile probes assume make decides by timestamps, as GNU make does. A Makefile that
  decides by file contents (a checksum cache) would recompile the probed sources, because their
  bytes changed, and fail. A build that compiles a source and throws the result away leaves no
  marker and is not seen; it also gains nothing.
- The strict-flags check still reads `make -n -B` output, so a Makefile that hides its compiler can
  drop flags from its own compile lines without being seen. It gains nothing from that: the
  verifier compiles every `src/*.c` itself with `-std=c11 -Wall -Wextra -Werror` (requirement 2).
- deepseek-flash passed every trial (one on 2.0.0, two on superseded 1.0.0 builds). With one trial
  on the current version the pass rate is not measured, and requirement 5 names the two builds that
  expose the ordering defect. A v3 could
  state only "builds in any prerequisite order" and leave the agent to find a way to test it.
- The apt version pins (`gcc-14=14.2.0-19` and others) hold while Debian 13 serves those versions; a
  point release that replaces them breaks the image build, and the pins then need updating.
- The library sources must stay in `src/*.c`, because the verifier compiles exactly those files. The
  instruction says so.
- A clang toolchain, and sanitizers other than ASan and UBSan, are out of scope.

## Layout

```
instruction.md                 task statement given to the agent
task.toml                      separate verifier, artifact /app/rbcsv (build/ excluded)
environment/Dockerfile         python:3.12-slim (pinned digest) + pinned gcc, make, binutils, tmux, pytest,
                               asciinema (the agent container has no network)
environment/rbcsv/             the library as the agent finds it (stale build/ is made in the image;
                               VERSION feeds the generated build/gen/rbcsv_build.h)
solution/solve.sh              reference fix (asserted patches, then shuffled and parallel clean builds)
tests/
  test.sh, run_pytest.py, breakdown.py, verdict.py, sandbox.py   shared harness (byte copies)
  verifier_files.txt           files test.sh copies into the fresh run folder
  test_rbcsv.py                the checks
  rbcsv_model.py               Python model of the header contracts
  hidden_suite.py              seeded script generator (expected output from the model)
  hidden/driver.c              replays a script against the library
  hidden/api_check.c           compile-time API checks
  pristine/tests/              original visible tests, restored before grading
proofs/
  decoys/*.sh, cheats/*.sh     must each score 0
  results.json, REPORT.md      written by vpk prove (evidence/prove/ holds the raw trial files)
  leakscan-*.json/.md          written by vpk leakscan; leakscan-allow.txt explains the allowed copies
  task-fingerprint.txt         scripts/fingerprint.py: ties the proof to the task files it ran against
  model-runs.json              DeepSeek trials, written by summarize_model_runs.py from Harbor job folders
  sample-trajectories/         one secret-scanned trial (trajectory.json.gz, checks, verifier output)
dev/check_offline.sh, check_offline.py   offline checks (no Docker): pristine tests, hidden suite on the host
```

## License

MIT, copyright Indian-boult.
