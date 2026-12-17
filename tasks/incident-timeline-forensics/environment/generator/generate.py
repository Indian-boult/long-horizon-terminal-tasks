#!/usr/bin/env python3
"""Seeded generator for the incident-timeline-forensics log archive.

It runs in a throwaway Docker build stage; only out/logs/ is copied into the
task image, so neither this file nor the ground truth ever reaches the agent.
It also writes out/truth/ground_truth.json (every expected answer, plus the
facts behind it) and out/truth/log_manifest.json (sha256 of the decompressed
content of every log file). Copies of both live under tests/, and
dev/check_offline.sh confirms that a fresh run reproduces them exactly.

The world: a multi-tenant note-taking service with four hosts. A deploy at
22:31 UTC ships an export job that, inside one long transaction, updates the
usage counters of every team-plan tenant. At 23:45:58 a huge export for tenant
saltmarsh holds those row locks for 21 minutes. Team-plan writes time out on
the lock, a client retry storm exhausts the app's connection pool, and an
operator finally terminates the export's database backend. The worker host's
clock runs fast: chronyd cannot correct it but measures its error every 8 to
10 minutes, and the error grows at one rate until about 22:50 and at another
after that, until chronyd steps the clock back at 00:21.

Version 2 details: every worker job type runs the same generic counter
statement, so the locking SQL does not name the job; the root backend runs a
harmless job_runs update a few hundred ms before its locking statement; row
locks queue the way PostgreSQL queues them (the first waiter per row waits
for the holder's transaction, later ones for the tuple lock held by that
waiter), which gives the indirect waiters behind blocked cron rollups; and a
support session briefly blocks a billing session on another table inside the
incident window, unrelated to the root.

Version 3 details: the worker clock error changes linearly between chronyd
measurements, with two different rates, so only interpolating between the
two measurements around a line gives its true time. The database log prefix
carries the session id, and pids are reused: a quota-sync client connects
every 2 minutes with lock_timeout 10 s, so inside the incident window its
sessions time out and disconnect, two pairs of them share a pid, and the
support session reuses the pid of an earlier blocked quota-sync session.

All internal times are integer milliseconds since the Unix epoch (true UTC),
so output is identical on every platform running the same Python version.
"""

import argparse
import gzip
import hashlib
import heapq
import json
import random
import re
import shutil
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

SEED = 41216
HERE = Path(__file__).resolve().parent


def T(y, mo, d, h, mi, s=0, ms=0):
    return int(datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc).timestamp()) * 1000 + ms


# ---------------------------------------------------------------- timeline
LOG_START = T(2026, 12, 16, 21, 30)
LOG_END = T(2026, 12, 17, 1, 0)
DEPLOY_DOWN = T(2026, 12, 16, 22, 31, 10, 4)
DEPLOY_UP = T(2026, 12, 16, 22, 31, 31, 512)
R_START = T(2026, 12, 16, 23, 45, 58, 312)     # root request at the proxy
STEP_AT = T(2026, 12, 17, 0, 21, 20, 517)      # chronyd steps the worker clock back
RELEASE = T(2026, 12, 17, 0, 7, 12, 418)       # root backend terminated
STORM_FROM = T(2026, 12, 16, 23, 55, 10)
STORM_TO = T(2026, 12, 16, 23, 56, 22)
OPERATOR_IN = T(2026, 12, 17, 0, 6, 31, 204)
OPERATOR_OUT = T(2026, 12, 17, 0, 9, 2, 77)
PROXY_ROTATIONS = [T(2026, 12, 16, 22, 40), T(2026, 12, 16, 23, 55, 40), T(2026, 12, 17, 0, 40)]
APP_ROTATIONS = [T(2026, 12, 16, 23, 0), T(2026, 12, 17, 0, 15)]
POSTMASTER_START = T(2026, 12, 9, 4, 12, 55, 310)

# ---------------------------------------------------------------- worker clock
# chronyd on worker-1 has no selectable source, so it cannot correct the
# clock, but it measures the clock's error ("+" = ahead) at irregular 8 to 10
# minute intervals. The error changes linearly between two measurements; the
# rate is RATE1 up to the first measurement at or after KNOT_AFTER and RATE2
# from there to the step, after which the clock is right.
CLOCK_SEED = SEED + 38
FIRST_OFFSET = 12314             # ms ahead at the first measurement
RATE1 = 0.0016                   # ms of error gained per true ms
RATE2 = 0.0041
KNOT_AFTER = T(2026, 12, 16, 22, 50)


def chrony_measurements():
    rng = random.Random(CLOCK_SEED)
    ts = [LOG_START + 97]
    while True:
        nxt = ts[-1] + rng.randint(480000, 600000)
        if nxt > STEP_AT - 240000:
            break
        ts.append(nxt)
    ts.append(STEP_AT)
    knot = next(t for t in ts if t >= KNOT_AFTER)
    offsets = [round(FIRST_OFFSET + RATE1 * (min(t, knot) - ts[0]) + RATE2 * max(0, t - knot)) for t in ts]
    return list(zip(ts, offsets)), knot


MEAS, KNOT = chrony_measurements()     # [(true ms, offset ms)], last one at STEP_AT
STEP_OFFSET = MEAS[-1][1]


def clock_offset(t):
    """worker-1's clock error at true time t, in ms (0 after the step)."""
    if t > STEP_AT:
        return 0
    assert t >= MEAS[0][0], "worker line before the first chronyd measurement"
    for (a, oa), (b, ob) in zip(MEAS, MEAS[1:]):
        if a <= t <= b:
            return oa + (ob - oa) * (t - a) / (b - a)
    raise AssertionError(t)


def printed(t):
    """The time worker-1 prints for an event at true time t."""
    return t + round(clock_offset(t))


def local_to_true(local):
    """The first true time at which worker-1's clock reads `local`."""
    assert not (STEP_AT < local <= STEP_AT + STEP_OFFSET), "schedule inside the repeated interval after the step"
    if local > STEP_AT + STEP_OFFSET:
        return local
    lo, hi = MEAS[0][0], STEP_AT
    assert printed(lo) <= local
    while lo < hi:
        mid = (lo + hi) // 2
        if printed(mid) >= local:
            hi = mid
        else:
            lo = mid + 1
    return lo


WORKER_ROTATE = local_to_true(T(2026, 12, 17, 0, 0))   # cron rotates the log at local midnight

# Pinned jobs. E is the root export; F and G exist to make naive (uncorrected)
# matching of worker connections to database backends land on the wrong job:
# G's printed "db connected" time is 10 ms after E's true connection, and F's
# true connection is 6 ms before E's printed one.
E_ENQ = R_START + 20
E_START = R_START + 446
C_E = E_START + 212              # worker-side "db connected", true time
E_FIRST = C_E + 31               # the root's first, harmless statement (job_runs)
T_LOCK = C_E + 412               # the UPDATE that takes the team-row locks
C_G = local_to_true(C_E + 3)
G_START = C_G - 231
G_REQ = G_START - 517
C_F = printed(C_E) + 3
F_START = C_F - 266
F_REQ = F_START - 402
F_DURATION = 593210

# quota-sync: a client on another host that connects every 2 minutes, updates
# the team-plan counters with lock_timeout 10 s, and exits on any error.
QUOTA_FIRST = T(2026, 12, 16, 21, 31, 9, 644)
QUOTA_EVERY = 120000
QUOTA_TIMEOUT = 10000
QUOTA_STMT = "UPDATE note_counters SET quota_checked_at = now() WHERE tenant_id = ANY($1)"

RATE = 1.15                      # background API requests per second
LOCK_TIMEOUT = 15000
POOL_TIMEOUT = 5000
PROXY_TIMEOUT = 30000
N_THREADS = 32
N_POOL = 20
WORKER_SLOTS = 3

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

# Every worker job type runs this same statement (with its own tenant list as
# the parameter), so the root backend's locking SQL does not name the job.
TOUCH = "UPDATE note_counters SET last_job_at = now() WHERE tenant_id = ANY($1)"
ROLLUP_STMT = "UPDATE note_counters SET edits_7d = edits_7d + pending_7d, pending_7d = 0 WHERE tenant_id = ANY($1)"
REL_NOTE_COUNTERS = 16533
DB_OID = 16384


def _dt(ms, offset_min=0):
    return EPOCH + timedelta(milliseconds=ms + offset_min * 60000)


def fmt_proxy(ms):
    d = _dt(ms, 330)
    return f"{d.day:02d}/{MONTHS[d.month - 1]}/{d.year}:{d.hour:02d}:{d.minute:02d}:{d.second:02d}.{ms % 1000:03d} +0530"


def fmt_app(ms):
    d = _dt(ms)
    return f"{d.year}-{d.month:02d}-{d.day:02d}T{d.hour:02d}:{d.minute:02d}:{d.second:02d}.{ms % 1000:03d}Z"


def fmt_db(ms):
    d = _dt(ms, -300)
    return f"{d.year}-{d.month:02d}-{d.day:02d} {d.hour:02d}:{d.minute:02d}:{d.second:02d}.{ms % 1000:03d} EST"


def fmt_worker(ms):
    d = _dt(ms)
    return f"{MONTHS[d.month - 1]} {d.day:>2} {d.hour:02d}:{d.minute:02d}:{d.second:02d}.{ms % 1000:03d}"


def iso(ms):
    return fmt_app(ms)


def minute(ms):
    d = _dt(ms)
    return f"{d.year}-{d.month:02d}-{d.day:02d}T{d.hour:02d}:{d.minute:02d}Z"


def secs(ms):
    return f"{ms // 1000}.{ms % 1000:03d}"


def session_time(ms):
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    return f"{h}:{m:02d}:{rem // 1000:02d}.{rem % 1000:03d}"


class Seq:
    def __init__(self):
        self.n = 0

    def __call__(self):
        self.n += 1
        return self.n


