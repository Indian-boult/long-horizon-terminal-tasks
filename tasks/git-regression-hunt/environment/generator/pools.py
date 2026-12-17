"""Filler material for the generated history: tests, docs, chores.

Each entry carries a predicate on the repository state so it is only used once
the feature it depends on exists. Expected values in test entries are checked
by the generator, which runs the test suite at every commit it verifies.
"""


def has(*flags):
    """Predicate: every named feature flag is on."""
    def pred(s):
        for flag in flags:
            group, name = flag.split(".")
            value = s[group][name]
            if not value:
                return False
        return True
    return pred


ALWAYS = has("pkg.durations")

DURATION_CASES = [
    ("45s", 45, ALWAYS), ("3m", 180, ALWAYS), ("2h", 7200, ALWAYS), ("0s", 0, ALWAYS),
    ("100s", 100, ALWAYS), ("1m1s", 61, ALWAYS), ("12h 30m", 45000, ALWAYS),
    ("59m 59s", 3599, ALWAYS), ("24h", 86400, ALWAYS), ("1h0m", 3600, ALWAYS),
    (" 15m ", 900, ALWAYS), ("30m 1h", 5400, ALWAYS), ("1h 1h", 7200, ALWAYS),
    ("1d", 86400, has("dur.days")), ("1d 12h", 129600, has("dur.days")),
    ("2d2h", 180000, has("dur.days")), ("7d", 604800, has("dur.days")),
    ("10 m", 600, has("dur.space")), ("1 h 1 m 1 s", 3661, has("dur.space")),
    ("3 days", 259200, has("dur.long_names", "dur.days", "dur.space")),
    ("1 hour 15 minutes", 4500, has("dur.long_names", "dur.space")),
    ("90 minutes", 5400, has("dur.long_names", "dur.space")),
    ("1 day 1 hour", 90000, has("dur.long_names", "dur.days", "dur.space")),
    ("1 second", 1, has("dur.long_names", "dur.space")),
    ("30 sec", 30, has("dur.abbrevs", "dur.space")), ("5 mins", 300, has("dur.abbrevs", "dur.space")),
    ("2 hrs", 7200, has("dur.abbrevs", "dur.space")), ("1hr 1min", 3660, has("dur.abbrevs")),
    ("2 weeks", 1209600, has("dur.weeks")), ("1w 1d", 691200, has("dur.weeks")),
    ("1 wk", 604800, has("dur.weeks")),
    ("1m 30s", 90, ALWAYS), ("2h 2m 2s", 7322, ALWAYS), ("600s", 600, ALWAYS), ("90m", 5400, ALWAYS),
    ("1h 59m", 7140, ALWAYS), ("3h", 10800, ALWAYS), ("15s", 15, ALWAYS), ("2m 30s", 150, ALWAYS),
    ("1 d 1 h", 90000, has("dur.days", "dur.space")), ("6 hours", 21600, has("dur.long_names", "dur.space")),
    ("2 minutes 30 seconds", 150, has("dur.long_names", "dur.space")),
    ("4 secs", 4, has("dur.abbrevs", "dur.space")), ("1 min 30 sec", 90, has("dur.abbrevs", "dur.space")),
    ("1hr", 3600, has("dur.abbrevs")),
]

INVALID_DURATIONS = [
    ("1.5h", ALWAYS), ("h1", ALWAYS), ("1h x", ALWAYS), ("one hour", ALWAYS),
    ("1h,30m", ALWAYS), ("1hh", ALWAYS), ("--1h", ALWAYS), ("1 fortnight", ALWAYS),
    ("1 h 30", ALWAYS), ("pt1h", has("dur.iso")), ("P", has("dur.iso")),
    ("PT", has("dur.iso")), ("P1H", has("dur.iso")), ("P2W", has("dur.iso")),
    ("1h -30m", ALWAYS), ("1 2h", ALWAYS), ("h", ALWAYS),
]

ISO_EXTRA = [("PT90M", 5400), ("PT0S", 0), ("P2DT3H4M5S", 183845)]
NEGATIVE_EXTRA = [("-1d 12h", -129600), ("-0s", 0)]

