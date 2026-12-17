"""Offline checks for c-library-build-repair. No Docker, no network, no API key.

1. The verifier's pristine copy of the unit tests (tests/pristine/tests) is
   byte-identical to the tests shipped in the image (environment/rbcsv/tests).
2. The hidden suite is deterministic: generating it twice gives the same
   operation scripts and the same expected output from the header model.
3. With a C compiler on the host (cc, gcc or clang): the hidden driver built
   against the shipped library fails the suite (the defects are real), and
   built against the library with the reference solution's source patch it
   matches the model on every operation, at -O2 and, where the compiler
   supports it, with AddressSanitizer and UBSan. The Makefile checks need the
   task's Linux image and are covered by the Harbor proofs, not here.
4. The solution and the decoys never read /tests.

Usage: <repo>/.venv/bin/python tasks/c-library-build-repair/dev/check_offline.py
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TASK = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(TASK / "tests"))
import hidden_suite  # noqa: E402

LIB = TASK / "environment" / "rbcsv"
FLAGS = {"O2": ["-O2"],
         "sanitize": ["-O1", "-g", "-fno-omit-frame-pointer", "-fsanitize=address,undefined",
                      "-fno-sanitize-recover=all"]}
SAN_ENV = {"ASAN_OPTIONS": "detect_leaks=0:exitcode=86", "UBSAN_OPTIONS": "halt_on_error=1"}


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def same_tree(a, b):
    fa = sorted(p.relative_to(a) for p in a.rglob("*") if p.is_file())
    fb = sorted(p.relative_to(b) for p in b.rglob("*") if p.is_file())
    return fa == fb and all((a / f).read_bytes() == (b / f).read_bytes() for f in fa)


def reference_patch(tree):
    """Run the Python source patch embedded in solution/solve.sh on a copy."""
    text = (TASK / "solution" / "solve.sh").read_text()
    m = re.search(r"^python3 - <<'PY'\n(.*?)^PY$", text, re.S | re.M)
    if not m:
        fail("cannot find the Python patch in solution/solve.sh")
    subprocess.run([sys.executable, "-I", "-c", m.group(1)], cwd=tree, check=True)


def run_suite(cc, tree, flags, scripts, work):
    """Number of scripts whose driver output differs from the model."""
    exe = work / "driver"
    srcs = [str(tree / "src" / "ringbuf.c"), str(tree / "src" / "csvtok.c"),
            str(TASK / "tests" / "hidden" / "driver.c")]
    build = subprocess.run([cc, "-std=c11", *flags, "-I", str(tree / "include"), "-I",
                            str(tree / "src"), "-o", str(exe), *srcs],
                           capture_output=True, text=True)
    if build.returncode != 0:
        return None, build.stderr[-400:]
    wrong = []
    for name, script in scripts.items():
        ops = work / f"{name}.ops"
        ops.write_text("\n".join(script.ops) + "\n")
        proc = subprocess.run([str(exe), str(ops)], capture_output=True, text=True,
                              errors="replace", timeout=600, env={**os.environ, **SAN_ENV})
        if proc.returncode != 0 or proc.stdout.splitlines() != script.expected + ["# done"]:
            wrong.append(name)
    return wrong, ""


def main():
    print("[1/4] pristine unit tests match the shipped ones")
    if not same_tree(TASK / "tests" / "pristine" / "tests", LIB / "tests"):
        fail("tests/pristine/tests differs from environment/rbcsv/tests")

    print("[2/4] hidden suite is deterministic")
    first, second = hidden_suite.build_all(), hidden_suite.build_all()
    for name in first:
        if (first[name].ops, first[name].expected) != (second[name].ops, second[name].expected):
            fail(f"hidden suite script {name} is not deterministic")
    n_ops = sum(len(s.ops) for s in first.values())
    print(f"      ok: {len(first)} scripts, {n_ops} operations")

    print("[3/4] hidden suite on the shipped and the patched library")
    cc = next((c for c in ("cc", "gcc", "clang") if shutil.which(c)), None)
    if cc is None:
        print("      skipped: no C compiler on this host")
    else:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            fixed = tmp / "fixed"
            shutil.copytree(LIB, fixed, ignore=shutil.ignore_patterns("build"))
            reference_patch(fixed)
            for label, flags in FLAGS.items():
                work = tmp / label
                work.mkdir()
                wrong, err = run_suite(cc, LIB, flags, first, work)
                if wrong is None:
                    if label == "sanitize":
                        print(f"      skipped sanitizer build: {cc} cannot build it here")
                        continue
                    fail(f"driver does not build at {label}: {err}")
                if not wrong:
                    fail(f"shipped library passes the hidden suite at {label}; the defects are not caught")
                fixed_wrong, err = run_suite(cc, fixed, flags, first, work)
                if fixed_wrong is None or fixed_wrong:
                    fail(f"patched library fails the hidden suite at {label}: {fixed_wrong or err}")
                print(f"      ok ({label}): shipped library fails {', '.join(wrong)}; patched library passes all")

    print("[4/4] solution and decoys never read /tests")
    for path in [TASK / "solution" / "solve.sh", *sorted((TASK / "proofs" / "decoys").glob("*.sh"))]:
        if "/tests" in path.read_text():
            fail(f"{path.relative_to(TASK)} mentions /tests")
    print("c-library-build-repair offline checks passed")


if __name__ == "__main__":
    main()
