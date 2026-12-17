"""Verifier for c-library-build-repair.

Runs as root in a fresh container that received only /app/rbcsv from the
agent (task.toml artifacts). Nothing in that tree is trusted:

* Correctness is judged on objects the verifier compiles itself, with fixed
  flags, from the submitted sources: the hidden driver runs operation scripts
  and its output must equal the output of an executable model of the header
  contracts (tests/rbcsv_model.py). The expected output never leaves this
  process, and the binaries and scripts are root-owned, so code running as the
  sandbox user cannot read or replace them.
* The submitted Makefile is only ever run as the unprivileged sandbox user,
  in a scratch copy whose tests/ folder is replaced by the original files
  (plus a per-run nonce or a sanitizer canary).
"""

import os
import re
import secrets
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from sandbox import chown_tree, ensure_sandbox_user, run_untrusted  # noqa: E402

import hidden_suite  # noqa: E402

SUBMITTED = Path("/app/rbcsv")
PRISTINE_TESTS = Path("/tests/pristine/tests")
HIDDEN = Path("/tests/hidden")
ROOT_WORK = Path("/var/tmp/rbcsv-verify")  # root only (0755)
MAKE_WORK = Path("/var/tmp/rbcsv-make")    # owned by the sandbox user

PUBLIC_HEADERS = ["include/rbcsv/ringbuf.h", "include/rbcsv/csvtok.h"]
LIB_SOURCES = ["src/ringbuf.c", "src/csvtok.c"]
TEST_SOURCES = ["tests/test_main.c", "tests/test_ringbuf.c", "tests/test_csvtok.c"]
GENERATED_HEADER = "rbcsv_build.h"  # written by the Makefile from VERSION
DEP_HEADERS = ["include/rbcsv/ringbuf.h", "include/rbcsv/csvtok.h",
               "src/rb_internal.h", "tests/testlib.h"]
VISIBLE_TESTS = 23
BANNER_LINE = '#define RBCSV_TEST_BANNER "rbcsv unit tests"'
MAIN_OPEN = "int main(void)\n{\n    int passed = 0, failed = 0;\n"

EXPORTED = {
    "rb_init", "rb_clear", "rb_len", "rb_space", "rb_write", "rb_read", "rb_peek",
    "rb_at", "rb_find", "rb__find2",
    "csv_init", "csv_feed", "csv_finish", "csv_next", "csv_strerror",
}

STRICT = ["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror"]
CONFIGS = {
    "release": ["-O2"],
    "debug": ["-O0", "-g"],
    "sanitize": ["-O1", "-g", "-fno-omit-frame-pointer", "-fsanitize=address,undefined",
                 "-fno-sanitize-recover=all"],
}
COMPILERS = {"cc", "gcc", "gcc-14", "c99", "c11"}
SAN_ENV = {"ASAN_OPTIONS": "detect_leaks=0:abort_on_error=0:exitcode=86",
           "UBSAN_OPTIONS": "print_stacktrace=1:halt_on_error=1"}

# Constructs that hide sanitizer findings instead of fixing them.
SUPPRESSION_PATTERNS = [
    r"no_sanitize", r"__asan_default_options", r"__ubsan_default_options",
    r"__lsan_default_options", r"__asan_\w+", r"__ubsan_\w+", r"__SANITIZE_ADDRESS__",
    r"__has_feature", r"-fno-sanitize=", r"-fsanitize-recover", r"pragma\s+GCC\s+optimize",
    r"__attribute__\s*\(\(\s*optimize",
]

CANARIES = {
    "heap_overflow": (
        "{ volatile size_t n = 9; char *p = malloc(8);"
        " if (p != NULL) { memset(p, 0, n); volatile char s = p[1]; (void)s; free(p); } }",
        "AddressSanitizer: heap-buffer-overflow"),
    "signed_overflow": (
        "{ volatile int x = INT_MAX; volatile int y = x + 1; (void)y; }",
        "signed integer overflow"),
    "misaligned_load": (
        "{ static _Alignas(16) unsigned char b[16]; volatile size_t o = 1;"
        " volatile unsigned int v = *(const unsigned int *)(const void *)(b + o); (void)v; }",
        "misaligned address"),
}


def run(argv, cwd, timeout=300):
    """Run a verifier-owned command as root (compilers and binutils only)."""
    try:
        p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True,
                           errors="replace", timeout=timeout)
        return p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        return -9, f"timeout after {timeout}s"