FORMAT_CASES = [
    (61, {}, "1m 1s", has("pkg.formatting")),
    (120, {}, "2m", has("pkg.formatting")),
    (3599, {}, "59m 59s", has("pkg.formatting")),
    (86400, {}, "1d", has("pkg.formatting")),
    (3661, {"style": "long"}, "1 hour 1 minute 1 second", has("fmt.long")),
    (7200, {"style": "long"}, "2 hours", has("fmt.long")),
    (0, {"style": "long"}, "0 seconds", has("fmt.long")),
    (45, {"style": "long"}, "45 seconds", has("fmt.long")),
    (172800, {"style": "long"}, "2 days", has("fmt.long")),
    (90061, {"max_units": 2}, "1d 1h", has("fmt.max_units")),
    (59, {"max_units": 1}, "59s", has("fmt.max_units")),
    (-90, {}, "-1m 30s", has("fmt.negative")),
    (-3600, {"style": "long"}, "-1 hour", has("fmt.negative")),
    (1, {}, "1s", has("pkg.formatting")),
    (90000, {}, "1d 1h", has("pkg.formatting")),
    (86399, {}, "23h 59m 59s", has("pkg.formatting")),
    (61, {"style": "long"}, "1 minute 1 second", has("fmt.long")),
    (3661, {"max_units": 1}, "1h", has("fmt.max_units")),
]

SCHEDULE_CASES = [
    ("every 15m", "2025-03-01T23:50:00", "2025-03-02T00:00:00", has("pkg.schedules")),
    ("every 7h", "2025-03-01T22:00:00", "2025-03-02T04:00:00", has("pkg.schedules")),
    ("every 45s", "2025-03-01T00:00:30", "2025-03-01T00:00:45", has("pkg.schedules")),
    ("daily at 09:30", "2025-03-01T09:00:00", "2025-03-01T09:30:00", has("sch.daily")),
    ("daily at 09:30", "2025-03-01T09:30:00", "2025-03-02T09:30:00", has("sch.daily")),
    ("daily at 7:05", "2025-03-01T00:00:00", "2025-03-01T07:05:00", has("sch.daily")),
    ("weekdays at 08:00", "2025-03-03T07:00:00", "2025-03-03T08:00:00", has("sch.weekdays")),
    ("weekdays at 08:00", "2025-03-07T09:00:00", "2025-03-10T08:00:00", has("sch.weekdays")),
    ("every 1 hour", "2025-03-01T10:15:00", "2025-03-01T11:00:00", has("dur.long_names", "dur.space")),
    ("every 30m", "2025-03-01T08:29:59", "2025-03-01T08:30:00", has("pkg.schedules")),
    ("daily at 00:00", "2025-03-01T23:59:00", "2025-03-02T00:00:00", has("sch.daily")),
    ("weekdays at 18:30", "2025-03-04T18:30:00", "2025-03-05T18:30:00", has("sch.weekdays")),
]

CLI_CASES = [
    (("parse", "2 days"), "172800", has("pkg.cli", "dur.long_names", "dur.days", "dur.space")),
    (("format", "3661", "--long"), "1 hour 1 minute 1 second", has("pkg.cli", "fmt.long")),
    (("next", "every 2h", "--after", "2025-03-01T10:00"), "2025-03-01T12:00:00", has("cli.next")),
    (("parse", "PT45S"), "45", has("pkg.cli", "dur.iso")),
    (("parse", "-90s"), "-90", has("pkg.cli", "dur.negative")),
    (("format", "90061"), "1d 1h 1m 1s", has("pkg.cli")),
    (("parse", "90s"), "90", has("pkg.cli")),
]