# ---------------------------------------------------------------- world
def make_tenants(rng):
    prefix = ["salt", "blue", "red", "gold", "silver", "stone", "river", "north", "south", "west",
              "high", "low", "ash", "elm", "oak", "pine", "fern", "moss", "reed", "wild"]
    suffix = ["marsh", "fen", "brook", "ridge", "field", "wood", "haven", "mere", "dale", "ford",
              "gate", "holm", "stead", "combe"]
    combos = [p + s for p in prefix for s in suffix if p + s not in ("saltmarsh", "bluefen")]
    rng.shuffle(combos)
    names = combos[:116] + ["saltmarsh", "bluefen", "oxbow", "kestrel"]
    rng.shuffle(names)
    order = [n for n in names if n not in ("saltmarsh", "kestrel")]
    order.insert(0, "saltmarsh")
    order.insert(2, "kestrel")
    weights = {n: 1.0 / (i + 3) ** 1.1 for i, n in enumerate(order)}
    team = {n for n in names if rng.random() < 0.38}
    team |= {"saltmarsh", "kestrel"}
    team -= {"bluefen", "oxbow"}
    ips = {}
    for n in names:
        k = rng.randint(1, 4)
        ips[n] = [f"{rng.choice(['198.51.100', '203.0.113', '192.0.2'])}.{rng.randint(2, 250)}" for _ in range(k)]
    return names, weights, team, ips


UAS = [
    b"inkwell-desktop/4.2.1 (Windows NT 10.0; Win64; x64)",
    b"inkwell-desktop/4.2.1 (Macintosh; Intel Mac OS X 14_6)",
    b"inkwell-ios/7.9.0 (iPhone15,2; iOS 18.1)",
    b"inkwell-android/7.8.3 (Pixel 8; Android 15)",
    b"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    b"Mozilla/5.0 (Macintosh; Intel Mac OS X 14_6) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15",
    b"inkwell-cli/1.4.0 python-requests/2.32.3",
]
BAD_UA = b"Mozilla/5.0 (Linux; Android 13; SM-A136U) Navegaci\xf3n/2.1 \xff\xfe"
WORDS = ["agenda", "budget", "recipe", "roadmap", "travel", "draft", "meeting", "ideas", "garden", "reading"]
KIND_WEIGHTS = [("list", 34), ("get", 24), ("put", 17), ("post", 5), ("events", 11), ("attach", 4), ("search", 5)]


def host_for(rng, tenant):
    x = rng.random()
    if x < 0.85:
        return f"{tenant}.inkwell.example"
    if x < 0.93:
        return f"{tenant}.inkwell.example:443"
    if x < 0.97:
        return f"{tenant.capitalize()}.inkwell.example"
    return f"{tenant.upper()}.INKWELL.EXAMPLE"


def new_request(rng, seq, start, tenant, kind, ips):
    r = {"seq": seq(), "start": start, "tenant": tenant, "kind": kind,
         "rid": f"{rng.getrandbits(64):016x}",
         "ip": rng.choice(ips[tenant]) if tenant else "192.0.2.66",
         "ua": BAD_UA if rng.random() < 0.002 else rng.choice(UAS),
         "host": host_for(rng, tenant) if tenant else "203.0.113.10",
         "note": rng.randint(10000, 99999),
         "svc": rng.randint(4, 60), "s1": rng.randint(2, 9), "s2": rng.randint(3, 12),
         "us1": rng.randint(30, 950), "us2": rng.randint(0, 999), "jit": rng.randint(1, 3),
         "bytes": rng.randint(180, 24000), "valerr": False}
    word = rng.choice(WORDS)
    paths = {
        "list": f"/api/v1/notes?limit=50&cursor={rng.getrandbits(32):08x}" if rng.random() < 0.6 else "/api/v1/notes?limit=50",
        "get": f"/api/v1/notes/{r['note']}",
        "put": f"/api/v1/notes/{r['note']}",
        "post": "/api/v1/notes",
        "events": f"/api/v1/events?since={(start // 1000) - rng.randint(5, 300)}",
        "attach": f"/api/v1/notes/{r['note']}/attachments",
        "search": f"/api/v1/search?q={word}",
        "export": "/api/v1/exports",
        "reindex": "/api/v1/admin/reindex",
        "health": "/healthz",
    }
    methods = {"list": "GET", "get": "GET", "put": "PUT", "post": "POST", "events": "GET",
               "attach": "POST", "search": "GET", "export": "POST", "reindex": "POST", "health": "GET"}
    if kind == "scanner":
        r["method"], r["path"] = "GET", rng.choice(["/wp-login.php", "/.env", "/admin.php", "/.git/config",
                                                     "/phpmyadmin/", "/api/v1/../../etc/passwd", "/xmlrpc.php"])
    else:
        r["method"], r["path"] = methods[kind], paths[kind]
    if kind == "health":
        r.update(rid="-", ip="10.0.0.2", ua=b"lb-healthcheck/1.0", host="10.0.1.10")
    return r


def build_requests(rng, seq, tenants, weights, team, ips):
    names = list(weights)
    w = [weights[n] for n in names]
    kinds = [k for k, _ in KIND_WEIGHTS]
    kw = [x for _, x in KIND_WEIGHTS]
    forbidden = [C_E, C_F, C_G, local_to_true(C_G), printed(C_F)]
    reqs = []
    t = LOG_START + rng.randint(0, 900)
    while t < LOG_END - 60000:
        tenant = rng.choices(names, w)[0]
        kind = rng.choices(kinds, kw)[0]
        r = new_request(rng, seq, t, tenant, kind, ips)
        # Keep ordinary thumbnail jobs well away from the pinned worker
        # connections so the job<->backend matching has exactly one answer.
        if kind == "attach" and any(p - 6000 <= t <= p + 2000 for p in forbidden):
            r = new_request(rng, seq, t, tenant, "get", ips)
        reqs.append(r)
        t += max(1, int(rng.expovariate(RATE) * 1000))
    # load balancer health checks
    t = LOG_START + 1234
    while t < LOG_END - 30000:
        reqs.append(new_request(rng, seq, t, None, "health", ips))
        t += 5000
    # a vulnerability scanner sweep
    t = T(2026, 12, 16, 22, 12, 30)
    for _ in range(25):
        reqs.append(new_request(rng, seq, t, None, "scanner", ips))
        t += rng.randint(300, 900)
    # the client retry storm (team tenant kestrel)
    t = STORM_FROM
    while t < STORM_TO:
        reqs.append(new_request(rng, seq, t, "kestrel", "put", ips))
        t += max(1, int(rng.expovariate(4.5) * 1000))
    # exports: two before the deploy, two small ones after it, then the root one
    exporters = rng.sample(sorted(n for n in names if n not in ("saltmarsh", "bluefen", "oxbow", "kestrel")), 4)
    for when, tenant, dur in [(T(2026, 12, 16, 21, 52, 14, 87), exporters[0], 9100),
                              (T(2026, 12, 16, 22, 14, 40, 512), exporters[1], 7300),
                              (T(2026, 12, 16, 22, 56, 31, 640), exporters[2], 4150),
                              (T(2026, 12, 16, 23, 24, 7, 233), exporters[3], 6320)]:
        r = new_request(rng, seq, when, tenant, "export", ips)
        r["job_duration"] = dur
        reqs.append(r)
        if when > DEPLOY_UP:
            # A team-plan write shortly after each post-deploy export, so the
            # database log shows short, harmless lock waits on those exports
            # before the incident (separate generator so nothing else shifts).
            extra = random.Random(SEED + 11 + len(reqs))
            reqs.append(new_request(extra, seq, when + 1800 + extra.randint(0, 400),
                                    extra.choice(sorted(team - {"saltmarsh"})), "put", ips))
    root = new_request(rng, seq, R_START, "saltmarsh", "export", ips)
    root.update(host="saltmarsh.inkwell.example", root=True)
    reqs.append(root)
    reqs.append(dict(new_request(rng, seq, G_REQ, "oxbow", "attach", ips), pinned="G"))
    reqs.append(dict(new_request(rng, seq, F_REQ, "bluefen", "reindex", ips), pinned="F"))
    reqs.sort(key=lambda r: (r["start"], r["seq"]))
    # validation errors: four inside the incident window, six outside
    puts = [r for r in reqs if r["kind"] == "put" and r["tenant"] not in team and not r.get("pinned")]
    inside = [r for r in puts if T_LOCK + 60000 < r["start"] < STORM_FROM - 30000]
    outside = [r for r in puts if r["start"] < DEPLOY_DOWN - 60000 or r["start"] > RELEASE + 60000]
    for r in rng.sample(inside, 4) + rng.sample(outside, 6):
        r["valerr"] = True
        r["title_len"] = rng.randint(513, 900)
    return reqs


# ---------------------------------------------------------------- row locks
class LockTable:
    """PostgreSQL row-lock queuing on note_counters rows (one row per tenant).

    A holder (an export transaction) has locked every team-plan row during
    [start, end). A backend that wants a locked row first takes the row's
    tuple lock and then waits for the holder's transaction (ShareLock on
    transaction). Later arrivals for the same row queue for the tuple lock
    (ExclusiveLock on tuple), behind whoever holds it. lock_timeout applies to
    each lock acquisition separately. When a holder ends, its transaction
    waiters acquire in turn; each acquirer then owns the row until it commits,
    and the next one in the row's queue waits for it.

    Requests are fed in order of their statement time `e`; each request's
    whole outcome is decided when it arrives (FIFO makes that possible).
    """

    def __init__(self, holders):
        self.holders = holders
        self.chains = {}
        self.ranks = {}
        self.records = []

    def holder_at(self, t):
        for h in self.holders:
            if h["start"] <= t < h["end"]:
                return h
        return None

    def request(self, row, e, key, timeout, hold, **info):
        chain = self.chains.setdefault(row, [])
        prevg = next((x for x in reversed(chain) if x["g"] is not None), None)
        free = max(e, prevg["xid_end"]) if prevg else e
        rec = dict(row=row, e=e, key=key, timeout=timeout, hold=hold, owner=None, **info)
        if timeout is not None and free - e > timeout:
            rec.update(g=None, xid_end=None, outcome="timeout", acquire=None, commit=None)
        else:
            g = free
            h = self.holder_at(g)
            if h is not None:
                rank = self.ranks.get(h["key"], 0)
                acq, owner = h["end"] + 2 + 3 * rank, ("holder", h["key"])
            elif prevg is not None and prevg["commit"] is not None and prevg["commit"] > g:
                acq, owner = prevg["commit"] + 1, ("record", prevg["key"])
            else:
                acq, owner = g, None
            rec.update(g=g, owner=owner)
            if owner is not None and timeout is not None and acq - g > timeout:
                rec.update(xid_end=g + timeout, outcome="timeout", acquire=None, commit=None)
            else:
                if owner is not None and owner[0] == "holder":
                    self.ranks[h["key"]] = rank + 1
                rec.update(xid_end=acq, outcome="acquired", acquire=acq, commit=acq + hold)
        chain.append(rec)
        self.records.append(rec)
        return rec


