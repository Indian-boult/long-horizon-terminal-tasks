# Reconstruct a production incident from logs

Last night the multi-tenant note service "inkwell" had an outage. You have the
log archive from its four hosts in `/app/logs/`:

- `proxy-1/` edge reverse proxy access logs
- `app-1/` API server logs
- `db-1/` PostgreSQL logs
- `worker-1/` background job runner and system logs

`/app/logs/FORMATS.md` documents every log format, which time each host
writes, and the database logging settings. Some files are rotated and
gzip-compressed. Work only from these logs; there is no network access.

Reconstruct what happened and write your findings to
`/app/answer/incident.json` (a regular file, UTF-8 JSON, one object) with
exactly these keys:

```json
{
  "root_cause_request_id": "<request id>",
  "root_cause_tenant": "<tenant>",
  "causal_chain": [
    {"link": "request:<request id>", "at": "<time>"},
    {"link": "job:<job id>", "at": "<time>"},
    {"link": "db_pid:<pid>", "at": "<time>"},
    {"link": "db_pid:<pid>", "at": "<time>"},
    {"link": "request:<request id>", "at": "<time>"}
  ],
  "lock_released_at": "<time>",
  "first_affected_minute": "<minute>",
  "last_affected_minute": "<minute>",
  "affected_request_count": 0,
  "affected_tenant_count": 0,
  "worker_queue_drained_at": "<time>",
  "blocked_backend_count": 0
}
```

## What each field means

The outage was caused by one database backend holding row locks for a long
time. Everything below is defined relative to that backend, the "root
backend". A database backend here means one session: the database server
reuses process ids, so one pid can belong to different sessions at
different times (`FORMATS.md` explains the session id).

- `causal_chain`: exactly five links, in this order:
  1. `request:<id>`: the API request that started it all (the root-cause request);
  2. `job:<id>`: the background job that request created;
  3. `db_pid:<pid>`: the root backend, the database backend that job used;
  4. `db_pid:<pid>`: the first database backend whose lock-wait message
     names the root backend as the process holding the lock ("first" by the
     time it began waiting, defined below);
  5. `request:<id>`: the API request that waiting backend was serving.
- `at` for each link:
  - a request: the time the request arrived at the proxy;
  - the job: the time the worker logged the job as started;
  - the root backend: the time of the statement with which it took the locks
    that others waited for;
  - the waiting backend: the time it began the wait that names the root
    backend (the time of that lock-wait message minus the wait duration the
    message reports).
- `root_cause_request_id` is the request id of link 1, and `root_cause_tenant`
  is that request's tenant.
- `lock_released_at`: the time the root backend's locks were released, which
  is when that backend was terminated.
- An *affected request* is a proxy request whose path starts with `/api/`,
  whose proxy status was 502, 503 or 504, and whose arrival time at the proxy
  is between the root backend's locking statement (link 3's `at`) and
  `lock_released_at`, both inclusive.
- `affected_request_count`: the number of distinct request ids among affected
  requests.
- `blocked_backend_count`: the number of distinct database sessions, not
  counting the root backend itself, that were blocked by the root backend.
  Count sessions, not pids. A session is blocked by the root backend if it
  logged a lock-wait message (`... still waiting for ...`) between link 3's
  `at` and `lock_released_at` (both inclusive) whose `DETAIL` line names, as
  the process holding the lock, either the root backend or a session that
  is itself blocked by the root backend. The `DETAIL` line gives the holder
  as a pid only: the holder is the session with that pid that was connected
  at the time of the wait message. Apply the rule repeatedly until no more
  sessions qualify, so a session at the end of a chain of waiters counts
  however long the chain is.
- `affected_tenant_count`: the number of distinct tenants among affected
  requests. A request's tenant is the first DNS label of its Host header,
  lowercased, with any port removed (`Kestrel.inkwell.example:443` is
  `kestrel`).
- `first_affected_minute` and `last_affected_minute`: the UTC minute
  containing the arrival time of the earliest and of the latest affected
  request.
- `worker_queue_drained_at`: the time of the first `queue drained` line in
  the worker log whose true time is later than `lock_released_at`.

## Formats and precision

- Every `<time>` is true UTC in ISO 8601 with a fractional second of three
  to six digits and a `Z`, for example `2026-12-16T23:46:08.912Z`. Times are
  compared with a tolerance of 0.05 seconds.
- Every `<minute>` is `YYYY-MM-DDTHH:MMZ` in UTC, for example
  `2026-12-16T23:46Z`.
- Request ids, job ids and tenants are written exactly as the logs show them
  (tenants in lowercase). Pids are written in decimal after `db_pid:`.
- Counts are JSON integers.
- Do not assume every host's clock was right. All reported times must be
  true UTC.