FAQ = [
    ("Why does parse_duration return an int?",
     "Durations are whole seconds. Fractions such as `1.5h` are rejected; write `1h 30m` instead.", ALWAYS),
    ("Can I write the units in any order?",
     "Yes. Every part is added up, so `30m 1h` is 5400 seconds.", ALWAYS),
    ("Does cadence handle time zones?",
     "No. Schedules work on naive datetimes; convert to local time before calling `next_after`.",
     has("pkg.schedules")),
    ("Is there a maximum duration?", "No. Python integers have no fixed size.", ALWAYS),
    ("How do I format a duration in words?", 'Use `format_duration(seconds, style="long")`.', has("fmt.long")),
    ("Can a unit appear twice?", "Yes. `1h 1h` is 7200 seconds.", ALWAYS),
    ("What does max_units do?",
     "It keeps the largest units and drops the rest: `format_duration(90061, max_units=2)` is `'1d 1h'`.",
     has("fmt.max_units")),
    ("How do I run the tests?", "Run `python -m pytest -q` from the repository root.", ALWAYS),
    ("Does cadence have dependencies?", "No. It uses only the standard library.", ALWAYS),
    ("Which Python versions are supported?", "Python 3.9 and newer.", ALWAYS),
    ("How do I get the next weekday run?",
     'Parse `"weekdays at 08:00"` and call `next_after`; Saturdays and Sundays are skipped.',
     has("sch.weekdays")),
    ("Can a schedule run several times a day?", "Use `every <duration>`, for example `every 6h`.",
     has("pkg.schedules")),
    ("Why does every 7h restart at midnight?",
     "Interval schedules are anchored to midnight of the day passed to `next_after`.", has("pkg.schedules")),
    ("How do I parse a duration from the shell?", 'Run `python -m cadence parse "1h 30m"`.', has("pkg.cli")),
    ("What exit code does the command line use for bad input?",
     "It prints the error to stderr and exits with status 2.", has("pkg.cli")),
    ("Are leap seconds handled?", "No. A day is always 86400 seconds.", has("dur.days")),
    ("Can I add my own units?",
     "Not through the public API. `UNITS` is a plain dict, and changing it affects every caller in the process.",
     ALWAYS),
    ("Is parse_duration thread-safe?", "Yes. It keeps no state between calls.", ALWAYS),
    ("Does the command line accept ISO 8601?", "Yes, it accepts anything `parse_duration` accepts.",
     has("pkg.cli", "dur.iso")),
    ("How do I write a negative duration?", "Put a minus sign in front: `-90m` is -5400.", has("dur.negative")),
    ("Why is P2W rejected?",
     "ISO 8601 support covers days, hours, minutes and seconds only. Write `P14D` instead.", has("dur.iso")),
    ("Why is a bare number rejected?",
     "`10` could mean seconds or minutes, so cadence asks for a unit.", ALWAYS),
    ("Can I separate parts with commas?", "No. Use spaces: `1h 30m`, not `1h, 30m`.", ALWAYS),
    ("Does format_duration round?", "No. It works on whole seconds and never rounds.", has("pkg.formatting")),
    ("How do I compare two durations?",
     "Parse both and compare the integers: `parse_duration(a) < parse_duration(b)`.", ALWAYS),
    ("What is the smallest unit?", "One second.", ALWAYS),
    ("Is the API stable?", "Yes. cadence follows semantic versioning from 1.0.0 on.", has("pkg.cli")),
    ("Where are release notes?", "In CHANGELOG.md at the repository root.", ALWAYS),
]

