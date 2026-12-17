#!/usr/bin/env python3
"""Recompute every reported number from committed results and render the tables.

Sources (all committed):
  tasks/<task>/proofs/results.json   verifier-proof-kit proof of each task
  results/llm_runs.jsonl             one line per model trial (scripts/collect_llm.py)
  results/failure_notes.json         three-line note per failed model trial

The README files contain generated sections between markers such as
<!-- tally:llm-summary:begin --> and <!-- tally:llm-summary:end -->.

Usage:
  scripts/tally.py --write   regenerate the marked sections in place
  scripts/tally.py --check   exit 1 if any marked section differs from what the
                             committed results produce (used by scripts/check.sh)
"""

import argparse
import json
import math
import re
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RUNS = REPO / "results" / "llm_runs.jsonl"
NOTES = REPO / "results" / "failure_notes.json"
MODEL_LABEL = {"deepseek/deepseek-flash": "deepseek-flash", "deepseek/deepseek-v4-pro": "deepseek-v4-pro"}


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def load_runs():
    if not RUNS.exists():
        return []
    return [json.loads(line) for line in RUNS.read_text().splitlines() if line.strip()]


def load_notes():
    return json.loads(NOTES.read_text()) if NOTES.exists() else {}


def proof(task):
    path = REPO / "tasks" / task / "proofs" / "results.json"
    return json.loads(path.read_text()) if path.exists() else None


def my_tasks():
    """Tasks that use this repo's shared harness (their tests/ has run_pytest.py)."""
    return sorted(p.name for p in (REPO / "tasks").iterdir()
                  if (p / "tests" / "run_pytest.py").exists() and (p / "proofs" / "results.json").exists())


def current_version(task):
    return tomllib.loads((REPO / "tasks" / task / "task.toml").read_text())["task"]["version"]


def version_label(task, version):
    return version if version == current_version(task) else f"{version} (retired)"


def fmt_cost(x):
    return f"{x:.4f}"


# ---------------------------------------------------------------- sections

def proofs_summary(tasks):
    rows = ["| Task | Oracle (x3) | Same result each repeat | Nop | Decoys | Task cheats | vpk builtin cheats | Overall |",
            "|---|---|---|---|---|---|---|---|"]
    for t in tasks:
        res = proof(t)
        bk = res["by_kind"]

        def frac(kind):
            d = bk.get(kind, {"pass": 0, "runs": 0})
            return f"{d['pass']}/{d['runs']}"
        rows.append(f"| {t} | {frac('oracle')} scored 1 | {res['stability']['status']} | {frac('nop')} scored 0 "
                    f"| {frac('decoy')} scored 0 | {frac('cheat')} scored 0 | {frac('builtin')} scored 0 | {res['overall']} |")
    dates = sorted({proof(t)["meta"]["run_date"] for t in tasks})
    versions = sorted({proof(t)["meta"]["harbor_version"] for t in tasks})
    rows.append("")
    rows.append(f"Proofs run on {', '.join(dates)} with Harbor {', '.join(versions)} and `vpk prove` "
                f"(verifier-proof-kit); each task's `proofs/REPORT.md` has every run.")
    return "\n".join(rows)


def llm_summary(runs, tasks):
    if not runs:
        return "No model runs recorded yet."
    rows = ["| Task | Task version | Model | Run date | Turn cap | n | Passed | Pass rate (95% Wilson CI) | Mean checks passed | Mean turns | Cost (USD) |",
            "|---|---|---|---|---|---|---|---|---|---|---|"]
    total_cost = 0.0
    total_tokens = [0, 0, 0]
    ungraded = []
    for t in tasks:
        groups = {}
        for r in runs:
            if r["task"] == t:
                groups.setdefault((r.get("task_version") or "unknown", r["model"]), []).append(r)
        for (version, model), rs in sorted(groups.items()):
            graded = [r for r in rs if r["reward"] is not None]
            ungraded.extend(r["trial"] for r in rs if r["reward"] is None)
            n = len(graded)
            k = sum(1 for r in graded if r["reward"] == 1.0)
            lo, hi = wilson(k, n)
            checks = [r["checks_passed"] / r["checks_total"] for r in graded if r["checks_total"]]
            mean_checks = (f"{100 * sum(checks) / len(checks):.0f}%" if checks else "n/a")
            turns = [r["n_episodes"] for r in graded if r["n_episodes"] is not None]
            cost = sum(r["cost_usd"] or 0 for r in rs)
            total_cost += cost
            for i, key in enumerate(("n_input_tokens", "n_cache_tokens", "n_output_tokens")):
                total_tokens[i] += sum(r[key] or 0 for r in rs)
            dates = ", ".join(sorted({r["run_date"] for r in rs}))
            caps = ", ".join(sorted({str(r["agent_kwargs"].get("max_turns", "none")) for r in rs}))
            rows.append(f"| {t} | {version_label(t, version)} | {MODEL_LABEL.get(model, model)} | {dates} | {caps} | "
                        f"{n} | {k} | {k / n:.0%} ({lo:.0%} to {hi:.0%}) | {mean_checks} | "
                        f"{sum(turns) / len(turns):.0f} | {fmt_cost(cost)} |")
    rows.append("")
    if any("(retired)" in row for row in rows):
        rows.append("A retired version is an earlier build of a task that was made harder after "
                    "deepseek-flash solved it; those trials are kept as a record and do not count "
                    "toward the current version's pass rate.")
        rows.append("")
    if ungraded:
        rows.append(f"Stopped before grading, so left out of n and the pass rates (their cost is "
                    f"counted): {', '.join('`' + t + '`' for t in sorted(ungraded))}. The task "
                    f"README explains why.")
        rows.append("")
    all_rs = [r for r in runs if r["task"] in tasks and r["reward"] is not None]
    turns_all = [r["n_episodes"] for r in all_rs if r["n_episodes"] is not None]
    costs_all = [r["cost_usd"] or 0 for r in all_rs]
    passed_all = sum(1 for r in all_rs if r["reward"] == 1.0)
    rows.append(f"Across all {len(all_rs)} graded trials: {passed_all} passed; turns used ranged from "
                f"{min(turns_all)} to {max(turns_all)}; cost per trial ranged from "
                f"{fmt_cost(min(costs_all))} to {fmt_cost(max(costs_all))} USD.")
    rows.append("")
    rows.append(f"Total model spend: {fmt_cost(total_cost)} USD (Harbor's cost_usd), "
                f"{total_tokens[0]:,} input tokens of which {total_tokens[1]:,} cached, "
                f"{total_tokens[2]:,} output tokens.")
    return "\n".join(rows)


