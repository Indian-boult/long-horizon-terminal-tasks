#!/usr/bin/env python3
"""Build the `cadence` git repository used by the git-regression-hunt task.

The history is deterministic: file contents, authors, dates and messages are
all fixed here, so the commit hashes are identical on every machine and git
version. Runs in a Docker build stage; only the resulting repository is copied
into the task image, never this generator.

  build_repo.py --out DIR [--verify] [--truth-out FILE] [--cases-out FILE]

--verify checks the properties the task depends on (see verify()): exactly one
first bad commit, monotone bug behaviour, the visible test suite status of
every commit after v1.4.0, and that `git bisect run` lands on the right commit
only when import failures are skipped. --truth-out and --cases-out write the
ground truth and the hidden behaviour cases used by the task's tests/.
"""

import argparse
import datetime
import io
import json
import os
import random
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import content  # noqa: E402
import pools  # noqa: E402

SEED = 20250106
TOTAL_COMMITS = 200
GOOD_TAG = "v1.4.0"
BASE_TIME = 1736154000  # 2025-01-06 09:00:00 UTC
STEP_SECONDS = 133920   # 1.55 days

AUTHORS = {
    "mira": ("Mira Okafor", "mira@cadence.example", "+0100"),
    "tomasz": ("Tomasz Wilde", "tomasz@cadence.example", "+0100"),
    "ines": ("Ines Varga", "ines@cadence.example", "-0500"),
    "dev": ("Dev Raman", "dev@cadence.example", "+0530"),
}

# Positions (1-based commit numbers on main) of the commits the task is built on.
POS = {
    "good_release": 62,      # v1.4.0
    "casefold": 66,          # decoy: lower() -> casefold() in the text helper, same results
    "ignorecase_drop": 93,   # decoy: drops a redundant regex flag, behaviour unchanged
    "format_bug": 98,        # decoy bug in format_duration, caught by the visible tests
    "format_fix": 101,
    "import_cycle": 113,     # formatting <-> schedules import cycle (package cannot be imported)
    "transient_break": 127,  # up-front character check rejects uppercase: reported inputs break...
    "transient_fix": 133,    # ...and work again once the check is removed for an unrelated reason
    "first_bad": 141,        # the regression present at HEAD: the text helper stops case folding
    "helper_move": 147,      # textutil.py -> _internal/text.py with import rewrites
    "iso": 153,
    "syntax_error": 170,     # formatting.py does not compile
}

REGRESSION_PROBES = ["2H", "1H 30M", "45 MIN", "1 Hour", "3 DAYS 4 HRS", "90S", "10 Seconds", "1D2H3M4S"]


def initial_state():
    return {
        "version": "0.1.0.dev0",
        "pkg": {"durations": False, "formatting": False, "schedules": False, "cli": False},
        "dur": {"space": False, "days": False, "weeks": False, "long_names": False, "abbrevs": False,
                "normalize": "strip", "ignorecase": True, "typecheck": False, "errors": 0, "doc": 0,
                "var": "total", "hints": False, "lookup": "in", "iso": False, "negative": False,
                "charcheck": False},
        "tx": {"exists": False, "path": "textutil", "fold": "lower", "nfkc": False},
        "fmt": {"long": False, "max_units": False, "negative": False, "loop": "divmod",
                "syntax_error": False, "format_schedule": None},
        "sch": {"daily": False, "weekdays": False, "describe": False, "normalize": False, "ignorecase": True},
        "cli": {"next": False},
        "tests": {k: [] for k in ("dur_cases", "dur_invalid", "iso_cases", "neg_cases",
                                  "fmt_cases", "sch_cases", "cli_cases", "tx_cases")},
        "readme": {},
        "faq": [], "examples": [], "recipes": {}, "misc": {},
        "changelog": [["Unreleased", []]],
        "gitignore": ["__pycache__/", "*.pyc", "*.egg-info/", "build/", "dist/"],
        "pyproject_extra": [],
    }


def note(s, text):
    if s["changelog"][0][0] != "Unreleased":
        s["changelog"].insert(0, ["Unreleased", []])
    s["changelog"][0][1].append(text)


def release(version):
    def apply(s, ctx):
        assert s["changelog"][0][0] == "Unreleased" and s["changelog"][0][1], version
        s["changelog"][0][0] = f"{version} ({ctx['date']})"
        s["changelog"].insert(0, ["Unreleased", []])
        s["version"] = version
    return apply


def setflags(group, **flags):
    def apply(s, ctx=None):
        for k, v in flags.items():
            s[group][k] = v
    return apply


def chain(*fns):
    def apply(s, ctx):
        for fn in fns:
            fn(s, ctx)
    return apply


def with_note(text, fn):
    def apply(s, ctx):
        fn(s, ctx)
        note(s, text)
    return apply


def add_tests(key, items):
    def apply(s, ctx=None):
        s["tests"][key].extend(items)
    return apply


# --------------------------------------------------------------------------
# Key commits: (author, subject, body, mutate)
# --------------------------------------------------------------------------