EXAMPLES = [
    ("Sleep for a configured interval",
     'import time\nfrom cadence import parse_duration\n\ntime.sleep(parse_duration(config["poll_every"]))', ALWAYS),
    ("Report elapsed time",
     "from cadence import format_duration\n\nprint(\"took\", format_duration(int(elapsed)))", has("pkg.formatting")),
    ("Validate user input",
     "try:\n    seconds = parse_duration(user_text)\nexcept ValueError as exc:\n    print(\"invalid:\", exc)",
     ALWAYS),
    ("Next run of a schedule",
     "from cadence import parse_schedule\n\nparse_schedule(\"every 90m\").next_after(now)", has("pkg.schedules")),
    ("Normalize a duration for display",
     "format_duration(parse_duration(\"90 minutes\"))  # '1h 30m'", has("pkg.formatting", "dur.long_names")),
    ("Long form for messages",
     "format_duration(3661, style=\"long\")  # '1 hour 1 minute 1 second'", has("fmt.long")),
    ("Short summaries",
     "format_duration(90061, max_units=2)  # '1d 1h'", has("fmt.max_units")),
    ("Weekday reminders",
     "parse_schedule(\"weekdays at 08:00\").next_after(now)", has("sch.weekdays")),
    ("Read a timeout from the environment",
     "import os\n\ntimeout = parse_duration(os.environ.get(\"APP_TIMEOUT\", \"30s\"))", ALWAYS),
    ("Durations from an API that speaks ISO 8601",
     "parse_duration(payload[\"retry_after\"])  # \"PT45S\" -> 45", has("dur.iso")),
    ("Offsets in the past",
     "deadline = now + timedelta(seconds=parse_duration(\"-15m\"))", has("dur.negative")),
    ("Sum several durations",
     "total = sum(parse_duration(part) for part in (\"1h\", \"45m\", \"30s\"))", ALWAYS),
    ("Convert to minutes", "minutes = parse_duration(\"2h\") // 60", ALWAYS),
    ("Pretty-print a timedelta",
     "format_duration(int(delta.total_seconds()))", has("pkg.formatting")),
    ("Check a schedule interval", "parse_schedule(\"every 90m\").interval_seconds  # 5400",
     has("pkg.schedules")),
]

_RECIPE_BODIES = {
    "timeouts.md": ("Timeouts from configuration",
                    "Store timeouts as text so people can read them:\n\n```toml\n[http]\ntimeout = \"30s\"\n```\n\n"
                    "```python\ntimeout = parse_duration(cfg[\"http\"][\"timeout\"])\n```\n"),
    "retry-backoff.md": ("Retry with backoff",
                         "```python\ndelays = [parse_duration(d) for d in (\"1s\", \"5s\", \"30s\", \"2m\")]\n"
                         "for delay in delays:\n    if try_once():\n        break\n    time.sleep(delay)\n```\n"),
    "cache-ttl.md": ("Cache lifetimes",
                     "```python\nTTL = parse_duration(\"12h\")\ncache.set(key, value, ttl=TTL)\n```\n"),
    "rate-limits.md": ("Rate limit windows",
                       "Express windows the way the product team writes them:\n\n```python\n"
                       "WINDOW = parse_duration(\"15m\")\nLIMIT = 100\n```\n"),
    "sleep-until.md": ("Sleep until the next run",
                       "```python\nrun_at = parse_schedule(\"every 30m\").next_after(datetime.now())\n"
                       "time.sleep((run_at - datetime.now()).total_seconds())\n```\n"),
    "progress-eta.md": ("Progress and ETA lines",
                        "```python\nprint(f\"eta {format_duration(int(remaining))}\")\n```\n"),
    "cli-scripts.md": ("Using the command line in shell scripts",
                       "```sh\nTIMEOUT=$(python -m cadence parse \"$TIMEOUT_TEXT\") || exit 2\n```\n"),
    "cron-migration.md": ("Moving simple cron entries to schedules",
                          "| cron | cadence |\n|---|---|\n| `*/15 * * * *` | `every 15m` |\n"
                          "| `30 9 * * *` | `daily at 09:30` |\n"),
    "log-retention.md": ("Log retention settings",
                         "```python\nKEEP_FOR = parse_duration(\"30 days\")\n```\n"),
    "config-files.md": ("Validating configuration files",
                        "Parse every duration once at startup so a typo fails fast:\n\n```python\n"
                        "for key in (\"poll\", \"timeout\", \"ttl\"):\n    parse_duration(cfg[key])\n```\n"),
    "testing.md": ("Testing code that takes durations",
                   "Prefer small values in tests: `parse_duration(\"1s\")` keeps suites fast.\n"),
    "iso-interop.md": ("Interoperating with ISO 8601 APIs",
                       "Many APIs send `PT30S`. Pass the string to `parse_duration` as is.\n"),
    "human-logs.md": ("Readable durations in logs",
                      "```python\nlog.info(\"job finished in %s\", format_duration(int(elapsed)))\n```\n"),
    "queue-visibility.md": ("Queue visibility timeouts",
                            "```python\nVISIBILITY = parse_duration(\"5m\")\n```\n"),
    "session-expiry.md": ("Session expiry",
                          "```python\nSESSION_TTL = parse_duration(\"8h\")\n```\n"),
    "backups.md": ("Backup schedules",
                   "```python\nnightly = parse_schedule(\"daily at 02:00\")\n```\n"),
    "health-checks.md": ("Health check intervals",
                         "```python\nCHECK_EVERY = parse_duration(\"15s\")\n```\n"),
    "deadlines.md": ("Deadlines",
                     "```python\ndeadline = start + timedelta(seconds=parse_duration(\"2 days\"))\n```\n"),
}