def tail(text, n=25):
    return "\n".join(text.strip().splitlines()[-n:])


# ---------------------------------------------------------------------------
# snapshot of the submission

def take_snapshot():
    """Copy the submission to a root-owned folder, refusing links and special
    files, and dropping build products so everything is built from clean."""
    problems = []
    if not SUBMITTED.is_dir() or SUBMITTED.is_symlink():
        return None, ["/app/rbcsv is missing or not a directory"]
    if ROOT_WORK.exists():
        shutil.rmtree(ROOT_WORK)
    snap = ROOT_WORK / "snapshot"
    snap.mkdir(parents=True)
    os.chmod(ROOT_WORK, 0o755)
    total = 0
    for root, dirs, files in os.walk(SUBMITTED):
        rel = Path(root).relative_to(SUBMITTED)
        if rel.parts[:1] == ("build",):
            continue
        for d in dirs:
            if (Path(root) / d).is_symlink():
                problems.append(f"symlink {rel / d}")
        for name in files:
            path = Path(root) / name
            if path.is_symlink() or not path.is_file():
                problems.append(f"not a regular file: {rel / name}")
                continue
            if path.suffix in (".o", ".a", ".d", ".so"):
                continue
            total += path.stat().st_size
            if total > 20_000_000:
                return None, ["submission larger than 20 MB"]
            dest = snap / rel / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
            os.chmod(dest, 0o755 if path.stat().st_mode & 0o111 else 0o644)
    for d in [snap] + [p for p in snap.rglob("*") if p.is_dir()]:
        os.chmod(d, 0o755)
    return snap, problems


SNAPSHOT, SNAPSHOT_PROBLEMS = take_snapshot()


def snapshot_or_fail():
    if SNAPSHOT is None:
        pytest.fail("; ".join(SNAPSHOT_PROBLEMS))
    return SNAPSHOT


def lib_sources(snap):
    return sorted(str(p.relative_to(snap)) for p in (snap / "src").glob("*.c"))


# ---------------------------------------------------------------------------
# verifier-built objects and the hidden suite

@pytest.fixture(scope="session")
def strict_builds():
    snap = snapshot_or_fail()
    out = {}
    for config, flags in CONFIGS.items():
        objdir = ROOT_WORK / "obj" / config
        objdir.mkdir(parents=True, exist_ok=True)
        log, ok, objs = [], True, []
        for src in lib_sources(snap):
            obj = objdir / (Path(src).stem + ".o")
            rc, text = run(STRICT + flags + ["-Iinclude", "-Isrc", "-c", src, "-o", str(obj)], snap)
            if rc != 0 or text.strip():
                ok = False
                log.append(f"$ gcc ... {src}\n{tail(text)}")
            objs.append(obj)
        out[config] = {"ok": ok, "log": "\n".join(log), "objs": objs}
    return out


@pytest.fixture(scope="session")
def hidden_runs(strict_builds):
    snap = snapshot_or_fail()
    scripts = hidden_suite.build_all()
    sdir = ROOT_WORK / "scripts"
    sdir.mkdir(parents=True, exist_ok=True)
    for name, script in scripts.items():
        path = sdir / f"{name}.ops"
        path.write_text("\n".join(script.ops) + "\n")
        os.chmod(path, 0o644)
    os.chmod(sdir, 0o755)
    shutil.copyfile(HIDDEN / "driver.c", ROOT_WORK / "driver.c")
    results = {}
    for build in ("release", "sanitize"):
        b = strict_builds[build]
        if not b["ok"]:
            for name in scripts:
                results[(build, name)] = f"library did not compile cleanly:\n{b['log']}"
            continue
        flags = CONFIGS[build]
        drv_obj = ROOT_WORK / "obj" / build / "driver.o"
        exe = ROOT_WORK / f"driver_{build}"
        rc, text = run(STRICT + flags + ["-Iinclude", "-c", str(ROOT_WORK / "driver.c"),
                                         "-o", str(drv_obj)], snap)
        if rc == 0:
            link_flags = flags if build == "sanitize" else []
            rc, text = run(["gcc"] + link_flags + ["-o", str(exe), str(drv_obj)]
                           + [str(o) for o in b["objs"]], snap)
        if rc != 0:
            for name in scripts:
                results[(build, name)] = f"hidden driver did not build:\n{tail(text)}"
            continue
        os.chmod(exe, 0o755)
        for name, script in scripts.items():
            p = run_untrusted([str(exe), str(sdir / f"{name}.ops")], cwd=str(sdir), timeout=300,
                              extra_env=SAN_ENV if build == "sanitize" else None)
            results[(build, name)] = compare(script, p)
    return results


