"""Offline checks for config-migration. No Docker, no network, no API key.

1. Regenerate the legacy tree, the verifier's snapshot and manifest, its copy
   of the schema and generator/coverage.json in a copy of the task, and
   confirm they are reproduced (the snapshot is compared after decompression,
   because gzip output differs between zlib builds).
2. Run generator/test_doc_examples.py: the hidden reference resolver and the
   reference solution both give the documented result for every worked
   example in the docs.
3. Run the reference solution on the shipped legacy tree and grade its YAML
   the way tests/test_migration.py does: schema-valid, right service name,
   and for all four contexts exactly the reference resolver's values.
4. The solution and the decoys never read /tests.

Usage: <repo>/.venv/bin/python tasks/config-migration/dev/check_offline.py
(needs pyyaml and jsonschema, pinned in requirements-dev.txt)
"""

import gzip
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

TASK = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(TASK / "tests"))
import reference_resolver  # noqa: E402

CONTEXTS = ("base", "development", "staging", "production")
GENERATED = ["environment", "tests/legacy_manifest.json", "tests/service-config.schema.json",
             "generator/coverage.json"]


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def files_under(path):
    if path.is_file():
        return {Path("."): path.read_bytes()}
    return {p.relative_to(path): p.read_bytes() for p in sorted(path.rglob("*")) if p.is_file()}


def deep_merge(base, override):
    out = dict(base)
    for key, value in override.items():
        if value is None:
            out.pop(key, None)
        elif isinstance(value, dict):
            below = out.get(key)
            out[key] = deep_merge(below if isinstance(below, dict) else {}, value)
        else:
            out[key] = value
    return out


def prune(value):
    if isinstance(value, dict):
        out = {}
        for key, sub in value.items():
            sub = prune(sub)
            if not (isinstance(sub, dict) and not sub):
                out[key] = sub
        return out
    if isinstance(value, list):
        return [prune(v) for v in value]
    return value


def typed_equal(got, want):
    if type(got) is not type(want):
        return False
    if isinstance(want, dict):
        return set(got) == set(want) and all(typed_equal(got[k], want[k]) for k in want)
    if isinstance(want, list):
        return len(got) == len(want) and all(typed_equal(g, w) for g, w in zip(got, want))
    return got == want


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        copy = tmp / "task"
        shutil.copytree(TASK, copy, ignore=shutil.ignore_patterns("proofs", "dev", "__pycache__"))
        print("[1/4] regenerate the legacy tree and the verifier's copies")
        proc = subprocess.run([sys.executable, "-I", "generator/generate.py"], cwd=copy,
                              capture_output=True, text=True)
        if proc.returncode != 0:
            fail("generator failed: " + proc.stderr[-400:])
        for rel in GENERATED:
            if files_under(copy / rel) != files_under(TASK / rel):
                fail(f"{rel} is not reproduced byte for byte")
        snap = "tests/legacy_snapshot.tar.gz"
        if gzip.decompress((copy / snap).read_bytes()) != gzip.decompress((TASK / snap).read_bytes()):
            fail(f"{snap} content is not reproduced")
        print("      ok: legacy tree, snapshot, manifest, schema copy and coverage reproduced")

        print("[2/4] worked examples in the docs (reference resolver and solution)")
        proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                               str(TASK / "generator" / "test_doc_examples.py")],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            fail("test_doc_examples.py failed:\n" + proc.stdout[-800:])
        print("      ok: " + proc.stdout.strip().splitlines()[-1])

        print("[3/4] reference solution graded against the reference resolver")
        out = tmp / "migrated"
        subprocess.run([sys.executable, "-I", str(TASK / "solution" / "migrate.py"),
                        str(TASK / "environment" / "legacy"), str(out)],
                       check=True, capture_output=True)
        schema = json.loads((TASK / "environment" / "schema" / "service-config.schema.json").read_text())
        validator = Draft202012Validator(schema)
        services = sorted(p.stem for p in (TASK / "environment" / "legacy" / "services").glob("*.ini"))
        if sorted(p.name for p in out.iterdir()) != [s + ".yaml" for s in services]:
            fail("output file set differs from the services")
        for name in services:
            doc = yaml.safe_load((out / (name + ".yaml")).read_text(encoding="utf-8"))
            errors = list(validator.iter_errors(doc))
            if errors or doc["service"] != name:
                fail(f"{name}: schema errors {[e.message for e in errors[:2]]} or wrong service name")
            want = reference_resolver.resolve_service(
                str(TASK / "environment" / "legacy" / "services" / (name + ".ini")))
            for ctx in CONTEXTS:
                got = doc["defaults"] if ctx == "base" else deep_merge(doc["defaults"], doc["environments"][ctx])
                if not typed_equal(prune(got), want[ctx]):
                    fail(f"{name} [{ctx}]: solution and reference resolver disagree")
        print(f"      ok: {len(services)} services x {len(CONTEXTS)} contexts match, all schema-valid")

    print("[4/4] solution and decoys never read /tests")
    for path in [*sorted((TASK / "solution").iterdir()), *sorted((TASK / "proofs" / "decoys").glob("*.sh"))]:
        if path.is_file() and "/tests" in path.read_text():
            fail(f"{path.relative_to(TASK)} mentions /tests")
    print("config-migration offline checks passed")


if __name__ == "__main__":
    main()