RECIPE_REQS = {
    "timeouts.md": ALWAYS, "retry-backoff.md": ALWAYS, "cache-ttl.md": ALWAYS,
    "rate-limits.md": ALWAYS, "sleep-until.md": has("pkg.schedules"),
    "progress-eta.md": has("pkg.formatting"), "cli-scripts.md": has("pkg.cli"),
    "cron-migration.md": has("sch.daily"), "log-retention.md": has("dur.long_names", "dur.days"),
    "config-files.md": ALWAYS, "testing.md": ALWAYS, "iso-interop.md": has("dur.iso"),
    "human-logs.md": has("pkg.formatting"), "deadlines.md": has("dur.long_names", "dur.days"),
    "queue-visibility.md": ALWAYS, "session-expiry.md": ALWAYS, "backups.md": has("sch.daily"),
    "health-checks.md": ALWAYS,
}

RECIPES = [(name, title, body, RECIPE_REQS[name]) for name, (title, body) in _RECIPE_BODIES.items()]

WORKFLOW = """name: tests
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python: [{versions}]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{{{ matrix.python }}}}
      - run: pip install pytest
      - run: python -m pytest -q
"""

CONTRIBUTING = {
    1: "# Contributing\n\nOpen an issue before large changes. Every pull request needs tests.\n",
    2: ("# Contributing\n\nOpen an issue before large changes. Every pull request needs tests.\n\n"
        "## Releasing\n\n1. Move the Unreleased notes in CHANGELOG.md under the new version.\n"
        "2. Bump the version in pyproject.toml and src/cadence/__init__.py.\n3. Tag the commit `vX.Y.Z`.\n"),
    3: ("# Contributing\n\nOpen an issue before large changes. Every pull request needs tests and a\n"
        "line in the Unreleased section of CHANGELOG.md.\n\n"
        "## Releasing\n\n1. Move the Unreleased notes in CHANGELOG.md under the new version.\n"
        "2. Bump the version in pyproject.toml and src/cadence/__init__.py.\n3. Tag the commit `vX.Y.Z`.\n"),
}


def _misc(path, text):
    def apply(s):
        s["misc"][path] = text
    return apply


def _extra(name):
    def apply(s):
        s["pyproject_extra"].append(name)
    return apply


def _ignore(pattern):
    def apply(s):
        s["gitignore"].append(pattern)
    return apply


def _lacks_misc(path):
    return lambda s: path not in s["misc"]


def _misc_is(path, text):
    return lambda s: s["misc"].get(path) == text


