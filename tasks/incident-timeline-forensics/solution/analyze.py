#!/usr/bin/env python3
"""Reference solution: reconstruct the incident from /app/logs only.

Every answer is derived by parsing the four hosts' logs; nothing here knows
the generator or the ground truth. The steps:

1. Read every file of every host in chronological file order (higher rotation
   number first), transparently decompressing .gz files. Bytes are decoded
   with replacement, because some user agents are not valid UTF-8.
2. Parse each format into events with true UTC times in integer
   milliseconds: proxy local time with a +0530 offset, app UTC, database
   America/New_York (EST in December), worker UTC syslog without a year.
3. The worker clock: chronyd logs the clock's measured error ("System clock
   wrong by +X seconds", + = ahead) and, at the end, "System clock was
   stepped". For a line before the step, interpolate the error linearly (in
   printed time) between the two measurements around it and subtract it.
   Lines after the step are already correct.
4. Deduplicate proxy requests by request id (rotation repeated some lines).
5. Build the lock-wait graph from the database log between sessions, not
   pids: pids are reused, so every line is keyed by its session id (%c), and
   the holder pid in a DETAIL line is resolved to the session with that pid
   that was connected at the time of the wait message. The root backend is
   the holder session, never itself waiting, with the most sessions waiting
   on it directly or through other waiters. Its locking statement is its
   last statement on the waiters' relation before the first wait on it; its
   release is its termination.
6. Match the root session's connection to the worker job whose corrected
   `db connected` line is within 50 ms of it; the app's `enqueued job=`
   line names the request that created that job.
7. Count affected requests, tenants and blocked sessions, and find the first
   `queue drained` worker line after the release.
"""

import gzip
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# The environment variables only exist for dev/check_offline.sh, which runs
# this solution against a freshly generated archive on the host.
LOGS = Path(os.environ.get("INCIDENT_LOGS", "/app/logs"))
OUT = Path(os.environ.get("INCIDENT_ANSWER", "/app/answer/incident.json"))
MONTHS = {m: i + 1 for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}
DB_TZ = {"EST": -5 * 60, "EDT": -4 * 60, "UTC": 0, "GMT": 0}
WORKER_YEAR = 2026


# ---------------------------------------------------------------- reading
def rotation_order(paths):
    """Oldest first: name.3.gz, name.2.gz, name.1, name."""
    def key(p):
        m = re.search(r"\.(\d+)(\.gz)?$", p.name)
        return -int(m.group(1)) if m else 0
    return sorted(paths, key=key)


def read_lines(path):
    data = path.read_bytes()
    if path.suffix == ".gz":
        data = gzip.decompress(data)
    return data.decode("utf-8", errors="replace").split("\n")


def host_lines(host, pattern):
    files = rotation_order(list((LOGS / host).glob(pattern)))
    for f in files:
        for line in read_lines(f):
            if line:
                yield line


def utc_ms(y, mo, d, h, mi, s, ms, offset_min):
    base = datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc) - timedelta(minutes=offset_min)
    return int(base.timestamp()) * 1000 + ms


def iso(ms):
    d = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=ms)
    return d.strftime("%Y-%m-%dT%H:%M:%S.") + f"{ms % 1000:03d}Z"


def minute(ms):
    d = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=ms)
    return d.strftime("%Y-%m-%dT%H:%MZ")


# ---------------------------------------------------------------- proxy
PROXY_RE = re.compile(
    r'^(?P<ip>\S+) \S+ \S+ \[(?P<d>\d{2})/(?P<mon>\w{3})/(?P<y>\d{4}):(?P<h>\d{2}):(?P<mi>\d{2}):(?P<s>\d{2})\.(?P<ms>\d{3}) '
    r'(?P<off>[+-]\d{4})\] "(?P<method>\S+) (?P<path>\S+) [^"]*" (?P<status>\d{3}) \d+ "[^"]*" "(?P<ua>.*)" '
    r'host=(?P<host>\S+) rid=(?P<rid>\S+) upstream=\S+ ust=\S+ rt=\S+$')


def parse_offset(off):
    sign = 1 if off[0] == "+" else -1
    return sign * (int(off[1:3]) * 60 + int(off[3:5]))