def key_commits():
    k = {}

    def init(s, ctx):
        pass  # the skeleton is LICENSE, README, pyproject, .gitignore and an empty package
    k[1] = ("mira", "Initial project skeleton", "", init)
    k[2] = ("mira", "Add parse_duration for s, m and h units", "",
            with_note("New: parse_duration() for `s`, `m` and `h` units.",
                      chain(setflags("pkg", durations=True))))
    k[3] = ("mira", "Add pytest configuration and first duration tests", "",
            chain(add_tests("dur_cases", [("90s", 90), ("2m", 120), ("1h", 3600), ("1h30m", 5400)]),
                  add_tests("dur_invalid", ["", "abc", "10", "5x"])))
    k[6] = ("tomasz", "Add the day unit", "",
            with_note("New: `d` unit (one day).", chain(setflags("dur", days=True),
                                                        add_tests("dur_cases", [("2d", 172800)]))))
    k[8] = ("mira", "Add format_duration", "",
            with_note("New: format_duration() turns seconds back into text.",
                      chain(setflags("pkg", formatting=True),
                            add_tests("fmt_cases", [(0, {}, "0s"), (59, {}, "59s"), (3600, {}, "1h"),
                                                    (5400, {}, "1h 30m"), (90061, {}, "1d 1h 1m 1s")]))))
    k[10] = ("mira", "Release 0.1.0", "", release("0.1.0"))
    k[12] = ("tomasz", "Allow spaces between the number and the unit", "",
             with_note("parse_duration accepts a space between a number and its unit (`1 h`).",
                       chain(setflags("dur", space=True), add_tests("dur_cases", [("5 m", 300)]))))
    k[15] = ("ines", "Accept long unit names", "",
             with_note("parse_duration accepts long unit names such as `hours` and `minute`.",
                       chain(setflags("dur", long_names=True),
                             add_tests("dur_cases", [("2 hours", 7200), ("1 minute 5 seconds", 65)]))))
    k[18] = ("mira", "Add parse_schedule with every <duration>", "",
             with_note("New: parse_schedule() and Schedule.next_after() for `every <duration>`.",
                       chain(setflags("pkg", schedules=True),
                             add_tests("sch_cases", [("every 90m", "2025-03-01T10:00:00", "2025-03-01T10:30:00"),
                                                     ("every 2h", "2025-03-01T10:00:00", "2025-03-01T12:00:00")]))))
    k[21] = ("mira", "Add daily schedules", "",
             with_note("parse_schedule accepts `daily at HH:MM`.",
                       chain(setflags("sch", daily=True),
                             add_tests("sch_cases", [("daily at 09:30", "2025-03-01T10:00:00",
                                                      "2025-03-02T09:30:00")]))))
    k[23] = ("dev", "Fix uppercase unit names",
             "The token pattern already ignored case, but the unit lookup did not, so\n"
             "parse_duration(\"2H\") raised ValueError. Add a normalize_text() helper\n"
             "that trims, collapses whitespace and lowercases, and parse input through it.\n\n"
             "Closes #12.",
             with_note("Fixed: unit names are case-insensitive (`2H` used to raise ValueError).",
                       chain(setflags("dur", normalize="helper"), setflags("tx", exists=True),
                             add_tests("tx_cases", [("  1h \t 30m ", "1h 30m"), ("every\n2h", "every 2h"),
                                                    ("", "")]))))
    k[25] = ("mira", "Release 1.0.0", "", release("1.0.0"))
    k[28] = ("ines", "Add long style to format_duration", "",
             with_note('format_duration(..., style="long") spells out unit names.',
                       chain(setflags("fmt", long=True),
                             add_tests("fmt_cases", [(5400, {"style": "long"}, "1 hour 30 minutes")]))))
    k[31] = ("tomasz", "Reject non-string input with TypeError", "",
             with_note("parse_duration raises TypeError for non-string input instead of AttributeError.",
                       setflags("dur", typecheck=True)))
    k[34] = ("dev", "Add a command line interface", "",
             with_note("New: `python -m cadence parse|format`.",
                       chain(setflags("pkg", cli=True),
                             add_tests("cli_cases", [(("parse", "1h 30m"), "5400"),
                                                     (("format", "5400"), "1h 30m")]))))
    k[36] = ("mira", "Release 1.1.0", "", release("1.1.0"))
    k[39] = ("tomasz", "Add sec, min and hr abbreviations", "",
             with_note("parse_duration accepts `sec`, `secs`, `min`, `mins`, `hr` and `hrs`.",
                       chain(setflags("dur", abbrevs=True), add_tests("dur_cases", [("15 min", 900)]))))
    k[42] = ("mira", "Add weekday schedules", "",
             with_note("parse_schedule accepts `weekdays at HH:MM`.",
                       chain(setflags("sch", weekdays=True),
                             add_tests("sch_cases", [("weekdays at 08:00", "2025-03-01T10:00:00",
                                                      "2025-03-03T08:00:00")]))))
    k[43] = ("mira", "Normalize schedule text with normalize_text",
             "parse_schedule now goes through the same helper as parse_duration, so the\n"
             "keyword patterns no longer need their own IGNORECASE flag.",
             setflags("sch", normalize=True, ignorecase=False))
    k[45] = ("mira", "Release 1.2.0", "", release("1.2.0"))
    k[48] = ("ines", "Add max_units to format_duration", "",
             with_note("format_duration(..., max_units=N) keeps only the N largest units.",
                       chain(setflags("fmt", max_units=True),
                             add_tests("fmt_cases", [(5400, {"max_units": 1}, "1h")]))))
    k[51] = ("tomasz", "Quote the offending text in parse_duration errors", "",
             with_note("parse_duration error messages quote the part that could not be parsed.",
                       setflags("dur", errors=1)))
    k[54] = ("mira", "Release 1.3.0", "", release("1.3.0"))
    k[57] = ("dev", "Add a next command to the command line", "",
             with_note("New: `python -m cadence next <schedule> --after <datetime>`.",
                       chain(setflags("cli", next=True),
                             add_tests("cli_cases", [(("next", "daily at 09:30", "--after", "2025-03-01T10:00"),
                                                      "2025-03-02T09:30:00")]))))
    k[59] = ("mira", "Describe schedules with format_duration in repr", "",
             with_note("Schedule has describe() and a readable repr.", setflags("sch", describe=True)))
    k[62] = ("mira", "Release 1.4.0", "", release("1.4.0"))

    # ---- after v1.4.0 -------------------------------------------------------
    k[POS["casefold"]] = ("tomasz", "Use str.casefold in normalize_text",
                          "casefold() is the documented way to compare text without case; lower()\n"
                          "misses a few non-ASCII letters.",
                          setflags("tx", fold="casefold"))
    k[67] = ("ines", "Document accepted syntax in parse_duration docstring", "", setflags("dur", doc=1))
    k[74] = ("tomasz", "Rename accumulator in parse_duration", "", setflags("dur", var="seconds"))
    k[POS["ignorecase_drop"]] = (
        "tomasz", "Drop redundant IGNORECASE flag from the duration token pattern",
        "parse_duration receives case-folded text from normalize_text, so the flag\nnever changed a result.",
        setflags("dur", ignorecase=False))
    k[POS["format_bug"]] = ("dev", "Skip units larger than the remaining value in format_duration", "",
                            setflags("fmt", loop="gt"))
    k[POS["format_fix"]] = ("ines", "Fix format_duration for exact unit multiples",
                            "format_duration(3600) returned \"60m\" since the previous loop change.",
                            setflags("fmt", loop="ge"))
    k[108] = ("tomasz", "List known units in parse_duration errors", "",
              with_note("Unknown-unit errors list the accepted unit names.", setflags("dur", errors=2)))
    p = POS["import_cycle"]
    k[p] = ("mira", "Add format_schedule helper", "",
            with_note("New: format_schedule() describes a Schedule in words.",
                      setflags("fmt", format_schedule="top")))
    k[p + 1] = ("mira", "Break import cycle between formatting and schedules", "",
                setflags("fmt", format_schedule="local"))
    k[121] = ("tomasz", "Add type hints to parse_duration", "", setflags("dur", hints=True))
    k[POS["transient_break"]] = (
        "dev", "Reject unexpected characters before parsing a duration",
        "Fail fast with one clear message instead of a gap error from the middle of\nthe token loop.",
        chain(setflags("dur", charcheck=True), add_tests("dur_invalid", ["1h!", "2h;"])))
    k[POS["transient_fix"]] = (
        "ines", "Remove the separate character check from parse_duration",
        "The token loop already reports unexpected text, and the extra check quoted\n"
        "the input in a different format from every other error. One error path is\n"
        "easier to test.",
        setflags("dur", charcheck=False))
    k[POS["first_bad"]] = (
        "dev", "Accept fullwidth unit names",
        "Input pasted from CJK documents often uses fullwidth forms such as \"１ｈ\".\n"
        "normalize_text now applies NFKC, which maps them to their ASCII\n"
        "equivalents before either parser sees the text.",
        with_note("New: parse_duration and parse_schedule accept fullwidth letters and digits "
                  "(`１ｈ ３０ｍ` is 5400); input is NFKC-normalized before parsing.",
                  chain(setflags("tx", nfkc=True, fold=None),
                        add_tests("tx_cases", [("１ｈ ３０ｍ", "1h 30m")]),
                        add_tests("dur_cases", [("１ｈ ３０ｍ", 5400)]))))
    k[POS["helper_move"]] = (
        "mira", "Move text helpers into cadence._internal",
        "textutil was never meant to be public. Move it to cadence._internal.text\n"
        "and update the imports; no behaviour change.",
        with_note("Internal: the text helpers moved from `cadence.textutil` to `cadence._internal.text`.",
                  setflags("tx", path="_internal")))
    k[POS["iso"]] = ("ines", "Accept ISO 8601 durations in parse_duration", "",
                     with_note("New: parse_duration accepts ISO 8601 durations with uppercase designators "
                               "(`PT1H30M`, `P1DT2H`, `PT45S`); days, hours, minutes and seconds only. "
                               "parse_schedule accepts them as intervals (`every PT15M`).",
                               chain(setflags("dur", iso=True),
                                     add_tests("iso_cases", [("PT1H30M", 5400), ("P1D", 86400), ("PT45S", 45),
                                                             ("P1DT2H", 93600)]),
                                     add_tests("dur_invalid", ["pt1h30m"]),
                                     add_tests("sch_cases", [("every PT15M", "2025-03-01T10:05:00",
                                                              "2025-03-01T10:15:00")]))))
    k[158] = ("tomasz", "Add week units", "",
              with_note("New units: `w`, `wk`, `wks`, `week` and `weeks` (7 days).",
                        chain(setflags("dur", weeks=True), add_tests("dur_cases", [("1w", 604800)]))))
    k[162] = ("mira", "Release 1.5.0", "", release("1.5.0"))
    k[166] = ("dev", "Look up units with a single dict access", "", setflags("dur", lookup="get"))
    k[POS["syntax_error"]] = ("ines", "Tidy argument checks in format_duration", "",
                              setflags("fmt", syntax_error=True))
    k[POS["syntax_error"] + 1] = ("ines", "Fix syntax error in format_duration", "",
                                  setflags("fmt", syntax_error=False))
    k[176] = ("mira", "Support negative durations", "",
              with_note("New: a leading minus sign makes a duration negative (`-90m` is -5400, "
                        "`-PT30M` is -1800).",
                        chain(setflags("dur", negative=True),
                              add_tests("neg_cases", [("-2h", -7200), ("-90 s", -90), ("-PT30M", -1800)]))))
    k[179] = ("mira", "Format negative durations with a leading minus sign", "",
              with_note("format_duration formats negative values with a leading minus sign.",
                        chain(setflags("fmt", negative=True),
                              add_tests("fmt_cases", [(-5400, {}, "-1h 30m")]))))
    k[184] = ("mira", "Release 1.6.0", "", release("1.6.0"))
    k[189] = ("ines", "Document ISO 8601 and negative input in parse_duration", "", setflags("dur", doc=2))
    return k