# ---------------------------------------------------------------- app + db
class World:
    def __init__(self):
        self.seq = Seq()
        self.proxy = []      # (write_time, seq, bytes)
        self.app = []        # (time, seq, [lines])
        self.db = []         # (time, seq, key, userdb, level, template)
        self.worker = []     # (true_time, seq, text)
        self.wait_msgs = []  # every logged lock wait: time, waiter, holder
        self.conn_times = {}  # backend key -> connection authorized time

    def db_ev(self, t, key, userdb, level, msg):
        self.db.append((t, self.seq(), key, userdb, level, msg))

    def app_ev(self, t, lines):
        self.app.append((t, self.seq(), lines))

    def worker_ev(self, t, text):
        self.worker.append((t, self.seq(), text))


def simulate_app(reqs, holders, worker_reqs, rng_seed, team):
    """Run every request through threads, the pool and the row locks.

    holders: list of dicts {key, xid, start, end} for transactions that lock
    every team-plan counter row. worker_reqs: the worker's own requests for
    counter rows (from the previous worker simulation) plus the quota-sync
    requests, merged into the same lock queues in statement-time order. Returns (world, enqueued jobs, lock
    table); each request dict gets an "outcome" entry.
    """
    rng = random.Random(rng_seed)
    w = World()
    locks = LockTable(holders)
    pending_worker = deque(sorted(worker_reqs, key=lambda x: (x["e"], x["key"])))

    def flush_worker(upto):
        while pending_worker and pending_worker[0]["e"] <= upto:
            q = pending_worker.popleft()
            locks.request(q["row"], q["e"], q["key"], q.get("timeout"), q["hold"],
                          userdb=q.get("userdb", "worker@inkwell"), stmt=q["stmt"], us1=q["us1"], us2=q["us2"], rid=None)

    threads = [LOG_START] * N_THREADS
    pool = [LOG_START] * N_POOL
    pool_keys = [f"pre:{i}" for i in range(N_POOL)]
    web_pids = [2211, 2213]
    reset = False
    jobs = []
    last_e = LOG_START
    for r in reqs:
        a = r["start"]
        r.pop("outcome", None)
        if DEPLOY_DOWN <= a < DEPLOY_UP:
            r["outcome"] = dict(status=502, end=a + r["jit"], ust=None, bytes=150)
            continue
        if a >= DEPLOY_UP and not reset:
            threads = [DEPLOY_UP] * N_THREADS
            pool = [DEPLOY_UP] * N_POOL
            pool_keys = [f"post:{i}" for i in range(N_POOL)]
            web_pids = [3305, 3307]
            reset = True
        recv = a + 1
        ti = min(range(N_THREADS), key=lambda i: (threads[i], i))
        t0 = max(recv, threads[ti])
        wpid = web_pids[ti // 16]
        tag = f"web[{wpid}] rid={r['rid']} tenant={r['tenant']}" if r["tenant"] else f"web[{wpid}] rid={r['rid']}"
        line = f"{r['method']} {r['path']}"
        if t0 > a + PROXY_TIMEOUT:
            r["outcome"] = dict(status=504, end=a + PROXY_TIMEOUT + r["jit"], ust=None, bytes=167)
            if r["kind"] != "health":
                w.app_ev(t0, [f"{fmt_app(t0)} WARN  {tag} dropped {line}: client connection closed before processing"])
            threads[ti] = t0 + 1
            continue
        if r["kind"] == "scanner":
            done = t0 + 2
            w.app_ev(done, [f"{fmt_app(done)} INFO  {tag} {line} -> 404 in {done - t0}ms"])
            threads[ti] = done
            r["outcome"] = dict(status=404, end=done + 1, ust=done - a, bytes=153)
            continue
        if r["valerr"]:
            done = t0 + 8 + r["s1"]
            tb = [f"{fmt_app(done - 1)} ERROR {tag} unhandled exception in {line}",
                  "Traceback (most recent call last):",
                  '  File "/srv/inkwell/api/handlers/notes.py", line 214, in update_note',
                  "    payload = NoteUpdate.parse(request.body)",
                  '  File "/srv/inkwell/api/schema.py", line 88, in parse',
                  '    raise ValueError(f"title too long: {len(title)} > 512")',
                  f"ValueError: title too long: {r['title_len']} > 512"]
            w.app_ev(done - 1, tb)
            w.app_ev(done, [f"{fmt_app(done)} INFO  {tag} {line} -> 500 in {done - t0}ms"])
            threads[ti] = done
            r["outcome"] = dict(status=500, end=done + 1, ust=done - a, bytes=96)
            continue
        ci = min(range(N_POOL), key=lambda i: (pool[i], i))
        ct = max(t0 + 1, pool[ci])
        if ct > t0 + POOL_TIMEOUT:
            done = t0 + POOL_TIMEOUT + r["jit"]
            if r["kind"] != "health":
                gone = " (client gone)" if done > a + PROXY_TIMEOUT else ""
                w.app_ev(done, [f"{fmt_app(done)} ERROR {tag} DB_POOL_TIMEOUT waited 5.0s for a database connection (pool size 20, in use 20)"])
                w.app_ev(done, [f"{fmt_app(done)} INFO  {tag} {line} -> 503 in {done - t0}ms{gone}"])
            threads[ti] = done
            if done > a + PROXY_TIMEOUT:
                r["outcome"] = dict(status=504, end=a + PROXY_TIMEOUT + r["jit"], ust=None, bytes=167)
            else:
                r["outcome"] = dict(status=503, end=done + 1, ust=done - a, bytes=118)
            continue
        key = pool_keys[ci]
        status, nbytes = 200, r["bytes"]
        kind = r["kind"]
        if kind in ("list", "get", "events", "search", "health"):
            db_done = ct + (2 if kind == "health" else r["svc"])
            done = db_done + 1
            if kind == "health":
                nbytes = 2
        elif kind in ("put", "post"):
            stmt1 = (f"/* rid={r['rid']} */ UPDATE notes SET body = $1, updated_at = now() WHERE id = {r['note']}"
                     if kind == "put" else
                     f"/* rid={r['rid']} */ INSERT INTO notes (tenant_id, title, body) VALUES ($1, $2, $3)")
            w.db_ev(ct + 1, key, "app@inkwell", "LOG", f"statement: {stmt1}")
            e = max(ct + 1 + r["s1"], last_e + 1)   # lock requests reach the table in time order
            last_e = e
            stmt2 = f"/* rid={r['rid']} */ UPDATE note_counters SET edits = edits + 1 WHERE tenant_id = '{r['tenant']}'"
            w.db_ev(e, key, "app@inkwell", "LOG", f"statement: {stmt2}")
            rec = None
            if r["tenant"] in team:
                flush_worker(e)
                rec = locks.request(r["tenant"], e, key, LOCK_TIMEOUT, 2, userdb="app@inkwell",
                                    stmt=stmt2, us1=r["us1"], us2=r["us2"], rid=r["rid"])
            if rec is not None and rec["outcome"] == "timeout":
                t_err = rec["xid_end"] if rec["g"] is not None else e + LOCK_TIMEOUT
                done = t_err + 2 + r["jit"]
                db_done = t_err + 1
                w.app_ev(done - 1, [f"{fmt_app(done - 1)} ERROR {tag} LOCK_TIMEOUT canceling statement due to lock timeout (note_counters)"])
                status, nbytes = 503, 121
            elif rec is not None:
                db_done = rec["acquire"] + 2
                done = db_done + r["s2"]
                if db_done - e >= 2000:
                    w.db_ev(db_done, key, "app@inkwell", "LOG",
                            f"duration: {db_done - e}.{r['us2']:03d} ms  statement: {stmt2}")
            else:
                db_done = e + 2
                done = db_done + r["s2"]
            nbytes = r["bytes"] % 900 + 80
            if status == 200 and kind == "post":
                status = 201
        elif kind == "attach":
            stmt = f"/* rid={r['rid']} */ INSERT INTO attachments (note_id, name, size) VALUES ($1, $2, $3)"
            w.db_ev(ct + 1, key, "app@inkwell", "LOG", f"statement: {stmt}")
            enq = ct + 1 + r["s1"]
            job = dict(id=f"job-{rng.getrandbits(40):010x}", type="thumbnail", tenant=r["tenant"], rid=r["rid"],
                       enq=enq, dur=rng.randint(400, 1800), pinned=r.get("pinned"))
            jobs.append(job)
            w.app_ev(enq, [f"{fmt_app(enq)} INFO  {tag} enqueued job={job['id']} type=thumbnail"])
            db_done = enq + 3
            done = db_done + r["s2"]
            status, nbytes = 201, 212
        elif kind in ("export", "reindex"):
            w.app_ev(ct + 2, [f"{fmt_app(ct + 2)} INFO  {tag} {kind} requested" + (" format=markdown" if kind == "export" else " scope=tenant")])
            enq = ct + (18 if kind == "export" else 11)
            if kind == "export":
                jtype, dur = "export", r.get("job_duration", 0)
                pinned = "E" if r.get("root") else None
            else:
                jtype, dur, pinned = "reindex", F_DURATION, r.get("pinned")
            job = dict(id=f"job-{rng.getrandbits(40):010x}", type=jtype, tenant=r["tenant"], rid=r["rid"],
                       enq=enq, dur=dur, pinned=pinned)
            jobs.append(job)
            w.app_ev(enq, [f"{fmt_app(enq)} INFO  {tag} enqueued job={job['id']} type={jtype}"])
            db_done = enq + 2
            done = db_done + 14
            status, nbytes = 202, 64
        else:
            raise AssertionError(kind)
        pool[ci] = db_done
        threads[ti] = done
        gone = done > a + PROXY_TIMEOUT
        if kind != "health":
            suffix = " (client gone)" if gone else ""
            w.app_ev(done, [f"{fmt_app(done)} INFO  {tag} {line} -> {status} in {done - t0}ms{suffix}"])
        if gone:
            r["outcome"] = dict(status=504, end=a + PROXY_TIMEOUT + r["jit"], ust=None, bytes=167)
        else:
            r["outcome"] = dict(status=status, end=done + 1, ust=done - a, bytes=nbytes)
    flush_worker(LOG_END * 2)
    return w, jobs, locks


def render_proxy(w, reqs):
    for r in reqs:
        o = r["outcome"]
        ust = "-" if o["ust"] is None else secs(o["ust"])
        rt = secs(o["end"] - r["start"])
        line = (f"{r['ip']} - - [{fmt_proxy(r['start'])}] \"{r['method']} {r['path']} HTTP/1.1\" "
                f"{o['status']} {o['bytes']} \"-\" \"").encode() + r["ua"] + (
                f"\" host={r['host']} rid={r['rid']} upstream=10.0.2.11:8080 ust={ust} rt={rt}").encode()
        w.proxy.append((o["end"], r["seq"], line))


# ---------------------------------------------------------------- worker
def scheduled_jobs(rng):
    jobs = []
    t = T(2026, 12, 16, 21, 45)
    while t < LOG_END:
        n = rng.randint(24, 34)
        tt = local_to_true(t)
        batch = [dict(id=f"job-{rng.getrandbits(40):010x}", type="digest", tenant=None, rid=None, enq=tt + 5 + i,
                      dur=rng.randint(600, 2500), pinned=None) for i in range(n)]
        jobs.append(dict(batch_marker=True, enq=tt + 3, n=n))
        jobs += batch
        t += 15 * 60000
    t = T(2026, 12, 16, 21, 35)
    while t < LOG_END:
        jobs.append(dict(id=f"job-{rng.getrandbits(40):010x}", type="rollup", tenant=None, rid=None,
                         enq=local_to_true(t) + 1, dur=rng.randint(300, 600), pinned=None))
        t += 5 * 60000
    return jobs


def simulate_worker(w, app_jobs, sched, rng_seed, team_list, team, acquires, rollup_row):
    """Three job slots, FIFO queue, pinned jobs E/F/G start at fixed times.

    acquires: job key -> time its counter-row request was granted, from the
    previous app simulation (missing keys are granted at once).
    """
    rng = random.Random(rng_seed)
    pinned_start = {"E": E_START, "F": F_START, "G": G_START}
    jobs = sorted(app_jobs + sched, key=lambda j: (j["enq"], j.get("id", "")))
    heap = []
    hs = Seq()
    for j in jobs:
        if j.get("batch_marker"):
            heapq.heappush(heap, (j["enq"], 1, hs(), "batch", j))
        elif j.get("pinned"):
            assert j["enq"] <= pinned_start[j["pinned"]], j
            heapq.heappush(heap, (pinned_start[j["pinned"]], 1, hs(), "pinned", j))
        elif j["type"] == "rollup":
            heapq.heappush(heap, (j["enq"], 1, hs(), "cron", j))
        else:
            heapq.heappush(heap, (j["enq"], 1, hs(), "arr", j))
    t = LOG_START + 517
    while t < LOG_END:
        heapq.heappush(heap, (t, 2, hs(), "beat", None))
        t += 60000
    slots = [None] * WORKER_SLOTS
    queue = deque()
    peak = 0
    max_wait = 0
    holders = []
    worker_reqs = []
    started = []
    xid = [86200]   # earlier transactions than the root export's 88123
    run_id = [50210]

    def counter_request(key, row, e, hold):
        q = dict(key=key, row=row, e=e, hold=hold, stmt=TOUCH, us1=rng.randint(30, 950), us2=rng.randint(0, 999))
        worker_reqs.append(q)
        return acquires.get(key, e)

    def start(job, s, slot):
        if slot is not None:
            slots[slot] = job
        job["start"] = s
        job["slot"] = slot
        key = f"job:{job['pinned']}" if job.get("pinned") in ("E", "F", "G") else f"job:{job['id']}"
        job["key"] = key
        if job.get("pinned") == "E":
            conn = C_E
        elif job.get("pinned") == "F":
            conn = C_F
        elif job.get("pinned") == "G":
            conn = C_G
        else:
            conn = s + rng.randint(150, 400)
        lead = {"E": 7, "F": 9, "G": 8}.get(job.get("pinned"), rng.randint(4, 12))
        auth = conn - lead
        port = rng.randint(40000, 60999)
        job["conn"], job["auth"], job["port"] = conn, auth, port
        w.conn_times[key] = auth
        extra = f" tenant={job['tenant']}" if job["tenant"] else ""
        if slot is None:   # counter rollups run from cron, outside the job slots
            w.worker_ev(s, f"rollup[{job['cron_pid']}]: starting counter rollup for team-plan tenants")
            w.worker_ev(conn, f"rollup[{job['cron_pid']}]: db connected")
        else:
            w.worker_ev(s, f"jobrunner[812]: job={job['id']} type={job['type']}{extra} state=started slot={slot}")
            w.worker_ev(conn, f"jobrunner[812]: job={job['id']} db connected")
        w.db_ev(auth - rng.randint(1, 3), key, "[unknown]@[unknown]", "LOG",
                f"connection received: host=10.0.3.7 port={port}")
        w.db_ev(auth, key, "worker@inkwell", "LOG",
                "connection authorized: user=worker database=inkwell application_name=worker-1")
        typ = job["type"]
        finish_stmt = slot is not None
        if finish_stmt:
            run_id[0] += 1
            rid_sql = run_id[0]
            w.db_ev(conn + 31, key, "worker@inkwell", "LOG",
                    f"statement: UPDATE job_runs SET state = 'running', started_at = now() WHERE id = {rid_sql}")
        if typ == "thumbnail":
            end0 = conn + job["dur"]
            w.db_ev(conn + 60, key, "worker@inkwell", "LOG",
                    f"statement: UPDATE attachments SET thumb_state = 'done', thumb_size = {rng.randint(2000, 90000)} WHERE note_id = {rng.randint(10000, 99999)}")
            te = end0 - 20
            w.db_ev(te, key, "worker@inkwell", "LOG", f"statement: {TOUCH}")
            acq = counter_request(key, job["tenant"], te, 20) if job["tenant"] in team else te
            if acq - te >= 2000:
                w.db_ev(acq + 1, key, "worker@inkwell", "LOG", f"duration: {acq + 1 - te}.{rng.randint(0, 999):03d} ms  statement: {TOUCH}")
            end = acq + 20
            outcome = "done"
        elif typ == "digest":
            end = conn + job["dur"]
            w.db_ev(conn + 63, key, "worker@inkwell", "LOG",
                    f"statement: INSERT INTO digests (tenant_id, period, sent_at) VALUES ('{rng.choice(team_list)}', 'daily', now())")
            outcome = "done"
        elif typ == "rollup":
            te = conn + 31 + rng.randint(120, 300)
            w.db_ev(te, key, "worker@inkwell", "LOG", f"statement: {TOUCH}")
            acq = counter_request(key, rollup_row, te, 60)   # commits 60 ms after it gets the rows
            if acq - te >= 2000:
                w.db_ev(acq + 1, key, "worker@inkwell", "LOG", f"duration: {acq + 1 - te}.{rng.randint(0, 999):03d} ms  statement: {TOUCH}")
            w.db_ev(acq + 3, key, "worker@inkwell", "LOG", f"statement: {ROLLUP_STMT}")
            end = acq + job["dur"]
            outcome = "done"
        elif typ == "export":
            pin = job.get("pinned")
            if job["start"] < DEPLOY_UP:
                end = conn + job["dur"]
                w.db_ev(end - 40, key, "worker@inkwell", "LOG", f"statement: {TOUCH}")
                outcome = "done"
            else:
                e = conn + 412
                if pin == "E":
                    assert e == T_LOCK and conn + 31 == E_FIRST
                    end = RELEASE + 4
                    outcome = "failed"
                    finish_stmt = False
                    holders.append(dict(key=key, xid=88123, start=e, end=RELEASE))
                else:
                    end = conn + job["dur"]
                    outcome = "done"
                    xid[0] += rng.randint(400, 900)
                    holders.append(dict(key=key, xid=xid[0], start=e, end=end - 2))
                w.db_ev(e, key, "worker@inkwell", "LOG", f"statement: {TOUCH}")
            if outcome == "done":
                w.db_ev(end - 15, key, "worker@inkwell", "LOG",
                        f"statement: INSERT INTO export_files (tenant_id, path, bytes) VALUES ('{job['tenant']}', 's3://inkwell-exports/{job['id']}.zip', {rng.randint(10**5, 10**7)})")
        elif typ == "reindex":
            end = conn + F_DURATION
            w.db_ev(conn + 400, key, "worker@inkwell", "LOG", f"statement: {TOUCH}")
            w.db_ev(end - 9, key, "worker@inkwell", "LOG",
                    f"duration: {end - 9 - conn - 420}.{rng.randint(0, 999):03d} ms  statement: SELECT id, title, body FROM notes WHERE tenant_id = '{job['tenant']}' ORDER BY id")
            outcome = "done"
        else:
            raise AssertionError(typ)
        if finish_stmt:
            w.db_ev(end - 6, key, "worker@inkwell", "LOG",
                    f"statement: UPDATE job_runs SET state = 'done', finished_at = now() WHERE id = {rid_sql}")
        if job["type"] in ("export", "reindex"):
            total = {"export": 48211 if job.get("pinned") == "E" else rng.randint(200, 3000), "reindex": 61377}[job["type"]]
            t_p = s + 60000
            while t_p < end - 1000:
                done_n = min(total - 1, int(total * (t_p - s) / max(1, (end - s) if job.get("pinned") != "E" else 1800000)))
                w.worker_ev(t_p, f"jobrunner[812]: job={job['id']} progress {done_n}/{total} {'notes' if job['type'] == 'export' else 'documents'}")
                t_p += 60000
        job["end"] = end
        job["outcome"] = outcome
        heapq.heappush(heap, (end, 0, hs(), "done", job))
        started.append(job)

    def fill(now):
        nonlocal peak, max_wait
        while queue and None in slots:
            job = queue.popleft()
            start(job, now, slots.index(None))
            max_wait = max(max_wait, now - job["enq"])
            if not queue and peak >= 5:
                w.worker_ev(now + 1, f"jobrunner[812]: queue drained: {peak} jobs were pending at peak, oldest waited {max_wait // 1000}.{(max_wait % 1000) // 100}s")
                peak = 0
                max_wait = 0

    while heap:
        now, _, _, kind, job = heapq.heappop(heap)
        if kind == "done" and job["slot"] is None:
            dur = job["end"] - job["start"]
            w.worker_ev(now, f"rollup[{job['cron_pid']}]: done in {secs(dur)}s")
            w.db_ev(now + 2, job["key"], "worker@inkwell", "LOG",
                    f"disconnection: session time: {session_time(now + 2 - job['auth'])} user=worker database=inkwell host=10.0.3.7 port={job['port']}")
        elif kind == "done":
            slot = job["slot"]
            slots[slot] = None
            dur = job["end"] - job["start"]
            if job["outcome"] == "failed":
                w.worker_ev(now, f"jobrunner[812]: job={job['id']} state=failed error=\"terminating connection due to administrator command\" duration={secs(dur)}s")
            else:
                w.worker_ev(now, f"jobrunner[812]: job={job['id']} state=done duration={secs(dur)}s")
            if job["outcome"] == "failed":
                w.db_ev(RELEASE, job["key"], "worker@inkwell", "FATAL", "terminating connection due to administrator command")
                w.db_ev(RELEASE + 1, job["key"], "worker@inkwell", "LOG",
                        f"disconnection: session time: {session_time(RELEASE + 1 - job['auth'])} user=worker database=inkwell host=10.0.3.7 port={job['port']}")
            else:
                w.db_ev(now + 2, job["key"], "worker@inkwell", "LOG",
                        f"disconnection: session time: {session_time(now + 2 - job['auth'])} user=worker database=inkwell host=10.0.3.7 port={job['port']}")
            fill(now)
        elif kind == "pinned":
            assert None in slots, f"no free slot for pinned job {job['pinned']}"
            start(job, now, slots.index(None))
        elif kind == "cron":
            job["cron_pid"] = 24100 + 7 * len(started)
            w.worker_ev(now - 1, f"CRON[{job['cron_pid'] - 1}]: (inkwell) CMD (/srv/inkwell/bin/rollup-counters)")
            start(job, now, None)
        elif kind == "arr":
            queue.append(job)
            if len(queue) > peak:
                peak = len(queue)
            fill(now)
        elif kind == "batch":
            w.worker_ev(now, f"jobrunner[812]: scheduler enqueued {job['n']} jobs type=digest")
        elif kind == "beat":
            busy = sum(1 for s in slots if s is not None)
            w.worker_ev(now, f"jobrunner[812]: heartbeat slots_busy={busy} pending={len(queue)}")
    return started, holders, worker_reqs


# ---------------------------------------------------------------- quota-sync
def quota_requests(rollup_row):
    """One session every 2 minutes; its UPDATE meets the rollup row first."""
    rng = random.Random(SEED + 41)
    out = []
    t = QUOTA_FIRST
    k = 0
    while t < LOG_END - 60000:
        s = t + rng.randint(0, 1500)
        out.append(dict(key=f"quota:{k}", row=rollup_row, conn=s, e=s + rng.randint(18, 40), hold=35,
                        stmt=QUOTA_STMT, us1=rng.randint(30, 950), us2=rng.randint(0, 999),
                        timeout=QUOTA_TIMEOUT, userdb="quota@inkwell", port=rng.randint(40000, 60999)))
        t += QUOTA_EVERY
        k += 1
    return out


def render_quota(w, locks, quota):
    """Connection, statement and disconnection lines of every quota-sync session
    (the lock-wait lines and the lock-timeout ERROR come from render_lock_waits)."""
    recs = {r["key"]: r for r in locks.records if r["key"].startswith("quota:")}
    for q in quota:
        k, s, e = q["key"], q["conn"], q["e"]
        rec = recs[k]
        w.conn_times[k] = s
        w.db_ev(s - 3, k, "[unknown]@[unknown]", "LOG", f"connection received: host=10.0.7.12 port={q['port']}")
        w.db_ev(s, k, "quota@inkwell", "LOG",
                "connection authorized: user=quota database=inkwell application_name=quota-sync")
        w.db_ev(e, k, "quota@inkwell", "LOG", f"statement: {QUOTA_STMT}")
        if rec["outcome"] == "timeout":
            end = (rec["xid_end"] if rec["g"] is not None else e + rec["timeout"]) + 3
        else:
            if rec["acquire"] - e >= 2000:
                w.db_ev(rec["acquire"] + 1, k, "quota@inkwell", "LOG",
                        f"duration: {rec['acquire'] + 1 - e}.{q['us2']:03d} ms  statement: {QUOTA_STMT}")
            end = rec["commit"] + 4
        w.db_ev(end, k, "quota@inkwell", "LOG",
                f"disconnection: session time: {session_time(end - s)} user=quota database=inkwell host=10.0.7.12 port={q['port']}")


# ---------------------------------------------------------------- lock waits
def render_lock_waits(w, locks, holders, ctid):
    """Write PostgreSQL's log_lock_waits lines for every wait over 1 s."""
    by_key = {h["key"]: h for h in holders}
    recs = locks.records
    msgs = []

    def tup(rec):
        p, n = ctid[rec["row"]]
        if not (T_LOCK - 60000 <= rec["e"] <= RELEASE + 60000):
            p, n = p + 1, (n * 7) % 90 + 1   # outside the incident the row versions have moved on
        return f"({p},{n})"

    for rec in recs:
        k, ud, stmt = rec["key"], rec["userdb"], rec["stmt"]
        chain = locks.chains[rec["row"]]
        t = tup(rec)
        tuple_end = rec["g"] if rec["g"] is not None else rec["e"] + rec["timeout"]
        if tuple_end - rec["e"] > 1000:
            m = rec["e"] + 1000
            holder = [x for x in chain if x["g"] is not None and x["g"] <= m < x["xid_end"]]
            assert len(holder) == 1, ("tuple holder", k, fmt_app(m))
            holder = holder[0]
            queue = [x for x in chain if x["e"] <= m and (
                (x["g"] is None and x["e"] + x["timeout"] > m) or (x["g"] is not None and x["g"] > m))]
            lock = f"ExclusiveLock on tuple {t} of relation {REL_NOTE_COUNTERS} of database {DB_OID}"
            w.db_ev(m, k, ud, "LOG", f"process §{k}§ still waiting for {lock} after 1000.{rec['us1']:03d} ms")
            w.db_ev(m, k, ud, "DETAIL", f"Process holding the lock: §{holder['key']}§. Wait queue: "
                    + ", ".join(f"§{q['key']}§" for q in queue) + ".")
            w.db_ev(m, k, ud, "STATEMENT", stmt)
            msgs.append(dict(t=m, waiter=k, holder=holder["key"], lock="tuple", start=rec["e"], rid=rec["rid"]))
            if rec["g"] is None:
                w.db_ev(tuple_end, k, ud, "ERROR", "canceling statement due to lock timeout")
            else:
                w.db_ev(tuple_end, k, ud, "LOG",
                        f"process §{k}§ acquired {lock} after {tuple_end - rec['e']}.{rec['us2']:03d} ms")
            w.db_ev(tuple_end, k, ud, "STATEMENT", stmt)
        if rec["g"] is not None and rec["owner"] is not None and rec["xid_end"] - rec["g"] > 1000:
            assert rec["owner"][0] == "holder", ("logged wait behind an ordinary row owner", k, fmt_app(rec["g"]))
            h = by_key[rec["owner"][1]]
            m = rec["g"] + 1000
            queue = sorted((x for x in recs if x["owner"] == rec["owner"] and x["g"] <= m < x["xid_end"]),
                           key=lambda x: (x["g"], x["e"]))
            lock = f"ShareLock on transaction {h['xid']}"
            ctx = f'while updating tuple {t} in relation "note_counters"'
            w.db_ev(m, k, ud, "LOG", f"process §{k}§ still waiting for {lock} after 1000.{(rec['us1'] * 7 + 13) % 1000:03d} ms")
            w.db_ev(m, k, ud, "DETAIL", f"Process holding the lock: §{h['key']}§. Wait queue: "
                    + ", ".join(f"§{q['key']}§" for q in queue) + ".")
            w.db_ev(m, k, ud, "CONTEXT", ctx)
            w.db_ev(m, k, ud, "STATEMENT", stmt)
            msgs.append(dict(t=m, waiter=k, holder=h["key"], lock="transaction", start=rec["g"], rid=rec["rid"]))
            end = rec["xid_end"]
            if rec["outcome"] == "timeout":
                w.db_ev(end, k, ud, "ERROR", "canceling statement due to lock timeout")
            else:
                w.db_ev(end, k, ud, "LOG", f"process §{k}§ acquired {lock} after {end - rec['g']}.{rec['us2']:03d} ms")
            w.db_ev(end, k, ud, "CONTEXT", ctx)
            w.db_ev(end, k, ud, "STATEMENT", stmt)
    return msgs


def add_unrelated_wait(w, tenant):
    """A support engineer's open transaction on `tenants` blocks a billing job
    for a few seconds inside the incident window. Nothing links it to the
    root backend."""
    s_in, s_upd, s_commit, s_out = (T(2026, 12, 17, 0, 0, 41, 516), T(2026, 12, 17, 0, 1, 2, 118),
                                    T(2026, 12, 17, 0, 1, 11, 640), T(2026, 12, 17, 0, 2, 30, 93))
    w.conn_times["support"] = s_in
    w.db_ev(s_in - 2, "support", "[unknown]@[unknown]", "LOG", "connection received: host=10.0.9.17 port=51877")
    w.db_ev(s_in, "support", "support@inkwell", "LOG",
            "connection authorized: user=support database=inkwell application_name=psql")
    w.db_ev(s_upd, "support", "support@inkwell", "LOG",
            f"statement: UPDATE tenants SET plan = 'team', plan_changed_at = now() WHERE id = '{tenant}'")
    w.db_ev(s_out, "support", "support@inkwell", "LOG",
            f"disconnection: session time: {session_time(s_out - s_in)} user=support database=inkwell host=10.0.9.17 port=51877")
    b_in, b_upd, b_out = T(2026, 12, 17, 0, 1, 3, 902), T(2026, 12, 17, 0, 1, 4, 377), T(2026, 12, 17, 0, 1, 14, 211)
    w.conn_times["billing"] = b_in
    w.db_ev(b_in - 3, "billing", "[unknown]@[unknown]", "LOG", "connection received: host=10.0.6.3 port=44120")
    w.db_ev(b_in, "billing", "billing@inkwell", "LOG",
            "connection authorized: user=billing database=inkwell application_name=billing-sync")
    stmt = f"UPDATE tenants SET billed_through = '2026-12-16' WHERE id = '{tenant}'"
    w.db_ev(b_upd, "billing", "billing@inkwell", "LOG", f"statement: {stmt}")
    m = b_upd + 1000
    ctx = 'while updating tuple (3,22) in relation "tenants"'
    w.db_ev(m, "billing", "billing@inkwell", "LOG", "process §billing§ still waiting for ShareLock on transaction 88407 after 1000.274 ms")
    w.db_ev(m, "billing", "billing@inkwell", "DETAIL", "Process holding the lock: §support§. Wait queue: §billing§.")
    w.db_ev(m, "billing", "billing@inkwell", "CONTEXT", ctx)
    w.db_ev(m, "billing", "billing@inkwell", "STATEMENT", stmt)
    got = s_commit + 1
    w.db_ev(got, "billing", "billing@inkwell", "LOG",
            f"process §billing§ acquired ShareLock on transaction 88407 after {got - b_upd}.618 ms")
    w.db_ev(got, "billing", "billing@inkwell", "CONTEXT", ctx)
    w.db_ev(got, "billing", "billing@inkwell", "STATEMENT", stmt)
    w.db_ev(got + 2, "billing", "billing@inkwell", "LOG", f"duration: {got + 2 - b_upd}.902 ms  statement: {stmt}")
    w.db_ev(b_out, "billing", "billing@inkwell", "LOG",
            f"disconnection: session time: {session_time(b_out - b_in)} user=billing database=inkwell host=10.0.6.3 port=44120")
    w.wait_msgs.append(dict(t=m, waiter="billing", holder="support", lock="transaction", start=b_upd, rid=None))


# ---------------------------------------------------------------- assembly
def generate(out: Path):
    rng = random.Random(SEED)
    seq = Seq()
    tenants, weights, team, ips = make_tenants(rng)
    team_list = sorted(team)
    reqs = build_requests(rng, seq, tenants, weights, team, ips)
    sched = scheduled_jobs(random.Random(SEED + 7))

    # note_counters tuple positions of each tenant's row while the incident
    # holds them (the rollup's scan meets the lowest team row first)
    crng = random.Random(SEED + 21)
    order = sorted(tenants)
    crng.shuffle(order)
    ctid = {n: (i // 90, i % 90 + 1) for i, n in enumerate(order)}
    rollup_row = min(team, key=lambda n: ctid[n])

    quota = quota_requests(rollup_row)
    holders, worker_reqs = [], []
    for _ in range(40):
        world, app_jobs, locks = simulate_app(reqs, holders, worker_reqs + quota, SEED + 1, team)
        acquires = {x["key"]: x["acquire"] for x in locks.records if x["timeout"] is None}
        started, new_holders, new_reqs = simulate_worker(world, [dict(j) for j in app_jobs], [dict(j) for j in sched],
                                                         SEED + 2, team_list, team, acquires, rollup_row)
        if new_holders == holders and new_reqs == worker_reqs:
            break
        holders, worker_reqs = new_holders, new_reqs
    else:
        raise AssertionError("app/worker simulation did not converge")
    w = world
    render_proxy(w, reqs)
    render_quota(w, locks, quota)

    # Database background noise, deploy, analytics, operator.
    rng2 = random.Random(SEED + 3)
    pre_start = {}   # the old pool connected before the archive begins
    for i in range(N_POOL):
        h, m, sec, ms = rng2.randint(3, 9), rng2.randint(10, 59), rng2.randint(10, 59), rng2.randint(100, 999)
        t = DEPLOY_DOWN + 40 + i * 3
        pre_start[f"pre:{i}"] = t - (((h * 60 + m) * 60 + sec) * 1000 + ms)
        w.db_ev(t, f"pre:{i}", "app@inkwell", "LOG",
                f"disconnection: session time: {h}:{m:02d}:{sec:02d}.{ms:03d} user=app database=inkwell host=10.0.2.11 port={rng2.randint(40000, 60999)}")
    for i in range(N_POOL):
        t = DEPLOY_UP - 380 + i * 6
        w.conn_times[f"post:{i}"] = t
        w.db_ev(t - 2, f"post:{i}", "[unknown]@[unknown]", "LOG",
                f"connection received: host=10.0.2.11 port={rng2.randint(40000, 60999)}")
        w.db_ev(t, f"post:{i}", "app@inkwell", "LOG",
                "connection authorized: user=app database=inkwell application_name=app-1")
    w.app_ev(DEPLOY_DOWN, [f"{fmt_app(DEPLOY_DOWN)} INFO  web[2211] received SIGTERM, shutting down"])
    w.app_ev(DEPLOY_DOWN + 2, [f"{fmt_app(DEPLOY_DOWN + 2)} INFO  web[2213] received SIGTERM, shutting down"])
    w.app_ev(DEPLOY_UP - 1900, [f"{fmt_app(DEPLOY_UP - 1900)} INFO  boot: starting inkwell-api 3.18.0 (build 7c41e2a)"])
    w.app_ev(DEPLOY_UP - 1200, [f"{fmt_app(DEPLOY_UP - 1200)} INFO  boot: booting worker with pid 3305"])
    w.app_ev(DEPLOY_UP - 1150, [f"{fmt_app(DEPLOY_UP - 1150)} INFO  boot: booting worker with pid 3307"])
    w.app_ev(DEPLOY_UP - 250, [f"{fmt_app(DEPLOY_UP - 250)} INFO  db pool ready: 20 connections"])
    # analytics query (slow, harmless)
    a_auth = T(2026, 12, 16, 23, 19, 21, 950)
    w.conn_times["ana"] = a_auth
    w.db_ev(a_auth - 2, "ana", "[unknown]@[unknown]", "LOG", "connection received: host=10.0.5.20 port=53110")
    w.db_ev(a_auth, "ana", "analytics@inkwell", "LOG", "connection authorized: user=analytics database=inkwell application_name=metabase")
    a_end = a_auth + 48211 + 340
    w.db_ev(a_end, "ana", "analytics@inkwell", "LOG",
            "duration: 48211.907 ms  statement: SELECT tenant_id, date_trunc('day', created_at) AS day, count(*) FROM notes GROUP BY 1, 2 ORDER BY 1, 2")
    w.db_ev(a_end + 905, "ana", "analytics@inkwell", "LOG",
            f"disconnection: session time: {session_time(a_end + 905 - a_auth)} user=analytics database=inkwell host=10.0.5.20 port=53110")
    # operator session
    w.conn_times["op"] = OPERATOR_IN
    w.db_ev(OPERATOR_IN - 3, "op", "[unknown]@[unknown]", "LOG", "connection received: host=10.0.9.4 port=50022")
    w.db_ev(OPERATOR_IN, "op", "postgres@inkwell", "LOG", "connection authorized: user=postgres database=inkwell application_name=psql")
    w.db_ev(OPERATOR_OUT, "op", "postgres@inkwell", "LOG",
            f"disconnection: session time: {session_time(OPERATOR_OUT - OPERATOR_IN)} user=postgres database=inkwell host=10.0.9.4 port=50022")
    # checkpointer and autovacuum
    t = T(2026, 12, 16, 21, 30, 0, 12)
    while t < LOG_END:
        w.db_ev(t, "ckpt", None, "LOG", "checkpoint starting: time")
        dur = rng2.randint(26000, 31000)
        w.db_ev(t + dur, "ckpt", None, "LOG",
                f"checkpoint complete: wrote {rng2.randint(400, 2600)} buffers ({rng2.randint(2, 15)}.{rng2.randint(0, 9)}%); 0 WAL file(s) added, 0 removed, {rng2.randint(0, 2)} recycled; write={dur // 1000 - 1}.{rng2.randint(100, 999)} s, sync=0.{rng2.randint(1, 9):03d} s, total={dur // 1000}.{rng2.randint(100, 999)} s")
        t += 300000
    t = T(2026, 12, 16, 21, 41, 17, 300)
    k = 0
    while t < LOG_END:
        key = f"av:{k}"
        w.conn_times[key] = t
        table = rng2.choice(["notes", "note_counters", "attachments", "digests"])
        w.db_ev(t + rng2.randint(400, 3000), key, None, "LOG",
                f"automatic vacuum of table \"inkwell.public.{table}\": index scans: 1, pages: 0 removed, {rng2.randint(800, 9000)} remain, tuples: {rng2.randint(100, 4000)} removed, {rng2.randint(20000, 900000)} remain")
        t += rng2.randint(14, 22) * 60000 + rng2.randint(0, 59999)
        k += 1

    # Lock wait messages, rendered from the lock table (wait queues need
    # every request, so this runs after the simulation).
    w.wait_msgs = render_lock_waits(w, locks, holders, ctid)
    add_unrelated_wait(w, sorted(set(tenants) - team - {'oxbow', 'bluefen'})[5])

    # Backend pids: increasing with connection time; the old pool predates the log.
    pids = {f"pre:{i}": p for i, p in enumerate(sorted(rng2.sample(range(2851, 3000), N_POOL)))}
    pids["ckpt"] = 61
    nxt = 3101
    for key, _t in sorted(w.conn_times.items(), key=lambda kv: (kv[1], kv[0])):
        nxt += rng2.randint(1, 9)
        pids[key] = nxt

    # The OS reuses pids. Inside the incident window two pairs of consecutive
    # blocked quota-sync sessions share a pid, and the support session (the
    # holder of the unrelated billing wait) gets the pid of an earlier blocked
    # quota-sync session, so resolving a holder by pid without time goes wrong.
    blocked = blocked_keys(w.wait_msgs)
    bq = sorted((k for k in blocked if k.startswith("quota:")), key=lambda k: w.conn_times[k])
    assert len(bq) >= 6, bq
    reuse = [(bq[0], bq[1]), (bq[3], bq[4])]
    for a, b in reuse:
        pids[b] = pids[a]
    pids["support"] = pids[bq[2]]
    reuse.append((bq[2], "support"))

    # Session ids (%c): hex start time in seconds, a dot, hex pid.
    starts = dict(w.conn_times, **pre_start)
    starts["ckpt"] = POSTMASTER_START
    sids = {k: f"{(starts[k] - 5) // 1000:x}.{pids[k]:x}" for k in pids}

    truth = compute_truth(w, reqs, started, holders, pids, sids, locks, reuse)
    write_outputs(out, w, pids, sids, truth)
    return truth


def blocked_keys(msgs):
    """Sessions blocked by the root, directly or through chains of waiters."""
    in_win = [m for m in msgs if T_LOCK <= m["t"] <= RELEASE]
    blocked = set()
    while True:
        more = {m["waiter"] for m in in_win if (m["holder"] == "job:E" or m["holder"] in blocked)} - blocked - {"job:E"}
        if not more:
            return blocked
        blocked |= more


def clock_misses(t):
    """How far each way of reading worker-1's clock lands from true time t (ms).

    The reference reading interpolates the offset linearly, in printed time,
    between the two measurements around the line. The wrong readings: the
    nearest measurement's offset, one least-squares rate fitted to every
    measurement before the step, the offset reported at the step, a straight
    line from the first measurement to the step, and no correction at all.
    """
    L = printed(t)
    pts = [(mt + mo, mo) for mt, mo in MEAS]
    k = max(i for i, (pl, _o) in enumerate(pts) if pl <= L)
    k = min(k, len(pts) - 2)
    (l0, o0), (l1, o1) = pts[k], pts[k + 1]
    interp = L - (o0 + (o1 - o0) * (L - l0) / (l1 - l0))
    near = min(pts, key=lambda x: abs(x[0] - L))[1]
    n = len(pts)
    mx = sum(x for x, _ in pts) / n
    my = sum(y for _, y in pts) / n
    slope = sum((x - mx) * (y - my) for x, y in pts) / sum((x - mx) ** 2 for x, _ in pts)
    glob = my + slope * (L - mx)
    chord = pts[0][1] + (pts[-1][1] - pts[0][1]) * (L - pts[0][0]) / (pts[-1][0] - pts[0][0])
    return {
        "interpolated": round(abs(interp - t)),
        "nearest_offset": abs(L - near - t),
        "single_global_rate": round(abs(L - glob - t)),
        "step_offset": abs(L - STEP_OFFSET - t),
        "first_to_step_line": round(abs(L - chord - t)),
        "no_correction": abs(L - t),
        "nearest_measurement_s": round(min(abs(x - L) for x, _ in pts) / 1000, 1),
    }


def compute_truth(w, reqs, started, holders, pids, sids, locks, reuse):
    by_pin = {j["pinned"]: j for j in started if j.get("pinned")}
    E, F, G = by_pin["E"], by_pin["F"], by_pin["G"]
    root = next(r for r in reqs if r.get("root"))
    assert E["rid"] == root["rid"] and E["start"] == E_START and E["conn"] == C_E

    # Uniqueness of the job <-> backend matching, with and without the clock correction.
    for j in started:
        for X in (E, F, G):
            if j is X:
                continue
            assert abs(j["conn"] - X["auth"]) > 1000, ("true-time collision", j["id"], X["id"])
            assert abs(printed(j["conn"]) - X["auth"]) > 1000 or (j is G and X is E) or (j is E and X is F), ("naive collision", j["id"], X["id"])
            assert abs(j["auth"] - printed(X["conn"])) > 1000 or (X is E and j is F) or (X is G and j is E), ("naive collision 2", j["id"], X["id"])
    assert abs(printed(G["conn"]) - E["auth"]) < 50 and abs(printed(E["conn"]) - F["auth"]) < 50

    msgs = w.wait_msgs
    on_root = [m for m in msgs if m["holder"] == "job:E"]
    first = min(on_root, key=lambda m: m["start"])
    assert first["waiter"].startswith("post:") and first["rid"], "first waiter on the root backend must be an app backend"
    assert sum(1 for m in on_root if m["start"] - first["start"] < 200) == 1, "first waiter must be clear"
    r2 = next(r for r in reqs if r["rid"] == first["rid"])
    assert r2["outcome"]["status"] in (502, 503, 504)

    # Sessions blocked by the root, directly or through chains of waiters.
    in_win = [m for m in msgs if T_LOCK <= m["t"] <= RELEASE]
    blocked = blocked_keys(msgs)
    direct = {m["waiter"] for m in in_win if m["holder"] == "job:E"}
    every = {m["waiter"] for m in in_win}
    assert direct < blocked < every, (len(direct), len(blocked), len(every))
    assert not any(RELEASE < m["t"] <= RELEASE + 600000 for m in msgs), "no lock waits right after the release"
    # The root's first statement must be far from its locking statement.
    assert T_LOCK - E_FIRST >= 300

    # Pid reuse: sessions sharing a pid never overlap; links 3 and 4 name
    # pids that belong to one session only; resolving holders by pid alone
    # (ignoring time) pulls in the billing session and merges reused pids.
    span = {}
    for (t, _s, key, *_rest) in w.db:
        lo, hi = span.get(key, (t, t))
        span[key] = (min(lo, t), max(hi, t))
    by_pid = {}
    for k, p in pids.items():
        by_pid.setdefault(p, []).append(k)
    shared = {p: ks for p, ks in by_pid.items() if len(ks) > 1}
    for p, ks in shared.items():
        iv = sorted(span[k] for k in ks)
        assert all(x[1] < y[0] for x, y in zip(iv, iv[1:])), ("overlapping sessions share a pid", p, ks)
    assert len(by_pid[pids["job:E"]]) == 1 and len(by_pid[pids[first["waiter"]]]) == 1
    assert len(set(sids.values())) == len(sids), "session ids must be unique"
    pid_win = [(pids[m["waiter"]], pids[m["holder"]]) for m in in_win]
    root_pid = pids["job:E"]
    by_pid_blocked = set()
    while True:
        more = {wp for wp, hp in pid_win if hp == root_pid or hp in by_pid_blocked} - by_pid_blocked - {root_pid}
        if not more:
            break
        by_pid_blocked |= more
    assert pids["billing"] in by_pid_blocked and "billing" not in blocked
    reused_blocked = [(a, b) for a, b in reuse if a in blocked and b in blocked]
    assert len(reused_blocked) == 2
    assert len(by_pid_blocked) != len(blocked), "count by pid must differ from the session count"

    affected = [r for r in reqs if r["path"].startswith("/api/") and r["outcome"]["status"] in (502, 503, 504)
                and T_LOCK <= r["start"] <= RELEASE]
    rids = {r["rid"] for r in affected}
    tenants = {r["tenant"] for r in affected}
    assert len(rids) == len(affected)
    # Nothing outside the window failed with a gateway status because of the incident,
    # and nothing inside it failed with one for another reason.
    for r in reqs:
        if r["outcome"]["status"] in (502, 503, 504) and r["path"].startswith("/api/"):
            inside = T_LOCK <= r["start"] <= RELEASE
            in_deploy = DEPLOY_DOWN <= r["start"] < DEPLOY_UP
            assert inside or in_deploy, ("unexplained gateway error", r["rid"], fmt_app(r["start"]))
            assert not (inside and in_deploy)
    starts = sorted(r["start"] for r in affected)

    drained = sorted(t for (t, _s, text) in w.worker if "queue drained" in text and t >= RELEASE)
    # Both graded worker times fall before the step, so both need the drift model.
    assert drained and drained[0] < STEP_AT

    # Drift: at least two rates; each wrong reading misses both graded worker
    # times by at least 0.3 s (the single global rate: at least one of them).
    rates = [(ob - oa) / (b - a) for (a, oa), (b, ob) in zip(MEAS, MEAS[1:])]
    assert max(rates) - min(rates) > 0.002, rates
    gaps = [b - a for (a, _), (b, _) in zip(MEAS[:-1], MEAS[1:-1])]
    assert all(480000 <= g <= 600000 for g in gaps) and len(set(gaps)) == len(gaps)
    miss_job, miss_drained = clock_misses(E_START), clock_misses(drained[0])
    for m in (miss_job, miss_drained):
        assert m["interpolated"] <= 2, m
        assert m["nearest_offset"] >= 300 and m["step_offset"] >= 300 and m["first_to_step_line"] >= 300, m
    assert max(miss_job["single_global_rate"], miss_drained["single_global_rate"]) >= 300
    assert min(miss_job["single_global_rate"], miss_drained["single_global_rate"]) > 50
    worker_lines = [t for (t, _s, _x) in w.worker if t < LOG_END]
    assert min(worker_lines) > MEAS[0][0], "every worker line comes after the first measurement"

    expected = {
        "root_cause_request_id": root["rid"],
        "root_cause_tenant": "saltmarsh",
        "causal_chain": [
            {"link": f"request:{root['rid']}", "at": iso(R_START)},
            {"link": f"job:{E['id']}", "at": iso(E["start"])},
            {"link": f"db_pid:{pids['job:E']}", "at": iso(T_LOCK)},
            {"link": f"db_pid:{pids[first['waiter']]}", "at": iso(first["start"])},
            {"link": f"request:{r2['rid']}", "at": iso(r2["start"])},
        ],
        "lock_released_at": iso(RELEASE),
        "first_affected_minute": minute(starts[0]),
        "last_affected_minute": minute(starts[-1]),
        "affected_request_count": len(rids),
        "affected_tenant_count": len(tenants),
        "worker_queue_drained_at": iso(drained[0]),
        "blocked_backend_count": len(blocked),
    }
    job_type = {j["key"]: j["type"] for j in started}

    def kind_of(k):
        return {"post": "app", "quota": "quota-sync"}.get(k.split(":")[0]) or job_type[k]

    statuses = {}
    for r in affected:
        statuses[str(r["outcome"]["status"])] = statuses.get(str(r["outcome"]["status"]), 0) + 1
    in_window = [r for r in reqs if T_LOCK <= r["start"] <= RELEASE]
    facts = {
        "seed": SEED,
        "worker_clock": {
            "measurements": len(MEAS),
            "first_offset_ms": MEAS[0][1],
            "rate_change_at": iso(KNOT),
            "rates_ms_per_s": [round(RATE1 * 1000, 3), round(RATE2 * 1000, 3)],
            "step_offset_ms": STEP_OFFSET,
            "stepped_at": iso(STEP_AT),
            "offset_at_job_start_ms": round(clock_offset(E_START)),
            "offset_at_queue_drained_ms": round(clock_offset(drained[0])),
        },
        "wrong_clock_readings_miss_ms": {"job_start": miss_job, "queue_drained": miss_drained},
        "root_job": E["id"], "root_backend_pid": pids["job:E"], "root_backend_session": sids["job:E"],
        "root_backend_connected_at": iso(E["auth"]),
        "decoy_job_naive_match": {"job": G["id"], "tenant": G["tenant"], "rid": G["rid"], "pid": pids["job:G"]},
        "decoy_job_f": {"job": F["id"], "tenant": F["tenant"], "pid": pids["job:F"]},
        "first_waiter_pid": pids[first["waiter"]], "first_waiter_rid": r2["rid"],
        "affected_by_status": statuses,
        "affected_tenants": sorted(tenants),
        "window_500s": sum(1 for r in in_window if r["outcome"]["status"] == 500),
        "window_healthz_5xx": sum(1 for r in in_window if r["kind"] == "health" and r["outcome"]["status"] >= 500),
        "deploy_502s": sum(1 for r in reqs if DEPLOY_DOWN <= r["start"] < DEPLOY_UP and r["path"].startswith("/api/")),
        "lock_wait_messages_naming_root": len(on_root),
        "blocked_sessions": sorted(sids[k] for k in blocked),
        "blocked_by_kind": {kind: sum(1 for k in blocked if kind_of(k) == kind) for kind in sorted({kind_of(k) for k in blocked})},
        "blocked_direct_by_kind": {kind: sum(1 for k in direct if kind_of(k) == kind) for kind in sorted({kind_of(k) for k in direct})},
        "blocked_direct_only_count": len(direct),
        "waiting_in_window_count": len(every),
        "count_by_pid": len(by_pid_blocked),
        "reused_pids": {str(pids[a]): [sids[a], sids[b]] for a, b in reuse},
        "root_first_statement_at": iso(E_FIRST),
        "requests_total": len(reqs),
    }
    return {"expected": expected, "facts": facts}


def write_outputs(out: Path, w, pids, sids, truth):
    logs = out / "logs"
    if out.exists():
        shutil.rmtree(out)
    for sub in ("proxy-1", "app-1", "db-1", "worker-1"):
        (logs / sub).mkdir(parents=True)
    files = {}

    # proxy: write order = response time; copytruncate artefacts at rotations
    proxy = [line for (_t, _s, line) in sorted(w.proxy, key=lambda x: (x[0], x[1])) if _t < LOG_END]
    times = [t for (t, _s, _l) in sorted(w.proxy, key=lambda x: (x[0], x[1])) if t < LOG_END]
    cuts = [0] + [next(i for i, t in enumerate(times) if t >= rot) for rot in PROXY_ROTATIONS] + [len(proxy)]
    chunks = [proxy[cuts[i]:cuts[i + 1]] for i in range(4)]
    names = ["access.log.3.gz", "access.log.2.gz", "access.log.1", "access.log"]
    contents = []
    for i, chunk in enumerate(chunks):
        body = list(chunk)
        if i >= 2:  # repeated tail of the previous file
            body = chunks[i - 1][-(7 - i):] + body
        data = b"\n".join(body) + b"\n"
        if i == 0:  # rotated mid-write: a partial copy of the next file's first line
            data += chunks[1][0][: len(chunks[1][0]) * 3 // 5]
        contents.append(data)
    for name, data in zip(names, contents):
        files[f"proxy-1/{name}"] = data

    # app
    app = sorted(w.app, key=lambda x: (x[0], x[1]))
    app = [x for x in app if x[0] < LOG_END]
    bounds = [LOG_START] + APP_ROTATIONS + [LOG_END + 1]
    for name, lo, hi in zip(["app.log.2.gz", "app.log.1.gz", "app.log"], bounds, bounds[1:]):
        text = "".join("\n".join(lines) + "\n" for (t, _s, lines) in app if lo <= t < hi)
        files[f"app-1/{name}"] = text.encode()

    # db: hourly files named by local (EST) hour
    pid_re = re.compile(r"§([^§]+)§")
    by_hour = {}
    for (t, _s, key, userdb, level, msg) in sorted(w.db, key=lambda x: (x[0], x[1])):
        if t >= LOG_END or t < LOG_START:
            continue
        msg = pid_re.sub(lambda m: str(pids[m.group(1)]), msg)
        prefix = f"{fmt_db(t)} [{pids[key]}] {sids[key]} " + (f"{userdb} " if userdb else "")
        hour = _dt(t, -300).hour
        by_hour.setdefault(hour, []).append(f"{prefix}{level}:  {msg}")
    hours = sorted(by_hour)
    for h in hours:
        name = f"postgresql-2026-12-16_{h:02d}.log" + ("" if h == hours[-1] else ".gz")
        files[f"db-1/{name}"] = ("\n".join(by_hour[h]) + "\n").encode()

    # worker: true-time order, printed by the drifting clock until the step,
    # rotated by cron at local midnight
    chrony = [(MEAS[0][0] + 1, -9, "chronyd[402]: Can't synchronise: no selectable sources, clock not corrected")]
    for i, (mt, mo) in enumerate(MEAS):
        if i == len(MEAS) - 1:
            chrony.append((mt - 1, -9, "chronyd[402]: Selected source 10.0.0.53 (ntp.inkwell.internal)"))
        chrony.append((mt, -8, f"chronyd[402]: System clock wrong by {mo / 1000:+.3f} seconds"))
    chrony.append((STEP_AT + 1, -7, f"chronyd[402]: System clock was stepped by {-STEP_OFFSET / 1000:+.3f} seconds"))
    cron = (WORKER_ROTATE, -1, "CRON[2210]: (root) CMD (/usr/sbin/logrotate /etc/logrotate.conf)")
    wl = sorted(w.worker + chrony + [cron], key=lambda x: (x[0], x[1]))
    old, new = [], []
    for (t, _s, text) in wl:
        if t >= LOG_END:
            continue
        (old if t < WORKER_ROTATE else new).append(f"{fmt_worker(printed(t))} worker-1 {text}")
    files["worker-1/worker.log.1.gz"] = ("\n".join(old) + "\n").encode()
    files["worker-1/worker.log"] = ("\n".join(new) + "\n").encode()

    files["FORMATS.md"] = (HERE / "FORMATS.md").read_bytes()

    manifest = {}
    for rel in sorted(files):
        data = files[rel]
        manifest[rel] = hashlib.sha256(data).hexdigest()
        path = logs / rel
        if rel.endswith(".gz"):
            path.write_bytes(gzip.compress(data, compresslevel=9, mtime=0))
        else:
            path.write_bytes(data)
    truth_dir = out / "truth"
    truth_dir.mkdir(parents=True)
    (truth_dir / "ground_truth.json").write_text(json.dumps(truth, indent=2, sort_keys=True) + "\n")
    (truth_dir / "log_manifest.json").write_text(json.dumps(
        {"note": "sha256 of the decompressed content of each file under /app/logs", "files": manifest},
        indent=2, sort_keys=True) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--verify", action="store_true",
                    help="print the invariant margins after generating (the asserts always run)")
    args = ap.parse_args()
    truth = generate(Path(args.out))
    if args.verify:
        f = truth["facts"]
        print("verify: all generator invariants hold")
        for name, m in f["wrong_clock_readings_miss_ms"].items():
            print(f"  {name}: " + ", ".join(f"{k}={v}" for k, v in m.items()))
        print(f"  blocked sessions {truth['expected']['blocked_backend_count']}, counted by pid {f['count_by_pid']}, "
              f"reused pids {sorted(f['reused_pids'])}")
        return
    print(json.dumps(truth["expected"], indent=2))
    print(json.dumps(truth["facts"], indent=2))


if __name__ == "__main__":
    main()