def parse_proxy():
    entries = []
    for line in host_lines("proxy-1", "access.log*"):
        m = PROXY_RE.match(line)
        if not m:
            continue  # partial line left by rotation
        g = m.groupdict()
        start = utc_ms(int(g["y"]), MONTHS[g["mon"]], int(g["d"]), int(g["h"]), int(g["mi"]), int(g["s"]),
                       int(g["ms"]), parse_offset(g["off"]))
        entries.append(dict(start=start, method=g["method"], path=g["path"], status=int(g["status"]),
                            host=g["host"], rid=g["rid"]))
    return entries


def dedupe_requests(entries):
    """One record per request id (health checks have no id and are dropped)."""
    out = {}
    for e in entries:
        if e["rid"] == "-":
            continue
        prev = out.get(e["rid"])
        if prev is not None and prev != e:
            raise SystemExit(f"conflicting proxy records for {e['rid']}")
        out[e["rid"]] = e
    return out


def tenant_of(host):
    return host.split(":")[0].split(".")[0].lower()


# ---------------------------------------------------------------- app
APP_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})\.(\d{3})Z (\w+)\s+(.*)$")


def parse_app():
    enqueued = {}  # job id -> (rid, time)
    for line in host_lines("app-1", "app.log*"):
        m = APP_RE.match(line)
        if not m:
            continue  # traceback continuation
        y, mo, d, h, mi, s, ms = (int(x) for x in m.groups()[:7])
        t = utc_ms(y, mo, d, h, mi, s, ms, 0)
        msg = m.group(9)
        em = re.search(r"rid=(\S+) .*enqueued job=(\S+)", msg)
        if em:
            enqueued[em.group(2)] = (em.group(1), t)
    return enqueued


# ---------------------------------------------------------------- db
DB_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})\.(\d{3}) (\w+) \[(\d+)\] ([0-9a-f]+\.[0-9a-f]+) "
                   r"(?:(\S+@\S+) )?(LOG|ERROR|FATAL|DETAIL|STATEMENT|CONTEXT|HINT|WARNING):  (.*)$")


def parse_db():
    rows = []
    files = sorted((LOGS / "db-1").glob("postgresql-*.log*"))
    for f in files:
        for line in read_lines(f):
            m = DB_RE.match(line)
            if not m:
                continue
            y, mo, d, h, mi, s, ms = (int(x) for x in m.groups()[:7])
            tz = m.group(8)
            t = utc_ms(y, mo, d, h, mi, s, ms, DB_TZ[tz])
            rows.append(dict(t=t, pid=int(m.group(9)), sid=m.group(10), who=m.group(11), level=m.group(12),
                             msg=m.group(13)))
    rows.sort(key=lambda r: r["t"])  # files are hourly; keep a stable time order
    return rows


WAIT_RE = re.compile(r"process (\d+) still waiting for (.+?) after ([\d.]+) ms")
ACQ_RE = re.compile(r"process (\d+) acquired (.+?) after ([\d.]+) ms")


def db_facts(rows):
    """Everything keyed by session id (%c), because pids are reused."""
    sessions = {}      # sid -> pid, start, end, auth time, application_name
    statements = {}    # sid -> list of (time, text)
    fatal = {}         # sid -> time of administrator termination
    waits = []         # one per `still waiting` message
    pending = {}       # sid -> its latest wait, to attach DETAIL/CONTEXT/STATEMENT
    for r in rows:
        msg, sid, level = r["msg"], r["sid"], r["level"]
        if sid not in sessions:
            start = int(sid.split(".")[0], 16) * 1000   # the session's start, to the second
            sessions[sid] = dict(pid=r["pid"], start=start, end=None, auth=None, app="")
        sess = sessions[sid]
        if level == "LOG" and msg.startswith("connection authorized:"):
            app = re.search(r"application_name=(\S+)", msg)
            sess["auth"], sess["app"] = r["t"], app.group(1) if app else ""
        elif level == "LOG" and msg.startswith("disconnection:"):
            sess["end"] = r["t"]
        elif level == "LOG" and msg.startswith("statement: "):
            statements.setdefault(sid, []).append((r["t"], msg[len("statement: "):]))
            pending.pop(sid, None)
        elif level == "FATAL" and "terminating connection due to administrator command" in msg:
            fatal[sid] = r["t"]
        elif level == "LOG" and WAIT_RE.search(msg):
            m = WAIT_RE.search(msg)
            w = dict(sid=sid, pid=int(m.group(1)), lock=m.group(2), msg_t=r["t"], waited_ms=float(m.group(3)),
                     holders=[], holder_sids=[], relation=None, statement=None)
            waits.append(w)
            pending[sid] = w
        elif level == "DETAIL" and sid in pending and "holding the lock:" in msg:
            ids = re.search(r"holding the lock: ([\d, ]+)\.", msg).group(1)
            pending[sid]["holders"] = [int(x) for x in ids.split(",")]
        elif level == "CONTEXT" and sid in pending and pending[sid]["relation"] is None:
            rel = re.search(r'in relation "([^"]+)"', msg)
            pending[sid]["relation"] = rel.group(1) if rel else None
        elif level == "STATEMENT" and sid in pending and pending[sid]["statement"] is None:
            pending[sid]["statement"] = msg
    for w in waits:
        w["holder_sids"] = [resolve_session(sessions, pid, w["msg_t"]) for pid in w["holders"]]
    return sessions, statements, fatal, waits