RELEASE_TAGS = {10: "v0.1.0", 25: "v1.0.0", 36: "v1.1.0", 45: "v1.2.0", 54: "v1.3.0",
                62: "v1.4.0", 162: "v1.5.0", 184: "v1.6.0"}


# --------------------------------------------------------------------------
# Filler commits
# --------------------------------------------------------------------------

class Fillers:
    def __init__(self, rng):
        self.rng = rng
        self.pools = {
            "dur_case": list(pools.DURATION_CASES),
            "dur_invalid": list(pools.INVALID_DURATIONS),
            "iso_extra": [(t, v, pools.has("dur.iso")) for t, v in pools.ISO_EXTRA],
            "neg_extra": [(t, v, pools.has("dur.negative")) for t, v in pools.NEGATIVE_EXTRA],
            "fmt_case": list(pools.FORMAT_CASES),
            "sch_case": list(pools.SCHEDULE_CASES),
            "cli_case": list(pools.CLI_CASES),
            "faq": list(pools.FAQ),
            "example": list(pools.EXAMPLES),
            "recipe": list(pools.RECIPES),
            "chore": list(pools.CHORES),
        }

    def _eligible(self, name, state):
        # Fillers never add tests while the visible suite is red or the package is broken.
        for i, item in enumerate(self.pools[name]):
            if item[-1](state):
                return i
        return None

    def next(self, state):
        choices = []
        for name, items in self.pools.items():
            idx = self._eligible(name, state)
            if idx is not None:
                choices.append((name, idx))
        if not choices:
            raise RuntimeError("filler pools exhausted")
        weights = [len(self.pools[name]) for name, _ in choices]
        name, idx = self.rng.choices(choices, weights=weights)[0]
        item = self.pools[name].pop(idx)
        return self._make(name, item)

    def _make(self, name, item):
        if name == "dur_case":
            text, expected, _ = item
            return ("tomasz", f"Add test for parse_duration({text!r})", "",
                    add_tests("dur_cases", [(text, expected)]))
        if name == "dur_invalid":
            text, _ = item
            return ("tomasz", f"Test that parse_duration rejects {text!r}", "",
                    add_tests("dur_invalid", [text]))
        if name == "iso_extra":
            text, expected, _ = item
            return ("ines", f"Add ISO 8601 test for {text}", "", add_tests("iso_cases", [(text, expected)]))
        if name == "neg_extra":
            text, expected, _ = item
            return ("mira", f"Add negative duration test for {text!r}", "",
                    add_tests("neg_cases", [(text, expected)]))
        if name == "fmt_case":
            seconds, options, expected, _ = item
            unit = "second" if seconds in (1, -1) else "seconds"
            return ("tomasz", f"Add format_duration test for {seconds} {unit}", "",
                    add_tests("fmt_cases", [(seconds, options, expected)]))
        if name == "sch_case":
            expr, after, expected, _ = item
            return ("mira", f"Add next_after test for {expr!r}", "",
                    add_tests("sch_cases", [(expr, after, expected)]))
        if name == "cli_case":
            argv, expected, _ = item
            return ("dev", f"Add command line test for {' '.join(argv[:2])}", "",
                    add_tests("cli_cases", [(argv, expected)]))
        if name == "faq":
            q, a, _ = item

            def apply(s, ctx=None, q=q, a=a):
                s["faq"].append((q, a))
            return ("ines", f"Answer \"{q}\" in the FAQ", "", apply)
        if name == "example":
            title, code, _ = item

            def apply(s, ctx=None, title=title, code=code):
                s["examples"].append((title, code))
            return ("ines", f"Add README example: {title.lower()}", "", apply)
        if name == "recipe":
            fname, title, body, _ = item

            def apply(s, ctx=None, fname=fname, title=title, body=body):
                s["recipes"][fname] = f"# {title}\n\n{body}"
            return ("ines", f"Add recipe: {title.lower()}", "", apply)
        if name == "chore":
            subject, fn, _ = item

            def apply(s, ctx=None, fn=fn):
                fn(s)
            return ("dev", subject, "", apply)
        raise AssertionError(name)