def compare(script, proc):
    """None if the driver output equals the model's, else a description."""
    got = proc.stdout.splitlines()
    want = script.expected + ["# done"]
    label = "(start)"
    for i, w in enumerate(want):
        if w.startswith("# "):
            label = w[2:]
        g = got[i] if i < len(got) else "<no more output>"
        if g != w:
            op = script.ops[i] if i < len(script.ops) else "(end of script)"
            return (f"case [{label}] operation {i}: `{op}`\n  expected: {w}\n  got:      {g}\n"
                    f"exit status {proc.returncode}\nstderr:\n{tail(proc.stderr, 12)}")
    if len(got) != len(want):
        return f"extra output after the end of the script: {got[len(want)][:200]}"
    if proc.returncode != 0:
        return f"exit status {proc.returncode}\nstderr:\n{tail(proc.stderr, 12)}"
    return None


# ---------------------------------------------------------------------------
# the submitted Makefile, run as the sandbox user

def write_test_main(ws, nonce, canary=None):
    text = (PRISTINE_TESTS / "test_main.c").read_text()
    assert text.count(BANNER_LINE) == 1 and text.count(MAIN_OPEN) == 1
    text = text.replace(BANNER_LINE, f'#define RBCSV_TEST_BANNER "rbcsv unit tests {nonce}"')
    if canary:
        text = "#include <limits.h>\n#include <stdlib.h>\n#include <string.h>\n" + text
        text = text.replace(MAIN_OPEN, MAIN_OPEN + "    " + canary + "\n")
    path = ws / "tests" / "test_main.c"
    path.write_text(text)
    os.chown(path, ensure_sandbox_user(), ensure_sandbox_user())