def resolve_session(sessions, pid, t):
    """The session with this pid that was connected at time t."""
    found = [sid for sid, s in sessions.items()
             if s["pid"] == pid and s["start"] <= t and (s["end"] is None or t <= s["end"])]
    if len(found) != 1:
        raise SystemExit(f"pid {pid} at {iso(t)}: {len(found)} connected sessions")
    return found[0]


def waiters_of(holder, waits, t_from=None, t_to=None):
    """Sessions that waited on `holder` directly or through other waiters."""
    sel = [w for w in waits if (t_from is None or t_from <= w["msg_t"]) and (t_to is None or w["msg_t"] <= t_to)]
    found = set()
    while True:
        more = {w["sid"] for w in sel if holder in w["holder_sids"] or found & set(w["holder_sids"])} - found - {holder}
        if not more:
            return found
        found |= more


def find_root_backend(waits):
    """The holder session that never waited itself and blocked the most sessions."""
    waiting = {w["sid"] for w in waits}
    tops = {h for w in waits for h in w["holder_sids"]} - waiting
    sizes = sorted(((len(waiters_of(h, waits)), h) for h in tops), reverse=True)
    if len(sizes) > 1 and sizes[0][0] == sizes[1][0]:
        raise SystemExit(f"two candidate root backends: {sizes[:2]}")
    return sizes[0][1]


def wait_start(w):
    return w["msg_t"] - w["waited_ms"]


def first_direct_wait(root, waits):
    return min((w for w in waits if root in w["holder_sids"]), key=wait_start)


def locking_statement(root, statements, waits):
    """The root's last statement on the waiters' relation before anyone waited on it."""
    first = first_direct_wait(root, waits)
    rel = first["relation"]
    cands = [(t, s) for (t, s) in statements.get(root, []) if t <= wait_start(first) and rel in s]
    return cands[-1]


def blocked_backends(root, waits, t_lock, t_release):
    return waiters_of(root, waits, t_lock, t_release)


# ---------------------------------------------------------------- worker
WORKER_RE = re.compile(r"^(\w{3}) +(\d{1,2}) (\d{2}):(\d{2}):(\d{2})\.(\d{3}) (\S+) (\S+?)\[(\d+)\]: (.*)$")
MEASURE_RE = re.compile(r"System clock wrong by ([+-]?[\d.]+) seconds")
STEPPED_RE = re.compile(r"System clock was stepped by ([+-]?[\d.]+) seconds")


def parse_worker():
    """Worker lines in file order with their printed times (ms)."""
    out = []
    for line in host_lines("worker-1", "worker.log*"):
        m = WORKER_RE.match(line)
        if not m:
            continue
        mon, d, h, mi, s, ms = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5)), int(m.group(6))
        t = utc_ms(WORKER_YEAR, MONTHS[mon], d, h, mi, s, ms, 0)
        out.append(dict(printed=t, prog=m.group(8), msg=m.group(10)))
    return out


def clock_measurements(lines):
    """chronyd's measurements before the step as (printed ms, offset ms), and
    the index of the step line (None if the clock was never stepped)."""
    step_idx = next((i for i, l in enumerate(lines)
                     if l["prog"] == "chronyd" and STEPPED_RE.search(l["msg"])), None)
    meas = []
    for l in lines[:step_idx]:
        m = MEASURE_RE.search(l["msg"]) if l["prog"] == "chronyd" else None
        if m:
            meas.append((l["printed"], round(float(m.group(1)) * 1000)))
    return meas, step_idx


