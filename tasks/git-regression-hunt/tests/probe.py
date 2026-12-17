"""Behaviour probe, run as the unprivileged sandbox user inside a copy of the
agent's committed tree. It reads inputs only (never expected values) from
cases_inputs.json in its own directory and writes raw results to
probe_results.json next to it. The verifier compares them as root.

For a duration case the result is what parse_duration returned. For a
schedule case it is the Schedule's kind, interval_seconds, describe() and
next_after(Friday 2025-03-07 18:00). Anything that is not exactly a str, int,
None or datetime is reported as {"repr", "type"}, which never equals an
expected value.

Usage (cwd = copy of the repository): python3 -I /path/to/probe.py
"""

import datetime
import json
import os
import signal
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.getcwd(), "src"))

MOMENT = datetime.datetime(2025, 3, 7, 18, 0, 0)  # a Friday evening


def decode(arg):
    kind = arg["kind"]
    if kind == "str":
        return arg["value"]
    if kind == "int":
        return int(arg["value"])
    if kind == "float":
        return float(arg["value"])
    if kind == "bytes":
        return arg["value"].encode("latin-1")
    if kind == "none":
        return None
    raise ValueError(kind)


def plain(value):
    if value is None or type(value) in (str, int):
        return value
    if type(value) is datetime.datetime:
        return value.isoformat()
    return {"repr": repr(value)[:100], "type": type(value).__name__}


class CaseTimeout(BaseException):
    pass


def _alarm(signum, frame):
    raise CaseTimeout()


def main():
    with open(os.path.join(HERE, "cases_inputs.json")) as fh:
        cases = json.load(fh)
    out_path = os.path.join(HERE, "probe_results.json")
    try:
        from cadence.durations import parse_duration
        from cadence.schedules import parse_schedule
    except BaseException as exc:  # noqa: BLE001 - report any import failure
        with open(out_path, "w") as fh:
            json.dump({"import_ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}, fh)
        return
    signal.signal(signal.SIGALRM, _alarm)
    results = {}
    for case in cases:
        value = decode(case["arg"])
        signal.alarm(5)
        try:
            if case["call"] == "duration":
                got = plain(parse_duration(value))
            else:
                sched = parse_schedule(value)
                got = {"kind": plain(sched.kind), "interval_seconds": plain(sched.interval_seconds),
                       "describe": plain(sched.describe()), "next": plain(sched.next_after(MOMENT))}
            results[case["id"]] = {"ok": True, "value": got}
        except CaseTimeout:
            results[case["id"]] = {"ok": False, "error": "Timeout"}
        except Exception as exc:  # noqa: BLE001
            if isinstance(exc, ValueError):
                name = "ValueError"
            elif isinstance(exc, TypeError):
                name = "TypeError"
            else:
                name = type(exc).__name__
            results[case["id"]] = {"ok": False, "error": name}
        finally:
            signal.alarm(0)
    with open(out_path, "w") as fh:
        json.dump({"import_ok": True, "results": results}, fh)


if __name__ == "__main__":
    main()