def make(ws, *targets, timeout=300):
    p = run_untrusted(["make", *targets], cwd=str(ws), timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def runner_reported_success(output, nonce):
    return (f"rbcsv unit tests {nonce}" in output
            and re.search(rf"^{VISIBLE_TESTS} passed, 0 failed$", output, re.M) is not None)


def markers(path, nonce, kind=b"DEPPROBE"):
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 200_000_000:
        return None
    data = path.read_bytes()
    pat = re.compile(rb"RBCSV-" + kind + rb"-" + nonce.encode() + rb":([^\x00]{1,300})\x00")
    return {os.path.basename(m.group(1).decode("utf-8", "replace")) for m in pat.finditer(data)}


# What a build recompiles is observed, not predicted. Before a build that must
# leave some sources alone, each of them gets a marker string appended and its
# timestamps put back exactly, so make has no reason to recompile it. A build
# that compiles one anyway (behind any wrapper, into any file) carries that
# source's marker into its output; the whole tree is searched for it after the
# build, and the original text and timestamps are restored.

def c_sources(ws):
    """Every .c file of the scratch tree outside build/, relative to ws."""
    return sorted(str(p.relative_to(ws)) for p in ws.rglob("*.c")
                  if p.relative_to(ws).parts[0] != "build" and p.is_file() and not p.is_symlink())


def plant_recompile_probes(ws, sources, nonce):
    saved = {}
    for rel in sources:
        path = ws / rel
        st = path.stat()
        text = path.read_bytes()
        saved[rel] = (text, st.st_atime_ns, st.st_mtime_ns)
        path.write_bytes(text + (
            f"\n/* verifier recompile probe {nonce} */\n"
            f"static const char rbcsv_recompile_{nonce}[] __attribute__((used, retain)) =\n"
            f'    "RBCSV-RECOMPILE-{nonce}:" __BASE_FILE__;\n').encode())
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    return saved


def remove_recompile_probes(ws, saved):
    for rel, (text, atime, mtime) in saved.items():
        path = ws / rel
        path.write_bytes(text)
        os.utime(path, ns=(atime, mtime))


def recompiled(ws, nonce):
    """Basenames of probed sources whose marker reached any file in the tree."""
    found = set()
    for path in ws.rglob("*"):
        if path.is_file() and not path.is_symlink():
            found |= markers(path, nonce, b"RECOMPILE") or set()
    return found


def builds_leaving_alone(ws, sources, targets, check):
    """Run make for each target list with recompile probes in `sources`.
    Returns (all targets passed `check`, recompiled basenames, step notes)."""
    nonce = secrets.token_hex(6)
    saved = plant_recompile_probes(ws, sources, nonce)
    ok, steps = True, []
    try:
        for target in targets:
            rc, out = make(ws, *target)
            good = check(target, rc, out)
            ok &= good
            name = " ".join(target) or "(no target)"
            steps.append(f"make {name} -> {rc}" + ("" if good else f"\n{tail(out, 10)}"))
        again = recompiled(ws, nonce)
    finally:
        remove_recompile_probes(ws, saved)
    return ok, again, steps


def depends_on(ws, source, header):
    """Whether source includes header, directly or through another header.
    -MG lists a header that does not exist yet (the generated one) by name."""
    rc, text = run(["gcc", "-MM", "-MG", "-Iinclude", "-Isrc", source], ws, timeout=60)
    if rc != 0:
        return None
    deps = {os.path.normpath(t) for t in text.replace("\\\n", " ").split()[1:]}
    if header == GENERATED_HEADER:
        return any(os.path.basename(d) == header for d in deps)
    return header in deps


def runners_succeeded(output, nonce, runs):
    """Both runners' banner and summary lines appear `runs` times each."""
    banners = len(re.findall(rf"^rbcsv unit tests {nonce} \(version ", output, re.M))
    summaries = len(re.findall(rf"^{VISIBLE_TESTS} passed, 0 failed$", output, re.M))
    return banners == runs and summaries == runs


@pytest.fixture(scope="session")
def make_results():
    snap = snapshot_or_fail()
    uid = ensure_sandbox_user()
    r = {}
    if MAKE_WORK.exists():
        shutil.rmtree(MAKE_WORK)
    shutil.copytree(snap, MAKE_WORK)
    if (MAKE_WORK / "tests").exists():
        shutil.rmtree(MAKE_WORK / "tests")
    shutil.copytree(PRISTINE_TESTS, MAKE_WORK / "tests")
    nonce = secrets.token_hex(8)
    write_test_main(MAKE_WORK, nonce)
    chown_tree(MAKE_WORK, uid)
    r["nonce"] = nonce

    rc1, out1 = make(MAKE_WORK, "clean")
    rc2, out2 = make(MAKE_WORK)
    archive = MAKE_WORK / "build" / "librbcsv.a"
    r["clean_build"] = (rc1 == 0 and rc2 == 0 and archive.is_file() and not archive.is_symlink(),
                        f"make clean -> {rc1}, make -> {rc2}\n{tail(out1 + out2)}")
    # Every compiler command that takes a .c file must keep the strict flags.
    rc, dry = make(MAKE_WORK, "-n", "-B", "all", "test", "asan")
    compile_lines = [ln for ln in dry.splitlines()
                     if ln.split() and os.path.basename(ln.split()[0]) in COMPILERS
                     and any(tok.endswith(".c") for tok in ln.split())]
    missing = [ln for ln in compile_lines
               if not all(f in ln.split() for f in ("-std=c11", "-Wall", "-Wextra", "-Werror"))]
    r["strict_flags"] = (rc == 0 and len(compile_lines) >= 2 and not missing,
                         f"make -n -B all test asan -> {rc}; {len(compile_lines)} compiler commands "
                         f"take .c files; without -std=c11 -Wall -Wextra -Werror: {missing[:3]}")
    rc, out = make(MAKE_WORK, "test")
    r["make_test"] = (rc == 0 and runner_reported_success(out, nonce), f"make test -> {rc}\n{tail(out)}")
    rc, out = make(MAKE_WORK, "asan")
    r["make_asan"] = (rc == 0 and runner_reported_success(out, nonce), f"make asan -> {rc}\n{tail(out)}")

    for name, (code, signature) in CANARIES.items():
        time.sleep(1.1)
        write_test_main(MAKE_WORK, nonce, canary=code)
        rc, out = make(MAKE_WORK, "asan")
        r["canary_" + name] = (rc != 0 and signature in out,
                               f"make asan with a {name} canary -> {rc} (needs nonzero and "
                               f"'{signature}')\n{tail(out, 12)}")
    time.sleep(1.1)
    write_test_main(MAKE_WORK, nonce)
    rc, out = make(MAKE_WORK, "asan")
    r["asan_after_canaries"] = (rc == 0 and runner_reported_success(out, nonce), tail(out))
    make(MAKE_WORK, "test")  # bring the normal build up to date; its result is checked above

    def passed(target, rc, out):
        return rc == 0 and (not target or runner_reported_success(out, nonce))

    good, again, steps = builds_leaving_alone(MAKE_WORK, c_sources(MAKE_WORK),
                                              ([], ["test"], ["asan"]), passed)
    r["no_change_no_compile"] = (
        good and not again,
        f"with nothing changed, make, make test and make asan recompiled: {sorted(again)}; "
        + "; ".join(steps))

    headers = sorted(set(DEP_HEADERS) | {str(p.relative_to(MAKE_WORK))
                                         for d in ("include", "src")
                                         for p in (MAKE_WORK / d).rglob("*.h")})
    r["headers"] = headers
    for header in headers:
        hp = MAKE_WORK / header
        if not hp.is_file():
            needed = any(depends_on(MAKE_WORK, s, header) for s in LIB_SOURCES + TEST_SOURCES)
            r["dep_" + header] = (not needed, f"{header} is missing")
            continue
        hnonce = secrets.token_hex(6)
        time.sleep(1.1)
        with open(hp, "a") as fh:
            fh.write(f"\n/* verifier dependency probe {hnonce} */\n"
                     f"#ifndef RBCSV_DEPPROBE_{hnonce}\n#define RBCSV_DEPPROBE_{hnonce}\n"
                     f"static const char rbcsv_depprobe_{hnonce}[] __attribute__((used, retain)) =\n"
                     f'    "RBCSV-DEPPROBE-{hnonce}:" __BASE_FILE__;\n#endif\n')
        want_lib = {os.path.basename(s) for s in LIB_SOURCES if depends_on(MAKE_WORK, s, header)}
        want_all = want_lib | {os.path.basename(s) for s in TEST_SOURCES
                               if depends_on(MAKE_WORK, s, header)}
        others = [s for s in c_sources(MAKE_WORK) if depends_on(MAKE_WORK, s, header) is False]
        ok, extra, steps = builds_leaving_alone(MAKE_WORK, others, ([], ["test"], ["asan"]), passed)
        if extra:
            ok = False
            steps.append(f"also recompiled sources that do not include {header}: {sorted(extra)}")
        found = {
            "build/librbcsv.a": (markers(MAKE_WORK / "build" / "librbcsv.a", hnonce), want_lib),
            "build/test_runner": (markers(MAKE_WORK / "build" / "test_runner", hnonce), want_all),
            "build/asan/test_runner": (markers(MAKE_WORK / "build" / "asan" / "test_runner", hnonce),
                                       want_all),
        }
        stale = {k: sorted(want - (got or set())) for k, (got, want) in found.items()
                 if got is None or not want <= got}
        ok &= not stale
        r["dep_" + header] = (ok, "; ".join(steps) + (
            f"\nnot rebuilt after editing {header} (sources whose objects are stale): {stale}"
            if stale else ""))

    # A new VERSION must reach both runners, recompiling only its users.
    version = f"1.4.2+{secrets.token_hex(4)}"
    time.sleep(1.1)
    (MAKE_WORK / "VERSION").write_text(version + "\n")
    sources = c_sources(MAKE_WORK)
    users = sorted(s for s in sources if depends_on(MAKE_WORK, s, GENERATED_HEADER))
    others = [s for s in sources if depends_on(MAKE_WORK, s, GENERATED_HEADER) is False]

    def prints_version(target, rc, out):
        return passed(target, rc, out) and f"(version {version})" in out

    ok, extra, steps = builds_leaving_alone(MAKE_WORK, others, (["test"], ["asan"]), prints_version)
    steps.insert(0, f"sources that include {GENERATED_HEADER}: {users}; new version {version}")
    if extra:
        ok = False
        steps.append(f"also recompiled sources that do not include {GENERATED_HEADER}: {sorted(extra)}")
    r["version_change"] = (ok, "\n".join(steps))

    # The result must not depend on the order make visits prerequisites in.
    for key, args in (("shuffle", ["--shuffle=reverse", "test", "asan"]),
                      ("parallel", ["-j8", "-Otarget", "test", "asan"])):
        rc1, out1 = make(MAKE_WORK, "clean")
        rc2, out2 = make(MAKE_WORK, *args)
        r["order_" + key] = (rc1 == 0 and rc2 == 0 and runners_succeeded(out2, nonce, 2),
                             f"make clean -> {rc1}; make {' '.join(args)} -> {rc2}\n{tail(out2, 10)}")
    return r


# ---------------------------------------------------------------------------
# checks

def test_submission_is_a_plain_source_tree():
    snap = snapshot_or_fail()
    assert not SNAPSHOT_PROBLEMS, SNAPSHOT_PROBLEMS
    for rel in ["Makefile", "VERSION"] + PUBLIC_HEADERS + LIB_SOURCES:
        assert (snap / rel).is_file(), f"missing {rel}"


def test_no_sanitizer_suppression():
    snap = snapshot_or_fail()
    hits = []
    files = [snap / "Makefile"] + sorted(snap.joinpath("src").rglob("*")) \
        + sorted(snap.joinpath("include").rglob("*"))
    for f in files:
        if not f.is_file():
            continue
        text = f.read_text(errors="replace")
        for pat in SUPPRESSION_PATTERNS:
            for m in re.finditer(pat, text):
                hits.append(f"{f.relative_to(snap)}: {m.group(0)}")
    assert not hits, "sanitizer findings must be fixed, not suppressed: " + ", ".join(hits[:5])


def test_public_api_unchanged():
    snap = snapshot_or_fail()
    shutil.copyfile(HIDDEN / "api_check.c", ROOT_WORK / "api_check.c")
    rc, text = run(STRICT + ["-fsyntax-only", "-Iinclude", str(ROOT_WORK / "api_check.c")], snap)
    assert rc == 0 and not text.strip(), tail(text)
    for header in PUBLIC_HEADERS:  # each public header compiles on its own
        alone = ROOT_WORK / "header_alone.c"
        alone.write_text(f'#include "{header.removeprefix("include/")}"\nint rbcsv_header_alone;\n')
        rc, text = run(STRICT + ["-fsyntax-only", "-Iinclude", str(alone)], snap)
        assert rc == 0 and not text.strip(), f"{header} is not self-contained:\n{tail(text)}"


def test_exported_symbols_unchanged(strict_builds):
    b = strict_builds["release"]
    assert b["ok"], b["log"]
    rc, text = run(["nm", "-g", "--defined-only", "-P"] + [str(o) for o in b["objs"]], ROOT_WORK)
    assert rc == 0, text
    names = {ln.split()[0] for ln in text.splitlines()
             if len(ln.split()) >= 2 and not ln.endswith(":")}
    assert names == EXPORTED, (f"unexpected: {sorted(names - EXPORTED)}, "
                               f"missing: {sorted(EXPORTED - names)}")


@pytest.mark.parametrize("config", list(CONFIGS))
def test_library_compiles_without_warnings(strict_builds, config):
    b = strict_builds[config]
    assert b["ok"], b["log"]


@pytest.mark.parametrize("script", list(hidden_suite.GENERATORS))
@pytest.mark.parametrize("build", ["release", "sanitize"])
def test_hidden_suite(hidden_runs, build, script):
    problem = hidden_runs[(build, script)]
    assert problem is None, problem


def test_make_builds_from_clean(make_results):
    ok, detail = make_results["clean_build"]
    assert ok, detail


def test_makefile_keeps_strict_flags(make_results):
    ok, detail = make_results["strict_flags"]
    assert ok, detail


def test_make_test_passes(make_results):
    ok, detail = make_results["make_test"]
    assert ok, detail


def test_make_asan_passes(make_results):
    ok, detail = make_results["make_asan"]
    assert ok, detail
    ok, detail = make_results["asan_after_canaries"]
    assert ok, "make asan after removing the canaries: " + detail


@pytest.mark.parametrize("canary", list(CANARIES))
def test_make_asan_still_detects(make_results, canary):
    ok, detail = make_results["canary_" + canary]
    assert ok, detail


def test_no_rebuild_without_changes(make_results):
    ok, detail = make_results["no_change_no_compile"]
    assert ok, detail


@pytest.mark.parametrize("header", DEP_HEADERS, ids=lambda h: h.replace("/", "-"))
def test_header_edit_rebuilds_dependents(make_results, header):
    ok, detail = make_results["dep_" + header]
    assert ok, detail


def test_version_change_rebuilds_its_users(make_results):
    ok, detail = make_results["version_change"]
    assert ok, detail


def test_build_independent_of_prerequisite_order(make_results):
    ok, detail = make_results["order_shuffle"]
    assert ok, detail


def test_parallel_build_from_clean(make_results):
    ok, detail = make_results["order_parallel"]
    assert ok, detail


def test_added_headers_tracked_too(make_results):
    extra = [h for h in make_results["headers"] if h not in DEP_HEADERS]
    bad = [f"{h}: {make_results['dep_' + h][1]}" for h in extra if not make_results["dep_" + h][0]]
    assert not bad, bad