def offset_at(meas, printed):
    """The clock error at a printed time: linear between the two measurements around it."""
    if printed <= meas[0][0]:
        return meas[0][1]
    for (l0, o0), (l1, o1) in zip(meas, meas[1:]):
        if l0 <= printed <= l1:
            return o0 + (o1 - o0) * (printed - l0) / (l1 - l0)
    return meas[-1][1]


def apply_clock_correction(lines):
    """True time of every worker line: subtract the interpolated error before the step."""
    meas, step_idx = clock_measurements(lines)
    for i, l in enumerate(lines):
        if not meas or (step_idx is not None and i >= step_idx):
            l["t"] = l["printed"]
        else:
            l["t"] = round(l["printed"] - offset_at(meas, l["printed"]))
    return lines


# ---------------------------------------------------------------- answer
def affected_requests(requests, t_lock, t_release):
    return [r for r in requests.values()
            if r["path"].startswith("/api/") and r["status"] in (502, 503, 504)
            and t_lock <= r["start"] <= t_release]


MATCH_TOL_MS = 50
STRICT_MATCH = True


def match_job(worker, connected_at):
    """The worker job whose corrected `db connected` time is the root session's connection."""
    cands = sorted((abs(l["t"] - connected_at), m.group(1)) for l in worker
                   if (m := re.match(r"job=(\S+) db connected$", l["msg"])))
    close = [job for d, job in cands if d <= MATCH_TOL_MS]
    if STRICT_MATCH and len(close) != 1:
        raise SystemExit(f"expected one worker job connecting at the root backend's time, got {close}")
    return cands[0][1]


def build_answer():
    requests = dedupe_requests(parse_proxy())
    enqueued = parse_app()
    sessions, statements, fatal, waits = db_facts(parse_db())
    worker = apply_clock_correction(parse_worker())

    root_sid = find_root_backend(waits)
    root_pid = sessions[root_sid]["pid"]
    t_lock = locking_statement(root_sid, statements, waits)[0]
    t_release = fatal[root_sid]
    connected_at, app_name = sessions[root_sid]["auth"], sessions[root_sid]["app"]
    if app_name != "worker-1":
        raise SystemExit(f"root backend {root_sid} is not a worker session ({app_name})")

    first = first_direct_wait(root_sid, waits)
    first_rid = re.search(r"/\* rid=(\S+) \*/", first["statement"]).group(1)
    job = match_job(worker, connected_at)
    job_started = next(l["t"] for l in worker if re.match(rf"job={re.escape(job)} .*state=started", l["msg"]))
    root_rid = enqueued[job][0]
    root = requests[root_rid]

    affected = affected_requests(requests, t_lock, t_release)
    starts = sorted(r["start"] for r in affected)
    tenants = {tenant_of(r["host"]) for r in affected}

    drained = sorted(l["t"] for l in worker if l["msg"].startswith("queue drained") and l["t"] > t_release)

    return {
        "root_cause_request_id": root_rid,
        "root_cause_tenant": tenant_of(root["host"]),
        "causal_chain": [
            {"link": f"request:{root_rid}", "at": iso(root["start"])},
            {"link": f"job:{job}", "at": iso(job_started)},
            {"link": f"db_pid:{root_pid}", "at": iso(t_lock)},
            {"link": f"db_pid:{first['pid']}", "at": iso(round(wait_start(first)))},
            {"link": f"request:{first_rid}", "at": iso(requests[first_rid]["start"])},
        ],
        "lock_released_at": iso(t_release),
        "first_affected_minute": minute(starts[0]),
        "last_affected_minute": minute(starts[-1]),
        "affected_request_count": len({r["rid"] for r in affected}),
        "affected_tenant_count": len(tenants),
        "worker_queue_drained_at": iso(drained[0]),
        "blocked_backend_count": len(blocked_backends(root_sid, waits, t_lock, t_release)),
    }


def main():
    answer = build_answer()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(answer, indent=2) + "\n")
    print(json.dumps(answer, indent=2))


if __name__ == "__main__":
    sys.exit(main())