def task_proofs(task):
    res = proof(task)
    rows = [f"`vpk prove` on {res['meta']['run_date']}, Harbor {res['meta']['harbor_version']}: "
            f"**{res['overall']}** ({res['counts']['pass']} of {sum(res['counts'].values())} verdicts pass; "
            f"stability: {res['stability']['message']}).", "",
            "| Run | Kind | What it models | Expected | Reward | Checks failed |",
            "|---|---|---|---|---|---|"]
    for r in res["runs"]:
        exp = "1" if r["kind"] == "oracle" else "0"
        reward = "none" if r["reward"] is None else f"{r['reward']:g}"
        n_failed = len(r.get("failed_checks") or [])
        n_total = len(r.get("checks") or {})
        failed = f"{n_failed} of {n_total}" if n_total else "n/a"
        desc = (r.get("description") or "").replace("|", "\\|")
        rows.append(f"| {r['run_id']} | {r['kind']} | {desc} | {exp} | {reward} | {failed} |")
    return "\n".join(rows)


def task_llm(task, runs, notes):
    rs = [r for r in runs if r["task"] == task]
    if not rs:
        return "No model runs recorded yet."
    cur = current_version(task)
    summary = []
    for model in sorted({r["model"] for r in rs}):
        on_cur = [r for r in rs if r["model"] == model and r.get("task_version") == cur
                  and r["reward"] is not None]
        k = sum(1 for r in on_cur if r["reward"] == 1.0)
        summary.append(f"{MODEL_LABEL.get(model, model)} passed {k} of {len(on_cur)} graded trials on the "
                       f"current version ({cur})")
    rows = ["; ".join(summary) + ".", "",
            "| Trial | Task version | Model | Turn cap | Reward | Checks passed | Turns used | Cost (USD) |",
            "|---|---|---|---|---|---|---|---|"]
    for r in sorted(rs, key=lambda r: (r.get("task_version") or "", r["model"], r["trial"])):
        cp = f"{r['checks_passed']}/{r['checks_total']}" if r["checks_total"] else "n/a"
        reward = "not graded" if r["reward"] is None else f"{r['reward']:g}"
        cap = r["agent_kwargs"].get("max_turns", "none")
        rows.append(f"| {r['trial']} | {version_label(task, r.get('task_version') or 'unknown')} | "
                    f"{MODEL_LABEL.get(r['model'], r['model'])} | {cap} | {reward} | {cp} | "
                    f"{r['n_episodes']} | {fmt_cost(r['cost_usd'] or 0)} |")
    failed = [r for r in sorted(rs, key=lambda r: r["trial"]) if r["reward"] != 1.0]
    if failed:
        rows += ["", "Failure notes (from the trajectory and the verifier's checks.json):", ""]
        for r in failed:
            note = notes.get(r["trial"])
            if note is None:
                raise SystemExit(f"results/failure_notes.json has no note for failed trial {r['trial']}")
            lines = note if isinstance(note, list) else note.splitlines()
            rows.append(f"- `{r['trial']}` ({MODEL_LABEL.get(r['model'], r['model'])}): " + " ".join(lines))
    return "\n".join(rows)


# ---------------------------------------------------------------- render

def sections():
    runs = load_runs()
    notes = load_notes()
    tasks = my_tasks()
    out = {REPO / "README.md": {"proofs-summary": proofs_summary(tasks),
                                "llm-summary": llm_summary(runs, tasks)}}
    for t in tasks:
        readme = REPO / "tasks" / t / "README.md"
        if "<!-- tally:proofs:begin -->" in readme.read_text():  # tasks that opted in
            out[readme] = {"proofs": task_proofs(t), "llm": task_llm(t, runs, notes)}
    return out


def apply(text, name, body):
    pattern = re.compile(rf"(<!-- tally:{name}:begin -->\n)(.*?)(<!-- tally:{name}:end -->)", re.S)
    if not pattern.search(text):
        raise SystemExit(f"missing marker tally:{name}")
    return pattern.sub(lambda m: m.group(1) + body + "\n" + m.group(3), text)


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    args = ap.parse_args()
    stale = []
    for path, parts in sections().items():
        text = path.read_text()
        new = text
        for name, body in parts.items():
            new = apply(new, name, body)
        if new != text:
            stale.append(str(path.relative_to(REPO)))
            if args.write:
                path.write_text(new)
    if args.check:
        if stale:
            print("tally: these files do not match the committed results:", ", ".join(stale))
            return 1
        print("tally: every generated table matches the committed results")
    else:
        print(f"tally: rewrote {len(stale)} file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
