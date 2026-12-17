#!/usr/bin/env python3
"""Tie a committed proof to the exact task files it was run against.

The fingerprint is a sha256 over every file that can change a proof run
(instruction, task.toml, environment/, solution/, tests/, proofs/decoys and
proofs/cheats), skipping README.md, dev/, the proof outputs and caches.

Usage:
  scripts/fingerprint.py --write tasks/<task>   after a full `vpk prove`
  scripts/fingerprint.py --check tasks/<task>   exit 1 if the task changed since
"""

import argparse
import hashlib
import sys
from pathlib import Path

STORED = Path("proofs") / "task-fingerprint.txt"
SKIP_TOP = {"README.md", "dev"}
PROOF_INPUTS = {"decoys", "cheats"}


def tracked_files(task: Path):
    for path in sorted(task.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(task)
        parts = rel.parts
        if parts[0] in SKIP_TOP or "__pycache__" in parts or path.name == ".DS_Store":
            continue
        if parts[0] == "proofs" and (len(parts) < 3 or parts[1] not in PROOF_INPUTS):
            continue
        yield rel, path


def fingerprint(task: Path) -> str:
    h = hashlib.sha256()
    for rel, path in tracked_files(task):
        h.update(rel.as_posix().encode() + b"\0")
        h.update(hashlib.sha256(path.read_bytes()).hexdigest().encode() + b"\n")
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    ap.add_argument("tasks", nargs="+", type=Path)
    args = ap.parse_args()
    status = 0
    for task in args.tasks:
        now = fingerprint(task)
        stored = task / STORED
        if args.write:
            stored.write_text(now + "\n")
            print(f"{task.name}: wrote {now[:16]}")
        elif not stored.exists() or stored.read_text().strip() != now:
            print(f"{task.name}: task files changed since the committed proof (re-run vpk prove)")
            status = 1
        else:
            print(f"{task.name}: proof matches the current task files")
    return status


if __name__ == "__main__":
    sys.exit(main())