# --------------------------------------------------------------------------
# git helpers
# --------------------------------------------------------------------------

def git_env(home):
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(home),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "LANG": "C",
        "LC_ALL": "C",
        "TZ": "UTC",
    }
    return env


def git(args, cwd, env, check=True, extra_env=None):
    full_env = dict(env)
    if extra_env:
        full_env.update(extra_env)
    proc = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false",
                           "-c", "tag.gpgsign=false", "-c", "core.hooksPath=/dev/null"] + args,
                          cwd=cwd, env=full_env, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr}")
    return proc


def write_tree(repo, files, previous):
    for path in previous:
        if path not in files:
            (repo / path).unlink()
    for path, text in files.items():
        if previous.get(path) != text:
            target = repo / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", newline="\n")
    # remove directories left empty
    for d in sorted((p for p in repo.rglob("*") if p.is_dir() and ".git" not in p.parts), reverse=True):
        if not any(d.iterdir()):
            d.rmdir()


def build(out):
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    home = Path(tempfile.mkdtemp(prefix="gen-home-"))
    env = git_env(home)
    git(["init", "-q", "-b", "main"], out, env)

    rng = random.Random(SEED)
    fillers = Fillers(random.Random(SEED + 1))
    keys = key_commits()
    state = initial_state()
    previous = {}
    log = []
    for n in range(1, TOTAL_COMMITS + 1):
        when = BASE_TIME + (n - 1) * STEP_SECONDS + rng.randint(0, 6 * 3600)
        if n in keys:
            author, subject, body, fn = keys[n]
            kind = "key"
        else:
            author, subject, body, fn = fillers.next(state)
            kind = "filler"
        date_str = datetime.datetime.fromtimestamp(when, datetime.timezone.utc).strftime("%Y-%m-%d")
        fn(state, {"date": date_str})
        files = content.render_tree(state)
        write_tree(out, files, previous)
        previous = files
        git(["add", "-A"], out, env)
        if git(["diff", "--cached", "--quiet"], out, env, check=False).returncode == 0:
            raise RuntimeError(f"commit {n} ({subject}) changes nothing")
        name, email, tz = AUTHORS[author]
        stamp = f"{when} {tz}"
        msg_args = ["-m", subject] + (["-m", body] if body else [])
        git(["commit", "-q"] + msg_args, out, env, extra_env={
            "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_AUTHOR_DATE": stamp,
            "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email, "GIT_COMMITTER_DATE": stamp})
        if n in RELEASE_TAGS:
            git(["tag", RELEASE_TAGS[n]], out, env)
        log.append((n, kind, subject))
    shutil.rmtree(home, ignore_errors=True)
    return log


# --------------------------------------------------------------------------
# Verification and ground truth
# --------------------------------------------------------------------------

PROBE = r'''
import datetime, json, sys
sys.path.insert(0, "src")
spec = json.loads(sys.argv[1])
try:
    from cadence.durations import parse_duration
    from cadence.schedules import parse_schedule
except BaseException as exc:
    print(json.dumps({"import_ok": False, "error": type(exc).__name__}))
    sys.exit(0)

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


results = []
for case in spec:
    value = decode(case["arg"])
    try:
        if case["call"] == "duration":
            got = plain(parse_duration(value))
        else:
            sched = parse_schedule(value)
            got = {"kind": plain(sched.kind), "interval_seconds": plain(sched.interval_seconds),
                   "describe": plain(sched.describe()), "next": plain(sched.next_after(MOMENT))}
        results.append({"ok": True, "value": got})
    except Exception as exc:
        if isinstance(exc, ValueError):
            name = "ValueError"
        elif isinstance(exc, TypeError):
            name = "TypeError"
        else:
            name = type(exc).__name__
        results.append({"ok": False, "error": name})
print(json.dumps({"import_ok": True, "results": results}))
'''


def export(repo, env, commit, dest):
    data = subprocess.run(["git", "archive", "--format=tar", commit], cwd=repo, env=env,
                          capture_output=True, check=True).stdout
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(dest, filter="data")


def run_probe(tree, spec):
    proc = subprocess.run([sys.executable, "-I", "-c", PROBE, json.dumps(spec)], cwd=tree,
                          capture_output=True, text=True, timeout=60)
    return json.loads(proc.stdout.strip().splitlines()[-1])


def run_suite(tree):
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"],
                          cwd=tree, capture_output=True, text=True, timeout=300,
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    return proc.returncode == 0


def str_spec(texts):
    return [{"call": "duration", "arg": {"kind": "str", "value": t}} for t in texts]


def canon(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True)


BISECT_SCRIPT = r'''
import os, subprocess, sys
mode = sys.argv[1]
if mode == "suite":
    rc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"],
                        capture_output=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}).returncode
    sys.exit(0 if rc == 0 else 1)
sys.path.insert(0, "src")
try:
    from cadence.durations import parse_duration
except Exception:
    sys.exit(125 if mode == "skip" else 1)
try:
    ok = parse_duration("2H") == 7200 and parse_duration("1H 30M") == 5400
except ValueError:
    ok = False
sys.exit(0 if ok else 1)
'''


def simulate_bisect(repo, env, mode, scratch, good=GOOD_TAG):
    work = scratch / f"bisect-{mode}-{good[:12]}"
    subprocess.run(["git", "clone", "-q", "--no-local", str(repo), str(work)], env=env, check=True)
    script = scratch / "bisect_probe.py"
    script.write_text(BISECT_SCRIPT)
    git(["bisect", "start", "HEAD", good], work, env)
    proc = git(["bisect", "run", sys.executable, str(script), mode], work, env, check=False,
               extra_env={"PYTHONDONTWRITEBYTECODE": "1"})
    found = git(["rev-parse", "refs/bisect/bad"], work, env).stdout.strip()
    out = proc.stdout + proc.stderr
    # git < 2.40 prints "<hash> is the first bad commit"; newer releases print
    # "bisect found first 'bad' commit". Skips can leave an ambiguous range.
    unique = ("could be any of" not in out
              and ("is the first bad commit" in out or "found first 'bad' commit" in out))
    tested = [line.split()[2] for line in git(["bisect", "log"], work, env).stdout.splitlines()
              if line.startswith("git bisect bad") or line.startswith("git bisect good")
              or line.startswith("git bisect skip")]
    git(["bisect", "reset"], work, env)
    shutil.rmtree(work)
    return found, unique, tested


REF_DURATIONS = ("        return sign * _parse_iso(text)\n",
                 "        return sign * _parse_iso(text)\n    text = text.lower()\n")
REF_SCHEDULES = [
    ('_EVERY = re.compile(r"every\\s+(.+)")', '_EVERY = re.compile(r"every\\s+(.+)", re.IGNORECASE)'),
    ('_AT = re.compile(r"(daily|weekdays)\\s+at\\s+(\\d{1,2}):(\\d{2})")',
     '_AT = re.compile(r"(daily|weekdays)\\s+at\\s+(\\d{1,2}):(\\d{2})", re.IGNORECASE)'),
    ("return Schedule(match.group(1), at=", "return Schedule(match.group(1).lower(), at="),
]


def reference_fix(tree):
    """Apply the reference fix (the same edit solution/solve.sh makes) to a checked-out tree."""
    dpath = tree / "src" / "cadence" / "durations.py"
    text = dpath.read_text()
    assert text.count(REF_DURATIONS[0]) == 1
    dpath.write_text(text.replace(*REF_DURATIONS))
    spath = tree / "src" / "cadence" / "schedules.py"
    text = spath.read_text()
    for old, new in REF_SCHEDULES:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    spath.write_text(text)


# Hidden behaviour cases: (group, call, value, head_matches). head_matches says
# whether the unfixed HEAD already returns the expected result; verify()
# asserts it, so every case is known to test the fix or to guard a feature.
REGRESSION = ["2H", "1H 30M", "45 MIN", "1 Hour", "3 DAYS 4 HRS", "90S", "1h 30M", "2Hr", "10 Seconds",
              "1D2H3M4S", "  2H  ", "1H\t30M", "5 Mins 5 Secs", "1M", "100S", "2 HOURS 1 minute"]
V140_KEPT = ["2h", "1h 30m", "45 min", "1 hour", "3 days 4 hrs", "90s", "1d2h3m4s", " 15m ", "1h\t30m",
             "59m 59s", "0s", "1 day 1 hour 1 minute 1 second", "30m 1h", "1h 1h", "５m"]
REJECT_TEXT = ["", "   ", "abc", "5", "1.5h", "1h x", "h1", "1 fortnight", "1h30", "--1h", "pt1h30m",
               "PT1h30m", "Pt1H", "P2W", "1 h 30", "1hh", "1h!"]
REJECT_SCHEDULES = ["every pt15m", "Every Pt15M", "hourly", "every -5m", "DAILY AT 25:00", "every"]
ISO = ["PT1H30M", "P1D", "PT45S", "P1DT2H", "PT0S", "PT90M", "P2DT3H4M5S", " PT1H "]
WEEKS = [("2w", True), ("1 week 2 days", True), ("2W", False), ("1 WEEK", False), ("3 Wks", False),
         ("1w 1D", False)]
NEGATIVE = [("-2h", True), ("-90 s", True), ("-PT30M", True), ("-2H", False), ("-1 Hour 30 Minutes", False),
            ("-0s", True)]
FULLWIDTH = [("１ｈ", True), ("１ｈ ３０ｍ", True), ("２ｗ", True), ("ＰＴ１５Ｍ", True), ("-１ｈ", True),
             ("１Ｈ", False), ("３０ Ｍｉｎｕｔｅｓ", False)]
SCHEDULES_V140 = [("every 2H", False), ("every 90M", False), ("Every 1 Hour", False), ("EVERY 45m", False),
                  ("every 45m", True), ("DAILY AT 09:30", False), ("Daily at 7:05", False),
                  ("WEEKDAYS AT 08:00", False), ("Weekdays at 23:59", False), ("weekdays at 08:00", True),
                  ("daily at 09:30", True)]
SCHEDULES_FEATURES = [("every PT15M", True), ("every １ｈ", True), ("every 2w", True), ("Every 1 Week", False),
                      ("EVERY PT1H", False), ("every ＰＴ１５Ｍ", True)]


def behavior_spec():
    cases = []

    def add(group, call, arg, head_matches):
        cases.append({"id": f"{group}-{len([c for c in cases if c['group'] == group]) + 1:02d}",
                      "group": group, "call": call, "arg": arg, "head_matches": head_matches})

    def s(value):
        return {"kind": "str", "value": value}

    for t in REGRESSION:
        add("regression", "duration", s(t), False)
    for t in V140_KEPT:
        add("v140_kept", "duration", s(t), True)
    for t in REJECT_TEXT:
        add("rejections", "duration", s(t), True)
    add("rejections", "duration", {"kind": "int", "value": 5400}, True)
    add("rejections", "duration", {"kind": "none"}, True)
    add("rejections", "duration", {"kind": "bytes", "value": "1h"}, True)
    add("rejections", "duration", {"kind": "float", "value": 1.5}, True)
    for t in REJECT_SCHEDULES:
        add("rejections", "schedule", s(t), True)
    for t in ISO:
        add("iso8601", "duration", s(t), True)
    for t, same in WEEKS:
        add("weeks", "duration", s(t), same)
    for t, same in NEGATIVE:
        add("negative", "duration", s(t), same)
    for t, same in FULLWIDTH:
        add("fullwidth", "duration", s(t), same)
    for t, same in SCHEDULES_V140:
        add("schedules_v140", "schedule", s(t), same)
    for t, same in SCHEDULES_FEATURES:
        add("schedules_features", "schedule", s(t), same)
    return cases


def verify(repo):
    repo = Path(repo)
    home = Path(tempfile.mkdtemp(prefix="gen-verify-home-"))
    scratch = Path(tempfile.mkdtemp(prefix="gen-verify-"))
    env = git_env(home)
    try:
        good = git(["rev-parse", f"{GOOD_TAG}^{{commit}}"], repo, env).stdout.strip()
        head = git(["rev-parse", "HEAD"], repo, env).stdout.strip()
        head_tree = git(["rev-parse", "HEAD^{tree}"], repo, env).stdout.strip()
        after = git(["rev-list", "--reverse", f"{GOOD_TAG}..HEAD"], repo, env).stdout.split()
        count = int(git(["rev-list", "--count", "HEAD"], repo, env).stdout)
        assert count == TOTAL_COMMITS, count
        assert len(git(["rev-list", "--merges", "HEAD"], repo, env).stdout.split()) == 0
        subjects = dict(line.split(" ", 1) for line in
                        git(["log", "--format=%H %s", "HEAD"], repo, env).stdout.splitlines())
        offset = good_offset(repo, env, good)

        def pos(i):
            return i + 1 + offset

        # 1. classify every commit from v1.4.0 to HEAD with the reported inputs
        spec = str_spec(REGRESSION_PROBES)
        base_tree = scratch / "t-good"
        export(repo, env, good, base_tree)
        baseline = run_probe(base_tree, spec)
        assert baseline["import_ok"], baseline
        assert all(r["ok"] for r in baseline["results"]), baseline
        rows = []
        for idx, commit in enumerate(after):
            tree = scratch / f"t-{idx}"
            export(repo, env, commit, tree)
            probe = run_probe(tree, spec)
            suite_ok = run_suite(tree)
            if not probe["import_ok"]:
                status = "unimportable"
            else:
                same = [r == b for r, b in zip(probe["results"], baseline["results"])]
                # every probe input agrees: a commit is wholly good or wholly bad
                assert all(same) or not any(same), (pos(idx), probe)
                status = "good" if all(same) else "bad"
            rows.append({"commit": commit, "status": status, "suite": suite_ok})
            shutil.rmtree(tree)

        # 2. transitions: good -> bad (transient) -> good -> bad (stays bad to HEAD)
        prev = "good"  # v1.4.0
        good_to_bad, bad_to_good = [], []
        for i, r in enumerate(rows):
            if r["status"] == "unimportable":
                continue
            if prev == "good" and r["status"] == "bad":
                good_to_bad.append(i)
            if prev == "bad" and r["status"] == "good":
                bad_to_good.append(i)
            prev = r["status"]
        assert [pos(i) for i in good_to_bad] == [POS["transient_break"], POS["first_bad"]], good_to_bad
        assert [pos(i) for i in bad_to_good] == [POS["transient_fix"]], bad_to_good

        # 3. the answer is unique under the instruction's definition: C's parent is
        #    importable and good, and C and every importable commit after it are bad
        def parent_status(i):
            return rows[i - 1]["status"] if i > 0 else "good"
        candidates = [i for i, r in enumerate(rows)
                      if r["status"] == "bad" and parent_status(i) == "good"
                      and all(x["status"] in ("bad", "unimportable") for x in rows[i:])]
        assert len(candidates) == 1, candidates
        first = candidates[0]
        assert pos(first) == POS["first_bad"]
        first_bad = rows[first]["commit"]
        transient = rows[good_to_bad[0]]["commit"]
        transient_fix = rows[bad_to_good[0]]["commit"]

        unimportable = [r["commit"] for r in rows if r["status"] == "unimportable"]
        assert [pos(i) for i, r in enumerate(rows) if r["status"] == "unimportable"] == \
            [POS["import_cycle"], POS["syntax_error"]], unimportable
        suite_red = [r["commit"] for r in rows if r["status"] != "unimportable" and not r["suite"]]
        # the visible suite never sees either break: it fails only on the decoy format bug window
        assert len(suite_red) == POS["format_fix"] - POS["format_bug"], suite_red
        assert all(r["suite"] for r in rows if r["status"] == "bad"), "visible tests must not catch the bug"
        assert rows[-1]["suite"], "HEAD must pass its own tests"
        # the cause lives outside durations.py, before a rename of its file
        touched = git(["show", "--name-only", "--format=", first_bad], repo, env).stdout.split()
        assert "src/cadence/durations.py" not in touched and "src/cadence/textutil.py" in touched, touched
        moved = git(["show", "-M", "--name-status", "--format=", after[POS["helper_move"] - 1 - offset]],
                    repo, env).stdout
        assert "src/cadence/textutil.py\tsrc/cadence/_internal/text.py" in moved, moved
        plain_log = git(["log", "--format=%H", "HEAD", "--", "src/cadence/_internal/text.py"], repo, env).stdout
        assert first_bad not in plain_log, "the cause must only show up with --follow"
        follow_log = git(["log", "--follow", "--format=%H", "HEAD", "--", "src/cadence/_internal/text.py"],
                         repo, env).stdout
        assert first_bad in follow_log

        # 4. git bisect over v1.4.0..HEAD
        plain, plain_unique, plain_tested = simulate_bisect(repo, env, "skip", scratch)
        naive, _, _ = simulate_bisect(repo, env, "naive", scratch)
        suite, _, _ = simulate_bisect(repo, env, "suite", scratch)
        assert plain == transient and plain_unique, ("plain bisect must land on the transient break", plain)
        assert naive in unimportable, naive
        assert suite not in (first_bad, transient), suite
        # checking the commits after the bisect result and bisecting again from the
        # last good one finds the answer
        i_plain = after.index(plain)
        last_good = max(i for i, r in enumerate(rows) if r["status"] == "good")
        assert last_good > i_plain
        second, second_unique, second_tested = simulate_bisect(repo, env, "skip", scratch,
                                                               good=rows[last_good]["commit"])
        assert second == first_bad and second_unique, second
        last_good_before = max(i for i, r in enumerate(rows[:first]) if r["status"] == "good")
        assert last_good == last_good_before == first - 1

        # 5. hidden behaviour cases: expectations from v1.4.0 and from HEAD plus the reference fix
        cases = behavior_spec()
        case_spec = [{"call": c["call"], "arg": c["arg"]} for c in cases]
        head_tree_dir = scratch / "t-head"
        export(repo, env, head, head_tree_dir)
        fixed_dir = scratch / "t-fixed"
        shutil.copytree(head_tree_dir, fixed_dir)
        reference_fix(fixed_dir)
        assert run_suite(fixed_dir), "reference fix must keep the visible suite green"
        r_good = run_probe(base_tree, case_spec)["results"]
        r_head = run_probe(head_tree_dir, case_spec)["results"]
        r_fixed = run_probe(fixed_dir, case_spec)["results"]
        expected = []
        for c, g, h, f in zip(cases, r_good, r_head, r_fixed):
            grp = c["group"]
            if grp in ("regression", "v140_kept", "schedules_v140"):
                assert g["ok"] and canon(f) == canon(g), (c, g, f)   # v1.4.0 behaviour restored
                exp = g
            elif grp == "rejections":
                assert not g["ok"] and canon(f) == canon(g), (c, g, f)
                exp = g
            else:  # later features: v1.4.0 rejected the input, the fixed HEAD accepts it
                assert f["ok"], (c, f)
                if grp != "fullwidth" or not g["ok"]:
                    assert not g["ok"], (c, g, f)
                else:
                    assert canon(f) == canon(g), (c, g, f)
                exp = f
            assert (canon(h) == canon(exp)) == c["head_matches"], (c, h, exp)
            item = {k: v for k, v in c.items() if k != "head_matches"}
            expected.append({**item, "expected": exp})
        # a blanket lowercase anywhere would break some feature case
        assert any(c["group"] == "iso8601" for c in cases)

        truth = {
            "good_tag": GOOD_TAG,
            "good_commit": good,
            "original_head": head,
            "original_head_tree": head_tree,
            "first_bad_commit": first_bad,
            "first_bad_subject": subjects[first_bad],
            "first_bad_position": POS["first_bad"],
            "transient_break_commit": transient,
            "transient_break_subject": subjects[transient],
            "transient_fix_commit": transient_fix,
            "helper_move_commit": after[POS["helper_move"] - 1 - offset],
            "commit_count": count,
            "commits_after_good": len(after),
            "unimportable_commits": unimportable,
            "suite_failing_commits": suite_red,
            "regression_probe_inputs": REGRESSION_PROBES,
            "bisect_results": {"skip_import_errors": plain, "import_error_as_bad": naive,
                               "full_test_suite": suite,
                               "skip_import_errors_from_last_good": second},
            "bisect_steps_plain": len(plain_tested),
            "bisect_steps_from_last_good": len(second_tested),
        }
        return truth, expected
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
        shutil.rmtree(home, ignore_errors=True)


def good_offset(repo, env, good):
    return int(git(["rev-list", "--count", good], repo, env).stdout)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--truth-out")
    ap.add_argument("--cases-out")
    ap.add_argument("--print-log", action="store_true")
    args = ap.parse_args()
    log = build(args.out)
    if args.print_log:
        for n, kind, subject in log:
            print(f"{n:3d} {kind:6s} {subject}")
    if args.verify or args.truth_out or args.cases_out:
        truth, cases = verify(args.out)
        if args.truth_out:
            Path(args.truth_out).write_text(json.dumps(truth, indent=2) + "\n")
        if args.cases_out:
            Path(args.cases_out).write_text(json.dumps(cases, indent=2) + "\n")
        print(f"verified: head={truth['original_head']} first_bad={truth['first_bad_commit']} "
              f"plain_bisect={truth['bisect_results']['skip_import_errors']} "
              f"naive_bisect={truth['bisect_results']['import_error_as_bad']}")


if __name__ == "__main__":
    main()
