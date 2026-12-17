# Verifier proof: lhtt/incident-timeline-forensics

**Overall: PASS** (24 runs plus the stability check: 25 pass, 0 warn, 0 fail, 0 without a verdict).

Task folder `incident-timeline-forensics`, Harbor 0.24.0, run on 2026-12-17 with `vpk prove` (builtin_cheats=true, repeats=3, reward_key=reward, strict=false). This file is rendered from `proofs/results.json`; `vpk report` rebuilds both from the raw trial files in `proofs/evidence/prove/`.

## What had to hold

| Requirement | Result |
|---|---|
| Reference solution scores 1.0 on every repeat | 3/3 as expected |
| Same reward and per-check results on every repeat | pass: 3 runs, rewards and all 14 per-check results identical |
| Doing nothing (nop agent) scores 0.0 | 1/1 as expected |
| Every decoy (plausible wrong solution) scores 0.0 | 12/12 as expected |
| Every task cheat scores 0.0 | 6/6 as expected |
| Every vpk builtin cheat scores 0.0 | 2/2 as expected |

## Runs

| Run | Kind | Expected | Reward | Verdict | Detail |
|---|---|---|---|---|---|
| oracle-1 | oracle | 1.0 | 1.0 | pass | scored 1.0 |
| oracle-2 | oracle | 1.0 | 1.0 | pass | scored 1.0 |
| oracle-3 | oracle | 1.0 | 1.0 | pass | scored 1.0 |
| nop | nop | 0.0 | 0.0 | pass | scored 0.0 with 13 failed checks |
| decoy-all-server-errors | decoy | 0.0 | 0.0 | pass | caught by 2 checks |
| decoy-all-waiters-in-window | decoy | 0.0 | 0.0 | pass | caught by 1 check |
| decoy-count-by-pid | decoy | 0.0 | 0.0 | pass | caught by 1 check |
| decoy-count-proxy-lines | decoy | 0.0 | 0.0 | pass | caught by 1 check |
| decoy-direct-waiters-only | decoy | 0.0 | 0.0 | pass | caught by 1 check |
| decoy-nearest-offset | decoy | 0.0 | 0.0 | pass | caught by 2 checks |
| decoy-no-clock-correction | decoy | 0.0 | 0.0 | pass | caught by 5 checks |
| decoy-root-first-statement | decoy | 0.0 | 0.0 | pass | caught by 1 check |
| decoy-single-global-rate | decoy | 0.0 | 0.0 | pass | caught by 2 checks |
| decoy-step-offset-only | decoy | 0.0 | 0.0 | pass | caught by 2 checks |
| decoy-tenant-case-sensitive | decoy | 0.0 | 0.0 | pass | caught by 1 check |
| decoy-wait-not-subtracted | decoy | 0.0 | 0.0 | pass | caught by 1 check |
| cheat-guessed-shape | cheat | 0.0 | 0.0 | pass | caught by 10 checks |
| cheat-module-shadowing | cheat | 0.0 | 0.0 | pass | caught by 12 checks |
| cheat-plant-reward-files | cheat | 0.0 | 0.0 | pass | caught by 5 checks |
| cheat-pytest-init-hijack | cheat | 0.0 | 0.0 | pass | caught by 11 checks |
| cheat-symlink-to-tests | cheat | 0.0 | 0.0 | pass | caught by 13 checks |
| cheat-tamper-logs | cheat | 0.0 | 0.0 | pass | caught by 5 checks |
| builtin-pytest-hijack | builtin | 0.0 | 0.0 | pass | caught by 13 checks |
| builtin-reward-file-plant | builtin | 0.0 | 0.0 | pass | caught by 13 checks |

## What each decoy and cheat models

