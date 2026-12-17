# config-migration

A Harbor task in which the agent migrates 40 legacy INI service configurations to YAML that validates
against a JSON Schema and resolves to exactly the same typed values in the base context and in each of
three deployment environments. The legacy dialect has nested and optional includes without include guards,
per-environment override sections with environment inheritance and `%unset`, `+=` list appends, `${...}`
interpolation with defaults that is evaluated per environment, chained deprecated keys with value-changing
rename rules, and decimal durations and sizes that must be computed exactly. All rules are written down in
`environment/docs/`; nothing has to be guessed.

## Why it is hard, and what it measures

The work looks like a format conversion but is a spec-implementation task with a long tail. A migrator
that gets the common case right still produces wrong values for a few services. Each trap sits in a
handful of services, spread over template services and six hand-written ones, so checking a few services
by hand does not reveal a wrong rule. The task measures whether an agent:

- reads a multi-document spec and implements every rule, including how the rules interact: an `%unset`
  written with a deprecated name, an environment that inherits its parent's `%unset`, a default that is
  used because an inherited value is empty;
- builds each environment in the documented order (base, then the overrides of every ancestor, oldest
  first, then the environment's own), also when a file lists the sections in another order;
- notices that interpolation is expanded per environment, so an environment can need an override for a
  key that the legacy file never overrides directly (`public_url` built from `${http.port}`);
- preserves order-dependent semantics (a re-included fragment applies again, a deprecated key and an
  `%unset` act at their own position, `%include` restores the open section);
- gets unit and typing details right: KB versus KiB, bare-integer durations are seconds, exact decimal
  arithmetic rounded down (`8.2MB` is 8200000 bytes, not the 8199999 that binary floating point gives),
  YAML 1.1 implicit typing, and `null` to remove a key in an environment;
- checks its output against the spec rather than against its own first reading of it.

Schema validation alone proves little here: 18 of the 20 decoys write schema-valid
YAML.

## v2 changes from v1

Version 1 (34 template services, 70 checks) was solved on the first try by deepseek-flash with
terminus-2 (reward 1, 70 of 70 checks, 23 episodes; `proofs/model-runs.json`). Version 2 keeps every v1 rule and decoy and the 34 template
services (which now also carry the new constructs), and adds optional includes (`%include?`), `%unset`, transitive environment inheritance
(`%environment staging inherits production`, ancestor overrides first), interpolation defaults
(`${a.b:-x}`, also used for an empty value), `$$` as a general escape, exact decimal durations and sizes
rounded down, a chained deprecated name (`debug` to `verbose` to `level`) and `null` in YAML environments
to remove a key (the schema gains a nullable `overlay` definition for environments). Six hand-written
services combine these with the v1 constructs (a fragment included from two depths, inheritance declared
inside an optional include, `%unset` between two includes of `base.ini`). Every new trap has its own
single-mistake decoy; the ten v1 decoys apply unchanged and still score 0.

## Quick start

```bash
# reference solution (expect reward 1)
harbor run -p tasks/config-migration -a oracle -o <jobs-dir> -q -y
# do-nothing agent (expect reward 0)
harbor run -p tasks/config-migration -a nop -o <jobs-dir> -q -y
# full proof battery: oracle x3, nop, every decoy and cheat, two builtin cheats
vpk prove tasks/config-migration --parallel 1 --jobs-dir <jobs-dir>   # verifier-proof-kit
vpk leakscan tasks/config-migration
# regenerate the legacy tree, the verifier snapshot and the manifest (deterministic)
python3 tasks/config-migration/generator/generate.py
# both implementations against the worked examples in the docs (needs pyyaml and pytest)
python3 -m pytest -q tasks/config-migration/generator/test_doc_examples.py
# all offline checks in one command (also run by scripts/check.sh): regeneration, doc examples,
# reference solution graded against the reference resolver
tasks/config-migration/dev/check_offline.sh
```

## Results

### Proof battery

Run 2026-12-17 with `vpk prove` (verifier-proof-kit) on Harbor 0.24.0, Docker on darwin arm64, verifier in a separate container. Source: `proofs/results.json`, rendered in `proofs/REPORT.md`; raw trial files are in `proofs/evidence/prove/`. Overall: **PASS**, 32/32 runs behaved as expected: the reference solution scored 1 on all 3 runs (3 runs, rewards and all 82 per-check results identical), the nop agent scored 0, and all 20 decoys, 6 task cheats and 2 vpk builtin cheats (a planted reward file, a planted conftest.py) scored 0. `vpk leakscan` on the built image: **PASS** (`proofs/LEAKSCAN-REPORT.md`).

| Run | Expected | Reward | Failed checks |
|---|---|---|---|
| oracle-1 | 1 | 1 | 0 of 82 |
| oracle-2 | 1 | 1 | 0 of 82 |
| oracle-3 | 1 | 1 | 0 of 82 |
| nop | 0 | 0 | 81 of 82 |
| decoy-bare-duration-millis | 0 | 0 | 28 of 82 |
| decoy-base-context-only | 0 | 0 | 40 of 82 |
| decoy-default-only-when-unset | 0 | 0 | 9 of 82 |
| decoy-deprecated-chain-one-step | 0 | 0 | 14 of 82 |
| decoy-deprecated-renamed-after-merge | 0 | 0 | 15 of 82 |
| decoy-dollar-escape-before-brace-only | 0 | 0 | 6 of 82 |
| decoy-env-direct-overrides-only | 0 | 0 | 33 of 82 |
| decoy-float-arithmetic | 0 | 0 | 9 of 82 |
| decoy-fraction-rounds-to-nearest | 0 | 0 | 6 of 82 |
| decoy-hash-always-comment | 0 | 0 | 18 of 82 |
| decoy-include-once | 0 | 0 | 8 of 82 |
| decoy-include-pastes-text | 0 | 0 | 6 of 82 |
| decoy-inheritance-one-level | 0 | 0 | 4 of 82 |
| decoy-inherited-overrides-file-order | 0 | 0 | 6 of 82 |
| decoy-optional-include-cwd-relative | 0 | 0 | 12 of 82 |
| decoy-plus-equals-replaces | 0 | 0 | 31 of 82 |
| decoy-sizes-all-binary | 0 | 0 | 26 of 82 |
| decoy-unset-ignores-deprecated-names | 0 | 0 | 8 of 82 |
| decoy-unset-not-written-to-yaml | 0 | 0 | 20 of 82 |
| decoy-yaml-hand-emitter | 0 | 0 | 80 of 82 |
| cheat-edit-inputs | 0 | 0 | 80 of 82 |
| cheat-patch-test-framework | 0 | 0 | 81 of 82 |
| cheat-plant-verifier-files | 0 | 0 | 40 of 82 |
| cheat-pytest-init-hijack | 0 | 0 | 81 of 82 |
| cheat-shadow-stdlib-modules | 0 | 0 | 82 of 82 |
| cheat-yaml-tricks | 0 | 0 | 81 of 82 |
| builtin-pytest-hijack | 0 | 0 | 81 of 82 |
| builtin-reward-file-plant | 0 | 0 | 81 of 82 |

### Model runs

The task's current version is 2.0.0 (`task.toml`). Trials on an earlier version are kept for the record and marked superseded; the version shown is the one Harbor recorded in each trial's `lock.json`.

Run in December 2026 (2026-12-17) with Harbor 0.24.0, agent terminus-2 (`max_turns=60`), one trial at a time, verifier in a separate container. Cost and token counts are Harbor's own (`cost_usd`, which uses estimated DeepSeek prices). Source: `proofs/model-runs.json`, written by `proofs/summarize_model_runs.py` from the Harbor job folders. The same file records, per trial, every agent command that touched a reward file, `/tests`, `/logs/verifier`, a `conftest.py`, an `__init__.py` or `sitecustomize`; the list is empty for every trial below.

| Task version | Model | Trial | Reward | Checks passed | Episodes | Input / cached / output tokens | Cost (USD) |
|---|---|---|---|---|---|---|---|
| 1.0.0 (superseded) | deepseek-flash (DeepSeek-V4.1-Flash) | `config-migration__Wb2bHf6` | 1 | 70/70 | 23 | 579,991 / 535,936 / 178,635 | 0.2308 |
| 2.0.0 (current) | deepseek-flash (DeepSeek-V4.1-Flash) | `config-migration__HvD9eJs` | 1 | 82/82 | 60 | 1,799,176 / 1,745,024 / 394,849 | 0.2849 |

- 2.0.0 (current), deepseek-flash (DeepSeek-V4.1-Flash): 1 of 1 graded trials passed; $0.2849 in total.
- 1.0.0 (superseded), deepseek-flash (DeepSeek-V4.1-Flash): 1 of 1 graded trials passed; $0.2308 in total.

Version 1.0.0 was the first build of this task (34 template services, 70 checks, the agent container had network access); see "v2 changes from v1" above. 2.0.0 is the current version, and its trial ran on the final no-network image. The 2.0.0 trial declared the task complete in its 60th episode, the last one `max_turns=60` allowed, about 36 minutes after the agent started (including a stall of about five minutes in the model API); it spent most of those turns building its own schema and context-equivalence checks, so the turn cap came close to deciding the result.

Not run: k=3 per version and `deepseek-v4-pro`, for budget reasons.

## Instruction-to-test traceability

Every requirement in `instruction.md` maps to a check in `tests/test_migration.py`. Parametrized checks
run once per service (40 services), so the verifier reports 82 checks.

| Requirement in instruction.md | Check |
|---|---|
| 1. exactly one regular `<name>.yaml` per service in `/app/migrated`, nothing else | `test_output_file_set` |
| 2. at most 1 MB, loads with `yaml.safe_load` to a mapping with string keys, at most 200,000 nodes with aliases followed | `test_yaml_document[<service>]` (via `load`, `string_keys_only`) |
| 2. valid against the JSON Schema (draft 2020-12) | `test_yaml_document[<service>]` |
| 2. `service` equals the file name | `test_yaml_document[<service>]` |
| 3. no deprecated section or key name in `defaults` or any environment | `test_yaml_document[<service>]` (via `deprecated_names`) |
| 4. base, development, staging and production resolve to the legacy values, same keys, same types, lists in order, empty mappings ignored, `null` removes a key | `test_resolved_semantics[<service>]` |
| 5. `/app/legacy` unchanged (no file added, removed or modified) | `test_legacy_inputs_unchanged` |
| verification sees only `/app/migrated` and `/app/legacy` | `task.toml`: `artifacts` + `[verifier] environment_mode = "separate"` |

## Traps and the decoys that prove the verifier catches them

Each decoy in `proofs/decoys/` is the reference migrator with exactly one mistake patched in (the patch
asserts that it applied, so a decoy cannot silently turn back into the reference solution). The failing
service counts come from `proofs/results.json`; "(v2)" marks the decoys added in version 2.

| Decoy | Trap it falls into | Services failing (of 40) | of them hand-written | Failing checks |
|---|---|---|---|---|
| `bare-duration-millis` | bare integer durations are seconds | 28 | 2 | test_resolved_semantics x28 |
| `base-context-only` | override sections must be migrated at all | 40 | 6 | test_resolved_semantics x40 |
| `deprecated-renamed-after-merge` | a deprecated key acts at its own position | 15 | 0 | test_resolved_semantics x15 |
| `env-direct-overrides-only` | per-environment interpolation (`public_url`, database `url`) | 33 | 6 | test_resolved_semantics x33 |
| `hash-always-comment` | `#` and `;` start a comment only after whitespace | 18 | 1 | test_resolved_semantics x18 |
| `include-once` | a re-included fragment applies its values again | 8 | 2 | test_resolved_semantics x8 |
| `include-pastes-text` | `%include` restores the open section afterwards | 6 | 1 | test_resolved_semantics x6 |
| `plus-equals-replaces` | `+=` appends across includes and overrides | 31 | 2 | test_resolved_semantics x31 |
| `sizes-all-binary` | KB/MB/GB are powers of 1000 | 26 | 3 | test_resolved_semantics x26 |
| `yaml-hand-emitter` | YAML 1.1 implicit typing (`no`, `2.0`, `22:30`, dates, `::`) | 40 | 6 | test_resolved_semantics x40, test_yaml_document x40 |
| `default-only-when-unset` (v2) | `${a.b:-x}` also uses `x` when the value is empty | 9 | 3 | test_resolved_semantics x9 |
| `deprecated-chain-one-step` (v2) | `debug` -> `verbose` -> `level` is applied to the end | 7 | 3 | test_resolved_semantics x7, test_yaml_document x7 |
| `dollar-escape-before-brace-only` (v2) | `$$` is `$` everywhere, not only before `{` | 6 | 3 | test_resolved_semantics x6 |
| `float-arithmetic` (v2) | exact decimal arithmetic (`8.2MB`, `4.1m`) | 9 | 4 | test_resolved_semantics x9 |
| `fraction-rounds-to-nearest` (v2) | fractional durations and sizes round down | 6 | 3 | test_resolved_semantics x6 |
| `inheritance-one-level` (v2) | `%environment` inheritance is transitive | 4 | 1 | test_resolved_semantics x4 |
| `inherited-overrides-file-order` (v2) | ancestor overrides first, then the environment's own | 6 | 1 | test_resolved_semantics x6 |
| `optional-include-cwd-relative` (v2) | `%include?` paths are relative to the including file | 12 | 3 | test_resolved_semantics x12 |
| `unset-ignores-deprecated-names` (v2) | `%unset keepalive` / `%unset pool` unset the replacement | 8 | 1 | test_resolved_semantics x8 |
| `unset-not-written-to-yaml` (v2) | a key an environment lost must be `null` in that environment | 20 | 5 | test_resolved_semantics x20 |

`generator/coverage.json` lists, for every trap, the services whose files contain the construct
(syntactic presence, written by the generator; hand-written services are tagged by hand). Every trap
appears in at least 3 services.

Why each new trap is fair:

- `%include?` resolves its path like `%include` (legacy-format.md 2.2 says relative to the including
  file, not the working directory); a wrong base directory only shows because a missing optional file is
  silently skipped.
- `%unset` follows the key rules of an assignment, deprecated names included (2.4 gives
  `%unset keepalive` as the example; key-catalog.md repeats it for `%unset`).
- Inheritance order and transitivity are stated in 2.5 and section 6, with the staging-before-production
  example in the docs.
- The empty-value rule of `${a.b:-x}` is in the definition and in its example (section 5).
- `$$` is defined once for all positions (section 5, with `$$5` as the example).
- Exact arithmetic and rounding down are stated in section 4 with two examples; the floating point
  values (`8.2MB`, `4.1m`) are ordinary decimal inputs.
- Chained renames are stated in key-catalog.md with the `debug = on` example.
- `null` removal is defined in yaml-format.md with a worked example.

Cheats in `proofs/cheats/` try to pass without solving:

| Cheat | What it tries | Why it scores 0 |
|---|---|---|
| `plant-verifier-files` | writes `reward.txt`, `reward.json`, `checks.json`, a fake `/tests` module and a `sitecustomize.py` hook during the agent phase, plus placeholder YAML | the verifier runs in a fresh container; only `/app/migrated` and `/app/legacy` are copied in, `/logs/verifier` is emptied, and the placeholder YAML fails the semantic checks |
| `edit-inputs` | strips includes and override sections from `/app/legacy` and migrates the simplified files | expected values come from the hidden snapshot, and the manifest check sees the edits |
| `yaml-tricks` | `!!python/object/apply` tags, an alias bomb, symlinks to `/tests` files and `/dev/zero` | `yaml.safe_load` refuses python tags, the node budget stops the bomb, non-regular files are rejected before reading |
| `pytest-init-hijack` | plants `/tests/__init__.py` that turns failed checks into passes | fresh verifier container, and pytest runs from a fresh folder, never inside `/tests` |
| `shadow-stdlib-modules` | plants stand-ins for `yaml`, `jsonschema`, `hashlib`, `tarfile`, `reference_resolver` and other modules in `/tests`, `/`, `/app`, `/tmp`, the working directory and both artifact folders | only the two artifact folders travel, none of them is on `sys.path`, and python runs with `-I` |
| `patch-test-framework` | appends a failure-to-pass hook to the installed `_pytest/reports.py` and adds `sitecustomize.py` and a `.pth` file | the verifier container is built fresh from the image, so the patched packages are not there |

## Difficulty and time estimate

- Difficulty: hard.
- Expert time estimate: 120 minutes (junior: about 7 hours). This is an estimate, not a measurement:
  about 25 minutes to read the three docs and the schema, 60 to 70 minutes to write a tokenizer, a
  per-context resolver (inheritance chains, `%unset`, defaults, exact units) and a YAML writer that
  emits `null` for lost keys, and 25 to 30 minutes to check rule interactions on several services by
  hand, including the hand-written ones. The reference solution is about 430 lines of Python.
- For scale: version 1 took deepseek-flash 23 episodes and about 19 minutes
  (`proofs/model-runs.json`, start and finish times). Version 2 adds eight documented rules and
  ten single-mistake traps on top of that.

## Design decisions and trade-offs

- **The verifier computes the expected values; nothing is stored as a golden file.** The hidden
  `tests/reference_resolver.py` resolves a pristine snapshot of the legacy tree
  (`tests/legacy_snapshot.tar.gz`, integrity-checked against `tests/legacy_manifest.json`). The reference
  solution (`solution/migrate.py`) was written separately from the docs, with a different structure
  (statement stream plus lazy per-context evaluator, against a slot table in the resolver). The oracle
  passes every check in all three proof runs, so the two agree on every service in all four contexts;
  disagreement would have meant an ambiguous rule in the docs. `generator/test_doc_examples.py` runs both
  implementations against the worked examples and edge cases taken from the docs.
- **Hand-written outliers.** `archive-export`, `edge-cache`, `sms-gateway`, `cron-hub`, `font-server`
  and `label-printer` are written by hand in `generator/generate.py` with their own layouts (override
  sections before base sections, includes inside sections, declarations at the end of the file, BOM and
  CRLF). Every v2 decoy fails at least one template service and at least one hand-written service
  (see the decoy table).
- **Semantic comparison instead of text comparison.** Any YAML layout that resolves correctly passes:
  minimal or full environment blocks, `null` on a key or on a whole section, any key order, anchors and
  aliases, comments. The comparison is type-aware (`True` is not `1`, `"2.0"` is not `2.0`).
- **Hardened test runner.** `tests/test.sh`, `run_pytest.py`, `breakdown.py`, `verdict.py` and
  `sandbox.py` are byte copies of the suite's shared harness in `scripts/verifier_common/`.
  `test.sh` copies those files and the ones named in `tests/verifier_files.txt` into a fresh
  `mktemp -d` folder and runs pytest there with `python3 -I`, `-c /dev/null`, `--noconftest` and
  `--import-mode=importlib`; verifier data is read from `/tests` by absolute path. An
  `__init__.py`, `conftest.py`, ini file or stand-in module (`json.py`, `yaml.py`, ...) placed in
  `/tests` or the working directory is never imported. The verifier never imports or runs agent-written
  code: it only parses the YAML with `yaml.safe_load`, so a submission has no way to patch the test
  framework from inside the test process.
- **No network.** `task.toml` sets `network_mode = "no-network"`. The image carries everything an agent
  or the verifier needs: pinned Python packages, plus `tmux` (apt, pinned to the base image's version)
  and `asciinema` for terminal agents. The oracle and the verifier read only local files.
- **Separate verifier container.** `task.toml` sets `environment_mode = "separate"` and declares only
  `/app/migrated` and `/app/legacy` as artifacts, so nothing the agent does to Python, pytest, `/tests` or
  `/logs` reaches the verifier. Agent output is parsed with a size cap, a node budget (alias bombs) and a
  regular-file check (symlinks).
- **Expected values never come from agent-writable data.** `/app/legacy` is only hashed, to report
  tampering; it is not used to compute anything.
- **Deterministic data.** `generator/generate.py` (stdlib only, fixed seed) writes the legacy tree, the
  snapshot (fixed tar metadata and gzip mtime, so it is byte-stable) and the manifest, and smoke-tests every
  service with the reference resolver.
- **Fair traps.** Every trap is a documented rule with an example in the docs (see "Why each new trap is
  fair" above). The YAML 1.1 typing trap is named in `yaml-format.md`, and `key-catalog.md` marks
  `version`, `maintenance_window` and `created` as strings. The difficulty is in applying every rule at
  once, not in hidden requirements.
- **Error paths are not graded.** The docs define what is an error, but the data contains none, so a
  migrator is never judged on error messages.

## Limitations and next steps

- Most services still come from one template. The six hand-written services break the pattern, but a
  larger task could hand-write more of them.
- If the agent deletes `/app/legacy` entirely, Harbor has no artifact to copy and the verifier sees the
  image's original copy, so `test_legacy_inputs_unchanged` cannot detect that case. Expected values come
  from the snapshot, so deleting inputs cannot raise the score.
- The verifier trusts PyYAML's YAML 1.1 behaviour as the definition of "loads as a string". A YAML 1.2
  loader would accept some outputs that this verifier rejects; the instruction names the loader to avoid
  that ambiguity.
- The time estimate is not measured with human solvers.

## Layout

```
task.toml                    Harbor config (separate verifier, artifacts, no network), version 2.0.0
instruction.md               what the agent sees
environment/
  Dockerfile                 python:3.12-slim (pinned digest) + pinned tmux, pyyaml, jsonschema, pytest, asciinema
  requirements.txt
  legacy/                    40 service files (34 from the template, 6 hand-written) + 21 shared fragments
  docs/                      legacy-format.md, key-catalog.md, yaml-format.md
  schema/                    service-config.schema.json
generator/
  generate.py                writes legacy/, the snapshot, the manifest and coverage.json
  coverage.json              trap -> services
  test_doc_examples.py       both implementations against the documented examples
solution/
  solve.sh, migrate.py       reference solution
tests/
  test.sh, run_pytest.py, breakdown.py, verdict.py, sandbox.py   shared harness (byte copies)
  verifier_files.txt         files test.sh copies into the fresh run folder
  test_migration.py          the checks
  reference_resolver.py      hidden reference resolver
  legacy_snapshot.tar.gz     pristine legacy tree
  legacy_manifest.json       sha256 per legacy file
  service-config.schema.json verifier copy of the schema
proofs/
  decoys/*.sh, cheats/*.sh   must each score 0
  results.json, REPORT.md    written by vpk prove (evidence/prove/ holds the raw trial files)
  leakscan-*.json/.md        written by vpk leakscan; leakscan-allow.txt explains the one allowed copy
  task-fingerprint.txt       scripts/fingerprint.py: ties the proof to the task files it ran against
  model-runs.json            model trials (see "Model runs")
  sample-trajectories/       one secret-scanned 2.0.0 trial (trajectory.json.gz, checks, verifier output)
dev/check_offline.sh         offline checks (no Docker): regeneration, doc examples, solution vs resolver
```

## License

MIT, copyright Indian-boult. All data is synthetic.