CHORES = [
    ("Add .editorconfig", _misc(".editorconfig", "root = true\n\n[*]\nindent_style = space\nindent_size = 4\n"
                                "end_of_line = lf\ninsert_final_newline = true\n"), _lacks_misc(".editorconfig")),
    ("Add CONTRIBUTING.md", _misc("CONTRIBUTING.md", CONTRIBUTING[1]), _lacks_misc("CONTRIBUTING.md")),
    ("Add Makefile with a test target", _misc("Makefile", "test:\n\tpython -m pytest -q\n"), _lacks_misc("Makefile")),
    ("Run the tests in GitHub Actions",
     _misc(".github/workflows/tests.yml", WORKFLOW.format(versions='"3.9", "3.10", "3.11"')),
     _lacks_misc(".github/workflows/tests.yml")),
    ("Test on Python 3.12 in CI",
     _misc(".github/workflows/tests.yml", WORKFLOW.format(versions='"3.9", "3.10", "3.11", "3.12"')),
     _misc_is(".github/workflows/tests.yml", WORKFLOW.format(versions='"3.9", "3.10", "3.11"'))),
    ("Add classifiers to pyproject.toml", _extra("classifiers"), lambda s: "classifiers" not in s["pyproject_extra"]),
    ("Add project URLs to pyproject.toml", _extra("urls"), lambda s: "urls" not in s["pyproject_extra"]),
    ("Ignore virtualenv folders", _ignore(".venv/"), lambda s: ".venv/" not in s["gitignore"]),
    ("Ignore the pytest cache", _ignore(".pytest_cache/"), lambda s: ".pytest_cache/" not in s["gitignore"]),
    ("Document the release process", _misc("CONTRIBUTING.md", CONTRIBUTING[2]),
     _misc_is("CONTRIBUTING.md", CONTRIBUTING[1])),
    ("Add a bug report template",
     _misc(".github/ISSUE_TEMPLATE/bug_report.md",
           "---\nname: Bug report\nabout: Something does not work as documented\n---\n\n"
           "**What did you run?**\n\n**What did you expect?**\n\n**What happened instead?**\n\n"
           "**cadence version** (`python -c \"import cadence; print(cadence.__version__)\"`):\n"),
     _lacks_misc(".github/ISSUE_TEMPLATE/bug_report.md")),
    ("Add a security policy", _misc("SECURITY.md", "# Security\n\nReport vulnerabilities privately to "
                                    "security@cadence.example. We answer within a week.\n"),
     _lacks_misc("SECURITY.md")),
    ("Use strict markers in pytest", _extra("pytest_strict"), lambda s: "pytest_strict" not in s["pyproject_extra"]),
    ("Add a pull request template",
     _misc(".github/pull_request_template.md",
           "- [ ] Tests added or updated\n- [ ] CHANGELOG.md updated\n"),
     _lacks_misc(".github/pull_request_template.md")),
    ("Test on Python 3.13 in CI",
     _misc(".github/workflows/tests.yml", WORKFLOW.format(versions='"3.9", "3.10", "3.11", "3.12", "3.13"')),
     _misc_is(".github/workflows/tests.yml", WORKFLOW.format(versions='"3.9", "3.10", "3.11", "3.12"'))),
    ("Ignore editor swap files", _ignore("*.swp"), lambda s: "*.swp" not in s["gitignore"]),
    ("Add an AUTHORS file", _misc("AUTHORS", "Mira Okafor\nTomasz Wilde\nInes Varga\nDev Raman\n"),
     _lacks_misc("AUTHORS")),
    ("Ask for a changelog line in every pull request", _misc("CONTRIBUTING.md", CONTRIBUTING[3]),
     _misc_is("CONTRIBUTING.md", CONTRIBUTING[2])),
    ("Add a code of conduct", _misc("CODE_OF_CONDUCT.md", "# Code of conduct\n\nBe kind and assume good "
                                    "intent. Maintainers may remove comments that are not.\n"),
     _lacks_misc("CODE_OF_CONDUCT.md")),
    ("Add an index for the recipes", _misc("docs/README.md", "# cadence docs\n\nShort recipes live in "
                                           "`docs/recipes/`. Each one is a single page.\n"),
     _lacks_misc("docs/README.md")),
    ("Add a coverage target to the Makefile",
     _misc("Makefile", "test:\n\tpython -m pytest -q\n\ncoverage:\n\tpython -m pytest -q --cov=cadence\n"),
     _misc_is("Makefile", "test:\n\tpython -m pytest -q\n")),
    ("Add tox configuration", _misc("tox.ini", "[tox]\nenv_list = py39, py310, py311, py312\n\n"
                                    "[testenv]\ndeps = pytest\ncommands = python -m pytest -q\n"),
     _lacks_misc("tox.ini")),
]