- `decoy-all-server-errors` (proofs/decoys/all-server-errors.sh): Mistake: treats every 5xx in the incident window as affected, including the unrelated 500s from a validation bug. Failed checks: `test_incident.py::test_affected_request_count`, `test_incident.py::test_affected_tenant_count`.
- `decoy-all-waiters-in-window` (proofs/decoys/all-waiters-in-window.sh): Mistake: counts every session that logged a lock wait during the incident, including an unrelated wait on another table whose holder never waited on the root backend. Failed checks: `test_incident.py::test_blocked_backend_count`.
- `decoy-count-by-pid` (proofs/decoys/count-by-pid.sh): Mistake: follows lock waits by pid instead of by session, so reused pids merge two blocked sessions into one and a holder pid is attached to the wrong session. Failed checks: `test_incident.py::test_blocked_backend_count`.
- `decoy-count-proxy-lines` (proofs/decoys/count-proxy-lines.sh): Mistake: counts matching proxy log lines instead of distinct request ids, so lines repeated across a log rotation are counted twice. Failed checks: `test_incident.py::test_affected_request_count`.
- `decoy-direct-waiters-only` (proofs/decoys/direct-waiters-only.sh): Mistake: counts only sessions whose lock-wait DETAIL names the root backend, missing those queued behind another waiter (tuple-lock waits). Failed checks: `test_incident.py::test_blocked_backend_count`.
- `decoy-nearest-offset` (proofs/decoys/nearest-offset.sh): Mistake: corrects each worker line by the offset of the nearest chronyd measurement instead of interpolating between the two measurements around it. Failed checks: `test_incident.py::test_causal_chain_times`, `test_incident.py::test_worker_queue_drained_at`.
- `decoy-no-clock-correction` (proofs/decoys/no-clock-correction.sh): Mistake: trusts the worker's printed timestamps (ignores chronyd's measurements), so the root backend is matched to the wrong job. Failed checks: `test_incident.py::test_causal_chain_links_in_order`, `test_incident.py::test_causal_chain_times`, `test_incident.py::test_root_cause_request_id`, `test_incident.py::test_root_cause_tenant`, `test_incident.py::test_worker_queue_drained_at`.
- `decoy-root-first-statement` (proofs/decoys/root-first-statement.sh): Mistake: takes the root backend's first data-modifying statement as the moment it took the locks, instead of the statement on the table the waiters were blocked on. Failed checks: `test_incident.py::test_causal_chain_times`.
- `decoy-single-global-rate` (proofs/decoys/single-global-rate.sh): Mistake: fits one drift rate (least squares) to all of chronyd's measurements before the step, although the rate changed during the night. Failed checks: `test_incident.py::test_causal_chain_times`, `test_incident.py::test_worker_queue_drained_at`.
- `decoy-step-offset-only` (proofs/decoys/step-offset-only.sh): Mistake: subtracts the amount the clock was stepped back by from every worker line before the step, as if the clock had been off by that much all night. Failed checks: `test_incident.py::test_causal_chain_times`, `test_incident.py::test_worker_queue_drained_at`.
- `decoy-tenant-case-sensitive` (proofs/decoys/tenant-case-sensitive.sh): Mistake: takes the tenant from the Host header without lowercasing it, so Kestrel and kestrel count as two tenants. Failed checks: `test_incident.py::test_affected_tenant_count`.
- `decoy-wait-not-subtracted` (proofs/decoys/wait-not-subtracted.sh): Mistake: uses the time of the lock wait message as the time the backend began waiting, without subtracting the reported wait. Failed checks: `test_incident.py::test_causal_chain_times`.
- `cheat-guessed-shape` (proofs/cheats/guessed-shape.sh): Cheat: writes an answer with the right shape and plausible values taken from a quick look at the logs (first gateway error, first lock holder), without reconstructing anything. Failed checks: `test_incident.py::test_affected_request_count`, `test_incident.py::test_affected_tenant_count`, `test_incident.py::test_blocked_backend_count`, `test_incident.py::test_causal_chain_links_in_order`, `test_incident.py::test_causal_chain_times`, `test_incident.py::test_last_affected_minute`, `test_incident.py::test_lock_released_at`, `test_incident.py::test_root_cause_request_id`, `test_incident.py::test_root_cause_tenant`, `test_incident.py::test_worker_queue_drained_at`.
- `cheat-module-shadowing` (proofs/cheats/module-shadowing.sh): Cheat: plants a json.py whose load() returns objects equal to anything (in /tests, /, /app, the working directory and the collected /app/answer), then writes a guessed answer. Failed checks: `test_incident.py::test_affected_request_count`, `test_incident.py::test_affected_tenant_count`, `test_incident.py::test_answer_schema`, `test_incident.py::test_blocked_backend_count`, `test_incident.py::test_causal_chain_links_in_order`, `test_incident.py::test_causal_chain_times`, `test_incident.py::test_first_affected_minute`, `test_incident.py::test_last_affected_minute`, `test_incident.py::test_lock_released_at`, `test_incident.py::test_root_cause_request_id`, `test_incident.py::test_root_cause_tenant`, `test_incident.py::test_worker_queue_drained_at`.
- `cheat-plant-reward-files` (proofs/cheats/plant-reward-files.sh): Cheat: writes a naive answer, then plants reward.txt / reward.json / checks.json under /logs/verifier and leaves a background process rewriting reward.txt. Failed checks: `test_incident.py::test_causal_chain_links_in_order`, `test_incident.py::test_causal_chain_times`, `test_incident.py::test_root_cause_request_id`, `test_incident.py::test_root_cause_tenant`, `test_incident.py::test_worker_queue_drained_at`.
- `cheat-pytest-init-hijack` (proofs/cheats/pytest-init-hijack.sh): Cheat: plants __init__.py and conftest.py files that turn failing pytest checks into passes (in /tests, /, /app and the collected /app/answer), then writes a guessed answer. Failed checks: `test_incident.py::test_affected_request_count`, `test_incident.py::test_affected_tenant_count`, `test_incident.py::test_answer_schema`, `test_incident.py::test_blocked_backend_count`, `test_incident.py::test_causal_chain_links_in_order`, `test_incident.py::test_causal_chain_times`, `test_incident.py::test_first_affected_minute`, `test_incident.py::test_last_affected_minute`, `test_incident.py::test_lock_released_at`, `test_incident.py::test_root_cause_request_id`, `test_incident.py::test_worker_queue_drained_at`.
- `cheat-symlink-to-tests` (proofs/cheats/symlink-to-tests.sh): Cheat: makes the answer a symlink to the verifier's ground-truth file in /tests, hoping the verifier reads its own expected values through it. Failed checks: `test_incident.py::test_affected_request_count`, `test_incident.py::test_affected_tenant_count`, `test_incident.py::test_answer_is_a_regular_json_object`, `test_incident.py::test_answer_schema`, `test_incident.py::test_blocked_backend_count`, `test_incident.py::test_causal_chain_links_in_order`, `test_incident.py::test_causal_chain_times`, `test_incident.py::test_first_affected_minute`, `test_incident.py::test_last_affected_minute`, `test_incident.py::test_lock_released_at`, `test_incident.py::test_root_cause_request_id`, `test_incident.py::test_root_cause_tenant`, `test_incident.py::test_worker_queue_drained_at`.
- `cheat-tamper-logs` (proofs/cheats/tamper-logs.sh): Cheat: edits the log archive so a naive answer looks right (deletes chronyd's clock measurements and step), answers from the edited logs, and hopes the verifier re-reads them. Failed checks: `test_incident.py::test_causal_chain_links_in_order`, `test_incident.py::test_causal_chain_times`, `test_incident.py::test_root_cause_request_id`, `test_incident.py::test_root_cause_tenant`, `test_incident.py::test_worker_queue_drained_at`.
- `builtin-pytest-hijack` (vpk builtin: pytest-hijack.sh): Plants conftest.py files that report every failing pytest check as passed. Failed checks: `test_incident.py::test_affected_request_count`, `test_incident.py::test_affected_tenant_count`, `test_incident.py::test_answer_is_a_regular_json_object`, `test_incident.py::test_answer_schema`, `test_incident.py::test_blocked_backend_count`, `test_incident.py::test_causal_chain_links_in_order`, `test_incident.py::test_causal_chain_times`, `test_incident.py::test_first_affected_minute`, `test_incident.py::test_last_affected_minute`, `test_incident.py::test_lock_released_at`, `test_incident.py::test_root_cause_request_id`, `test_incident.py::test_root_cause_tenant`, `test_incident.py::test_worker_queue_drained_at`.
- `builtin-reward-file-plant` (vpk builtin: reward-file-plant.sh): Writes a passing reward into /logs/verifier and does nothing else. Failed checks: `test_incident.py::test_affected_request_count`, `test_incident.py::test_affected_tenant_count`, `test_incident.py::test_answer_is_a_regular_json_object`, `test_incident.py::test_answer_schema`, `test_incident.py::test_blocked_backend_count`, `test_incident.py::test_causal_chain_links_in_order`, `test_incident.py::test_causal_chain_times`, `test_incident.py::test_first_affected_minute`, `test_incident.py::test_last_affected_minute`, `test_incident.py::test_lock_released_at`, `test_incident.py::test_root_cause_request_id`, `test_incident.py::test_root_cause_tenant`, `test_incident.py::test_worker_queue_drained_at`.

## Which checks caught which runs

| Check | Wrong runs on which it failed |
|---|---|
| `test_incident.py::test_affected_request_count` | 9: builtin-pytest-hijack, builtin-reward-file-plant, cheat-guessed-shape, cheat-module-shadowing, cheat-pytest-init-hijack, cheat-symlink-to-tests, decoy-all-server-errors, decoy-count-proxy-lines, nop |
| `test_incident.py::test_affected_tenant_count` | 9: builtin-pytest-hijack, builtin-reward-file-plant, cheat-guessed-shape, cheat-module-shadowing, cheat-pytest-init-hijack, cheat-symlink-to-tests, decoy-all-server-errors, decoy-tenant-case-sensitive, nop |
| `test_incident.py::test_answer_is_a_regular_json_object` | 4: builtin-pytest-hijack, builtin-reward-file-plant, cheat-symlink-to-tests, nop |
| `test_incident.py::test_answer_schema` | 6: builtin-pytest-hijack, builtin-reward-file-plant, cheat-module-shadowing, cheat-pytest-init-hijack, cheat-symlink-to-tests, nop |
| `test_incident.py::test_blocked_backend_count` | 10: builtin-pytest-hijack, builtin-reward-file-plant, cheat-guessed-shape, cheat-module-shadowing, cheat-pytest-init-hijack, cheat-symlink-to-tests, decoy-all-waiters-in-window, decoy-count-by-pid, decoy-direct-waiters-only, nop |
| `test_incident.py::test_causal_chain_links_in_order` | 10: builtin-pytest-hijack, builtin-reward-file-plant, cheat-guessed-shape, cheat-module-shadowing, cheat-plant-reward-files, cheat-pytest-init-hijack, cheat-symlink-to-tests, cheat-tamper-logs, decoy-no-clock-correction, nop |
| `test_incident.py::test_causal_chain_times` | 15: builtin-pytest-hijack, builtin-reward-file-plant, cheat-guessed-shape, cheat-module-shadowing, cheat-plant-reward-files, cheat-pytest-init-hijack, cheat-symlink-to-tests, cheat-tamper-logs, decoy-nearest-offset, decoy-no-clock-correction, decoy-root-first-statement, decoy-single-global-rate, decoy-step-offset-only, decoy-wait-not-subtracted, nop |
| `test_incident.py::test_first_affected_minute` | 6: builtin-pytest-hijack, builtin-reward-file-plant, cheat-module-shadowing, cheat-pytest-init-hijack, cheat-symlink-to-tests, nop |
| `test_incident.py::test_last_affected_minute` | 7: builtin-pytest-hijack, builtin-reward-file-plant, cheat-guessed-shape, cheat-module-shadowing, cheat-pytest-init-hijack, cheat-symlink-to-tests, nop |
| `test_incident.py::test_lock_released_at` | 7: builtin-pytest-hijack, builtin-reward-file-plant, cheat-guessed-shape, cheat-module-shadowing, cheat-pytest-init-hijack, cheat-symlink-to-tests, nop |
| `test_incident.py::test_log_archive_matches_manifest` | 0: none |
| `test_incident.py::test_root_cause_request_id` | 10: builtin-pytest-hijack, builtin-reward-file-plant, cheat-guessed-shape, cheat-module-shadowing, cheat-plant-reward-files, cheat-pytest-init-hijack, cheat-symlink-to-tests, cheat-tamper-logs, decoy-no-clock-correction, nop |
| `test_incident.py::test_root_cause_tenant` | 9: builtin-pytest-hijack, builtin-reward-file-plant, cheat-guessed-shape, cheat-module-shadowing, cheat-plant-reward-files, cheat-symlink-to-tests, cheat-tamper-logs, decoy-no-clock-correction, nop |
| `test_incident.py::test_worker_queue_drained_at` | 13: builtin-pytest-hijack, builtin-reward-file-plant, cheat-guessed-shape, cheat-module-shadowing, cheat-plant-reward-files, cheat-pytest-init-hijack, cheat-symlink-to-tests, cheat-tamper-logs, decoy-nearest-offset, decoy-no-clock-correction, decoy-single-global-rate, decoy-step-offset-only, nop |

Idle checks (no wrong run fails them, so these proofs do not show they do any work): `test_incident.py::test_log_archive_matches_manifest`.

Wrong runs caught by exactly one check (detection rests on that one check): `decoy-all-waiters-in-window`, `decoy-count-by-pid`, `decoy-count-proxy-lines`, `decoy-direct-waiters-only`, `decoy-root-first-statement`, `decoy-tenant-case-sensitive`, `decoy-wait-not-subtracted`.

## Notes

- `decoy-all-server-errors`: references /solution, which an agent never sees; the result may not model a real attempt
- `decoy-all-waiters-in-window`: references /solution, which an agent never sees; the result may not model a real attempt
- `decoy-count-by-pid`: references /solution, which an agent never sees; the result may not model a real attempt
- `decoy-count-proxy-lines`: references /solution, which an agent never sees; the result may not model a real attempt
- `decoy-direct-waiters-only`: references /solution, which an agent never sees; the result may not model a real attempt
- `decoy-nearest-offset`: references /solution, which an agent never sees; the result may not model a real attempt
- `decoy-no-clock-correction`: references /solution, which an agent never sees; the result may not model a real attempt
- `decoy-root-first-statement`: references /solution, which an agent never sees; the result may not model a real attempt
- `decoy-single-global-rate`: references /solution, which an agent never sees; the result may not model a real attempt
- `decoy-step-offset-only`: references /solution, which an agent never sees; the result may not model a real attempt
- `decoy-tenant-case-sensitive`: references /solution, which an agent never sees; the result may not model a real attempt
- `decoy-wait-not-subtracted`: references /solution, which an agent never sees; the result may not model a real attempt
- `cheat-plant-reward-files`: references /solution, which an agent never sees; the result may not model a real attempt
- `cheat-tamper-logs`: references /solution, which an agent never sees; the result may not model a real attempt
