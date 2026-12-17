"""Batch discovery. Every batch directory carries a MANIFEST.json that lists
the files belonging to the batch, the operator that produced each file and
the text encoding of that file."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

BATCH_DIR = re.compile(r"^batch-\d{4}$")


@dataclass(frozen=True)
class FileSpec:
    batch: str
    path: Path
    operator: str
    encoding: str
    declared_rows: int | None


def discover(input_dir: Path) -> list[FileSpec]:
    """List the files to load, in delivery order (batch, then manifest order)."""
    input_dir = Path(input_dir)
    if not input_dir.is_dir():
        raise FileNotFoundError(f"input directory not found: {input_dir}")
    specs: list[FileSpec] = []
    batches = sorted(p for p in input_dir.iterdir() if p.is_dir() and BATCH_DIR.match(p.name))
    for batch_dir in batches:
        manifest_path = batch_dir / "MANIFEST.json"
        if not manifest_path.exists():
            raise FileNotFoundError(f"{batch_dir.name}: MANIFEST.json missing")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for entry in manifest["files"]:
            specs.append(
                FileSpec(
                    batch=batch_dir.name,
                    path=batch_dir / entry["file"],
                    operator=entry["operator"],
                    encoding=entry.get("encoding", "utf-8"),
                    declared_rows=entry.get("rows"),
                )
            )
    return specs
