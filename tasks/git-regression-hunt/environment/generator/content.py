"""File renderers for the generated `cadence` repository.

The repository's whole tree at any commit is a pure function of a state dict
(see build_repo.initial_state). Commits only change the state; render_tree()
turns the state into file contents. This keeps every one of the ~200 commits
consistent: the package imports and its tests pass at every commit except the
few that are broken on purpose.
"""

UNIT_GROUPS = [
    # (canonical, seconds, short, abbreviations, long names, flag needed)
    ("s", 1, ["s"], ["sec", "secs"], ["second", "seconds"], None),
    ("m", 60, ["m"], ["min", "mins"], ["minute", "minutes"], None),
    ("h", 3600, ["h"], ["hr", "hrs"], ["hour", "hours"], None),
    ("d", 86400, ["d"], [], ["day", "days"], "days"),
    ("w", 604800, ["w"], ["wk", "wks"], ["week", "weeks"], "weeks"),
]


def _unit_names(d, group):
    canonical, seconds, short, abbrevs, longs, flag = group
    names = list(short)
    if d["abbrevs"] or flag == "weeks":
        names += abbrevs
    if d["long_names"] or flag == "weeks":
        names += longs
    return names


def unit_table(d):
    rows = []
    for group in UNIT_GROUPS:
        flag = group[5]
        if flag and not d[flag]:
            continue
        rows.append((group[1], _unit_names(d, group)))
    return rows


# --------------------------------------------------------------------------
# text helper: src/cadence/textutil.py, later src/cadence/_internal/text.py
# --------------------------------------------------------------------------

TEXT_PATHS = {
    "textutil": ("src/cadence/textutil.py", ".textutil", "cadence.textutil", "tests/test_textutil.py"),
    "_internal": ("src/cadence/_internal/text.py", "._internal.text", "cadence._internal.text",
                  "tests/test_text.py"),
}


def render_textutil(state):
    t = state["tx"]
    out = []
    w = out.append
    if t["path"] == "textutil":
        w('"""Text helpers shared by the duration and schedule parsers."""')
    else:
        w('"""Internal text helpers shared by the duration and schedule parsers.')
        w("")
        w("Not part of the public API; import from ``cadence`` instead.")
        w('"""')
    w("")
    if t["nfkc"]:
        w("import unicodedata")
        w("")
    w('__all__ = ["normalize_text"]')
    w("")
    w("")
    w("def normalize_text(text):")
    if t["nfkc"]:
        w('    """Return ``text`` in NFKC form, trimmed, with each run of whitespace as one space."""')
        w('    return " ".join(unicodedata.normalize("NFKC", text).split())')
    elif t["fold"] == "casefold":
        w('    """Return ``text`` trimmed, with each run of whitespace as one space, case-folded."""')
        w('    return " ".join(text.split()).casefold()')
    else:
        w('    """Return ``text`` trimmed, with each run of whitespace as one space, lowercased."""')
        w('    return " ".join(text.split()).lower()')
    return "\n".join(out) + "\n"


def render_test_textutil(state):
    module = TEXT_PATHS[state["tx"]["path"]][2]
    out = ["import pytest", "", f"from {module} import normalize_text", "", ""]
    out += _pylist("CASES", [tuple(c) for c in state["tests"]["tx_cases"]])
    out += ["", "",
            '@pytest.mark.parametrize("text, expected", CASES)',
            "def test_normalize_text(text, expected):",
            "    assert normalize_text(text) == expected"]
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# src/cadence/durations.py
# --------------------------------------------------------------------------

_DOCS = {
    0: ['    """Return the number of seconds in a duration string such as "1h 30m"."""'],
    1: [
        '    """Return the number of seconds in a duration string.',
        "",
        "    A duration is one or more ``<number><unit>`` parts, optionally separated",
        '    by spaces: ``"90s"``, ``"1h 30m"``, ``"2 days 4 hours"``. Unit names are',
        "    case-insensitive; see ``UNITS`` for the accepted names.",
        "",
        "    Raises TypeError for non-string input and ValueError for text that is",
        "    not a duration.",
        '    """',
    ],
    2: [
        '    """Return the number of seconds in a duration string.',
        "",
        "    A duration is one or more ``<number><unit>`` parts, optionally separated",
        '    by spaces: ``"90s"``, ``"1h 30m"``, ``"2 days 4 hours"``. Unit names are',
        "    case-insensitive; see ``UNITS`` for the accepted names. ISO 8601",
        '    durations with uppercase designators (``"PT1H30M"``) are accepted too,',
        "    and a leading ``-`` makes the result negative.",
        "",
        "    Raises TypeError for non-string input and ValueError for text that is",
        "    not a duration.",
        '    """',
    ],
}


def _errors(level, var):
    if level == 0:
        return {
            "gap": 'f"cannot parse {text!r}"',
            "unit": 'f"unknown unit {unit!r}"',
            "end": 'f"cannot parse {text!r}"',
        }
    if level == 1:
        return {
            "gap": 'f"unexpected {gap.strip()!r} in duration {text!r}"',
            "unit": 'f"unknown unit {unit!r} in duration {text!r}"',
            "end": 'f"not a duration: {text!r}"',
        }
    return {
        "gap": 'f"unexpected {gap.strip()!r} in duration {text!r}"',
        "unit": 'f"unknown unit {unit!r} in duration {text!r}; known units: " + ", ".join(sorted(UNITS))',
        "end": 'f"not a duration: {text!r}"',
    }


def render_durations(state):
    d = state["dur"]
    var = d["var"]
    err = _errors(d["errors"], var)
    out = []
    w = out.append
    w('"""Parse human-friendly duration strings such as "1h 30m" into seconds."""')
    w("")
    w("import re")
    w("")
    if d["normalize"] == "helper":
        w(f"from {TEXT_PATHS[state['tx']['path']][1]} import normalize_text")
        w("")
    w('__all__ = ["UNITS", "parse_duration"]')
    w("")
    w("#: Seconds per unit name. Keys are lowercase.")
    w("UNITS = {")
    for seconds, names in unit_table(d):
        w("    " + ", ".join(f'"{n}": {seconds}' for n in names) + ",")
    w("}")
    w("")
    pattern = r"(\d+)\s*([a-z]+)" if d["space"] else r"(\d+)([a-z]+)"
    flag = ", re.IGNORECASE" if d["ignorecase"] else ""
    w(f'_TOKEN = re.compile(r"{pattern}"{flag})')
    if d["charcheck"]:
        w(r'_ALLOWED = re.compile(r"[0-9a-z\s]*")')
    if d["iso"]:
        w(r'_ISO = re.compile(r"P(?:(\d+)D)?(?:T(?=\d)(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")')
    w("")
    w("")
    if d["iso"]:
        w("def _parse_iso(text):")
        w('    """Parse an ISO 8601 duration such as "PT1H30M" (days down to seconds)."""')
        w("    match = _ISO.fullmatch(text)")
        w("    if match is None or not any(match.groups()):")
        w('        raise ValueError(f"invalid ISO 8601 duration {text!r}")')
        w("    days, hours, minutes, seconds = (int(g) if g else 0 for g in match.groups())")
        w("    return days * 86400 + hours * 3600 + minutes * 60 + seconds")
        w("")
        w("")
    if d["hints"]:
        w("def parse_duration(text: str) -> int:")
    else:
        w("def parse_duration(text):")
    out.extend(_DOCS[d["doc"]])
    if d["typecheck"]:
        w("    if not isinstance(text, str):")
        w('        raise TypeError(f"expected a string, got {type(text).__name__}")')
    if d["charcheck"]:
        w("    if not _ALLOWED.fullmatch(text):")
        w('        raise ValueError(f"unexpected characters in duration {text!r}")')
    if d["normalize"] == "strip":
        w("    text = text.strip()")
    elif d["normalize"] == "helper":
        w("    text = normalize_text(text)")
    else:
        raise AssertionError(d["normalize"])
    w("    if not text:")
    w('        raise ValueError("empty duration")')
    if d["negative"]:
        w("    sign = 1")
        w('    if text.startswith("-"):')
        w("        sign = -1")
        w("        text = text[1:].lstrip()")
    if d["iso"]:
        w('    if text.startswith("P"):')
        if d["negative"]:
            w("        return sign * _parse_iso(text)")
        else:
            w("        return _parse_iso(text)")
    w(f"    {var} = 0")
    w("    pos = 0")
    w("    for match in _TOKEN.finditer(text):")
    w("        gap = text[pos:match.start()]")
    w("        if gap.strip():")
    w(f"            raise ValueError({err['gap']})")
    w("        number, unit = match.groups()")
    if d["lookup"] == "in":
        w("        if unit not in UNITS:")
        w(f"            raise ValueError({err['unit']})")
        w(f"        {var} += int(number) * UNITS[unit]")
    else:
        w("        per_unit = UNITS.get(unit)")
        w("        if per_unit is None:")
        w(f"            raise ValueError({err['unit']})")
        w(f"        {var} += int(number) * per_unit")
    w("        pos = match.end()")
    w("    if pos == 0 or text[pos:].strip():")
    w(f"        raise ValueError({err['end']})")
    if d["negative"]:
        w(f"    return sign * {var}")
    else:
        w(f"    return {var}")
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# src/cadence/formatting.py
# --------------------------------------------------------------------------

def render_formatting(state):
    f = state["fmt"]
    out = []
    w = out.append
    w('"""Format a number of seconds as a human-readable duration."""')
    w("")
    if f["format_schedule"] == "top":
        w("from .schedules import Schedule")
        w("")
    names = ["format_duration"]
    if f["format_schedule"]:
        names.append("format_schedule")
    w("__all__ = [" + ", ".join(f'"{n}"' for n in names) + "]")
    w("")
    w("_UNITS = [")
    w('    ("d", "day", 86400),')
    w('    ("h", "hour", 3600),')
    w('    ("m", "minute", 60),')
    w('    ("s", "second", 1),')
    w("]")
    w("")
    w("")
    args = ["seconds"]
    if f["long"]:
        args.append('style="short"')
    if f["max_units"]:
        args.append("max_units=None")
    w(f"def format_duration({', '.join(args)}):")
    if f["long"]:
        w('    """Return ``seconds`` as text, for example ``"1h 30m"`` or ``"1 hour 30 minutes"``."""')
    else:
        w('    """Return ``seconds`` as text, for example ``"1h 30m"``."""')
    w("    if isinstance(seconds, bool) or not isinstance(seconds, int):")
    w('        raise TypeError(f"expected an int, got {type(seconds).__name__}")')
    if f["long"]:
        if f["syntax_error"]:
            w('    if style not in ("short", "long":')
        else:
            w('    if style not in ("short", "long"):')
        w('        raise ValueError(f"unknown style {style!r}")')
    if f["negative"]:
        w('    sign = "-" if seconds < 0 else ""')
        w("    remaining = abs(seconds)")
    else:
        w("    if seconds < 0:")
        w('        raise ValueError("negative durations are not supported")')
        w("    remaining = seconds")
    w("    parts = []")
    w("    for short, long, size in _UNITS:")
    if f["loop"] == "divmod":
        w("        count, remaining = divmod(remaining, size)")
        w("        if not count:")
        w("            continue")
        indent = "        "
    else:
        op = ">" if f["loop"] == "gt" else ">="
        w(f"        if remaining {op} size:")
        w("            count, remaining = divmod(remaining, size)")
        indent = "            "
    if f["long"]:
        w(f'{indent}if style == "short":')
        w(f'{indent}    parts.append(f"{{count}}{{short}}")')
        w(f"{indent}else:")
        w(f'{indent}    parts.append(f"{{count}} {{long}}" + ("" if count == 1 else "s"))')
    else:
        w(f'{indent}parts.append(f"{{count}}{{short}}")')
    w("    if not parts:")
    if f["long"]:
        w('        parts.append("0s" if style == "short" else "0 seconds")')
    else:
        w('        parts.append("0s")')
    if f["max_units"]:
        w("    if max_units is not None:")
        w("        parts = parts[:max_units]")
    if f["negative"]:
        w('    return sign + " ".join(parts)')
    else:
        w('    return " ".join(parts)')
    if f["format_schedule"]:
        w("")
        w("")
        w("def format_schedule(schedule):")
        w('    """Describe a Schedule in words, for example ``"every 1h 30m"``."""')
        if f["format_schedule"] == "local":
            w("    from .schedules import Schedule  # local import: schedules imports this module")
            w("")
        w("    if not isinstance(schedule, Schedule):")
        w('        raise TypeError("expected a Schedule")')
        w("    return schedule.describe()")
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# src/cadence/schedules.py
# --------------------------------------------------------------------------

def render_schedules(state):
    s = state["sch"]
    out = []
    w = out.append
    kinds = ['"every 90m"']
    if s["daily"]:
        kinds.append('"daily at 09:30"')
    if s["weekdays"]:
        kinds.append('"weekdays at 08:00"')
    w(f'"""Recurring schedules such as {", ".join(kinds)}."""')
    w("")
    w("import datetime as _dt")
    w("import re")
    w("")
    w("from .durations import parse_duration")
    if s["describe"]:
        w("from .formatting import format_duration")
    if s["normalize"]:
        w(f"from {TEXT_PATHS[state['tx']['path']][1]} import normalize_text")
    w("")
    w('__all__ = ["Schedule", "parse_schedule"]')
    w("")
    flag = ", re.IGNORECASE" if s["ignorecase"] else ""
    w(r'_EVERY = re.compile(r"every\s+(.+)"' + flag + ")")
    if s["daily"]:
        kinds_re = "daily|weekdays" if s["weekdays"] else "daily"
        w(r'_AT = re.compile(r"(' + kinds_re + r')\s+at\s+(\d{1,2}):(\d{2})"' + flag + ")")
    w("")
    w("")
    w("class Schedule:")
    w('    """A parsed schedule. Call next_after() to get the next run time."""')
    w("")
    w("    def __init__(self, kind, interval_seconds=None, at=None):")
    w("        self.kind = kind")
    w("        self.interval_seconds = interval_seconds")
    w("        self.at = at")
    w("")
    w("    def next_after(self, moment):")
    w('        """Return the first run strictly after the naive datetime ``moment``.')
    w("")
    w("        Interval schedules are anchored to midnight of the day of ``moment``.")
    w('        """')
    w('        if self.kind == "every":')
    w("            midnight = moment.replace(hour=0, minute=0, second=0, microsecond=0)")
    w("            elapsed = (moment - midnight).total_seconds()")
    w("            steps = int(elapsed // self.interval_seconds) + 1")
    w("            return midnight + _dt.timedelta(seconds=steps * self.interval_seconds)")
    if s["daily"]:
        w("        candidate = moment.replace(")
        w("            hour=self.at.hour, minute=self.at.minute, second=0, microsecond=0")
        w("        )")
        w("        if candidate <= moment:")
        w("            candidate += _dt.timedelta(days=1)")
        if s["weekdays"]:
            w('        if self.kind == "weekdays":')
            w("            while candidate.weekday() >= 5:")
            w("                candidate += _dt.timedelta(days=1)")
        w("        return candidate")
    else:
        w('        raise ValueError(f"unknown schedule kind {self.kind!r}")')
    if s["describe"]:
        w("")
        w("    def describe(self):")
        w('        """Return the schedule in words, for example ``"every 1h 30m"``."""')
        w('        if self.kind == "every":')
        w('            return "every " + format_duration(self.interval_seconds)')
        w('        return f"{self.kind} at {self.at.hour:02d}:{self.at.minute:02d}"')
        w("")
        w("    def __repr__(self):")
        w('        return f"<Schedule {self.describe()}>"')
    w("")
    w("")
    w("def parse_schedule(text):")
    w('    """Parse a schedule expression into a Schedule."""')
    w("    if not isinstance(text, str):")
    w('        raise TypeError(f"expected a string, got {type(text).__name__}")')
    if s["normalize"]:
        w("    text = normalize_text(text)")
    else:
        w("    text = text.strip()")
    w("    match = _EVERY.fullmatch(text)")
    w("    if match:")
    w("        interval = parse_duration(match.group(1))")
    w("        if interval <= 0:")
    w('            raise ValueError("interval must be positive")')
    w('        return Schedule("every", interval_seconds=interval)')
    if s["daily"]:
        w("    match = _AT.fullmatch(text)")
        w("    if match:")
        w("        hour, minute = int(match.group(2)), int(match.group(3))")
        w("        if hour > 23 or minute > 59:")
        w('            raise ValueError(f"invalid time in schedule {text!r}")')
        kind = "match.group(1).lower()" if s["ignorecase"] else "match.group(1)"
        w(f"        return Schedule({kind}, at=_dt.time(hour, minute))")
    w('    raise ValueError(f"cannot parse schedule {text!r}")')
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# src/cadence/cli.py, __main__.py, __init__.py
# --------------------------------------------------------------------------

def render_cli(state):
    c = state["cli"]
    fmt_long = state["fmt"]["long"]
    out = []
    w = out.append
    w('"""Command line interface: ``python -m cadence <command> ...``."""')
    w("")
    w("import argparse")
    if c["next"]:
        w("import datetime as _dt")
    w("import sys")
    w("")
    w("from .durations import parse_duration")
    w("from .formatting import format_duration")
    if c["next"]:
        w("from .schedules import parse_schedule")
    w("")
    w("")
    w("def build_parser():")
    w('    parser = argparse.ArgumentParser(prog="cadence", description="Durations and schedules.")')
    w('    sub = parser.add_subparsers(dest="command", required=True)')
    w('    p = sub.add_parser("parse", help="print the number of seconds in a duration")')
    w('    p.add_argument("duration")')
    w('    f = sub.add_parser("format", help="print a number of seconds as a duration")')
    w('    f.add_argument("seconds", type=int)')
    if fmt_long:
        w('    f.add_argument("--long", action="store_true", help="spell out unit names")')
    if c["next"]:
        w('    n = sub.add_parser("next", help="print the next run of a schedule")')
        w('    n.add_argument("schedule")')
        w('    n.add_argument("--after", required=True, help="ISO date and time, for example 2025-03-01T08:00")')
    w("    return parser")
    w("")
    w("")
    w("def main(argv=None):")
    w("    args = build_parser().parse_args(argv)")
    w("    try:")
    w('        if args.command == "parse":')
    w("            print(parse_duration(args.duration))")
    w('        elif args.command == "format":')
    if fmt_long:
        w('            print(format_duration(args.seconds, style="long" if args.long else "short"))')
    else:
        w("            print(format_duration(args.seconds))")
    if c["next"]:
        w('        elif args.command == "next":')
        w("            after = _dt.datetime.fromisoformat(args.after)")
        w("            print(parse_schedule(args.schedule).next_after(after).isoformat())")
    w("    except ValueError as exc:")
    w('        print(f"cadence: {exc}", file=sys.stderr)')
    w("        return 2")
    w("    return 0")
    return "\n".join(out) + "\n"


def render_main():
    return '"""Allow ``python -m cadence``."""\n\nfrom .cli import main\n\nraise SystemExit(main())\n'


def render_init(state):
    pkg = state["pkg"]
    out = ['"""cadence: human-friendly durations and schedules."""', ""]
    names = []
    if pkg["durations"]:
        out.append("from .durations import parse_duration")
        names.append("parse_duration")
    if pkg["formatting"]:
        if state["fmt"]["format_schedule"]:
            out.append("from .formatting import format_duration, format_schedule")
            names += ["format_duration", "format_schedule"]
        else:
            out.append("from .formatting import format_duration")
            names.append("format_duration")
    if pkg["schedules"]:
        out.append("from .schedules import Schedule, parse_schedule")
        names += ["Schedule", "parse_schedule"]
    if names:
        out.append("")
    out.append("__all__ = [" + ", ".join(f'"{n}"' for n in sorted(names)) + "]")
    out.append(f'__version__ = "{state["version"]}"')
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# tests
# --------------------------------------------------------------------------

def _pylist(name, items):
    lines = [f"{name} = ["]
    for item in items:
        lines.append(f"    {item!r},")
    lines.append("]")
    return lines


def render_test_durations(state):
    t = state["tests"]
    d = state["dur"]
    out = ["import pytest", "", "from cadence.durations import parse_duration", "", ""]
    out += _pylist("CASES", [tuple(c) for c in t["dur_cases"]])
    out += ["", "",
            '@pytest.mark.parametrize("text, expected", CASES)',
            "def test_parse_duration(text, expected):",
            "    assert parse_duration(text) == expected",
            "", ""]
    out += _pylist("INVALID", t["dur_invalid"])
    out += ["", "",
            '@pytest.mark.parametrize("text", INVALID)',
            "def test_parse_duration_rejects(text):",
            "    with pytest.raises(ValueError):",
            "        parse_duration(text)"]
    if d["typecheck"]:
        out += ["", "",
                '@pytest.mark.parametrize("value", [90, None, b"1h"])',
                "def test_parse_duration_requires_str(value):",
                "    with pytest.raises(TypeError):",
                "        parse_duration(value)"]
    if t["iso_cases"]:
        out += ["", ""]
        out += _pylist("ISO_CASES", [tuple(c) for c in t["iso_cases"]])
        out += ["", "",
                '@pytest.mark.parametrize("text, expected", ISO_CASES)',
                "def test_parse_iso8601(text, expected):",
                "    assert parse_duration(text) == expected"]
    if t["neg_cases"]:
        out += ["", ""]
        out += _pylist("NEGATIVE_CASES", [tuple(c) for c in t["neg_cases"]])
        out += ["", "",
                '@pytest.mark.parametrize("text, expected", NEGATIVE_CASES)',
                "def test_parse_negative(text, expected):",
                "    assert parse_duration(text) == expected"]
    return "\n".join(out) + "\n"


def render_test_formatting(state):
    t = state["tests"]
    out = ["import pytest", "", "from cadence.formatting import format_duration", "", ""]
    out += _pylist("CASES", [tuple(c) for c in t["fmt_cases"]])
    out += ["", "",
            '@pytest.mark.parametrize("seconds, options, expected", CASES)',
            "def test_format_duration(seconds, options, expected):",
            "    assert format_duration(seconds, **options) == expected",
            "", "",
            "def test_format_duration_requires_int():",
            "    with pytest.raises(TypeError):",
            '        format_duration("90")']
    if not state["fmt"]["negative"]:
        out += ["", "",
                "def test_format_duration_rejects_negative():",
                "    with pytest.raises(ValueError):",
                "        format_duration(-1)"]
    return "\n".join(out) + "\n"


def render_test_schedules(state):
    t = state["tests"]
    out = ["import datetime as dt", "", "import pytest", "",
           "from cadence.schedules import parse_schedule", "", ""]
    out += _pylist("NEXT_RUNS", [tuple(c) for c in t["sch_cases"]])
    out += ["", "",
            '@pytest.mark.parametrize("expr, after, expected", NEXT_RUNS)',
            "def test_next_after(expr, after, expected):",
            "    moment = dt.datetime.fromisoformat(after)",
            "    assert parse_schedule(expr).next_after(moment).isoformat() == expected",
            "", "",
            '@pytest.mark.parametrize("expr", ["every", "every 0s", "hourly", "daily at 25:00"])',
            "def test_parse_schedule_rejects(expr):",
            "    with pytest.raises(ValueError):",
            "        parse_schedule(expr)"]
    if state["sch"]["describe"]:
        out += ["", "",
                "def test_repr_uses_format_duration():",
                '    assert repr(parse_schedule("every 90m")) == "<Schedule every 1h 30m>"']
    return "\n".join(out) + "\n"


def render_test_cli(state):
    t = state["tests"]
    out = ["import pytest", "", "from cadence.cli import main", "", ""]
    out += _pylist("RUNS", [tuple(c) for c in t["cli_cases"]])
    out += ["", "",
            '@pytest.mark.parametrize("argv, expected", RUNS)',
            "def test_cli_output(argv, expected, capsys):",
            "    assert main(list(argv)) == 0",
            "    assert capsys.readouterr().out.strip() == expected",
            "", "",
            "def test_cli_bad_input(capsys):",
            '    assert main(["parse", "soon"]) == 2',
            '    assert "cadence:" in capsys.readouterr().err']
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# README, CHANGELOG, project files
# --------------------------------------------------------------------------

def render_readme(state):
    d = state["dur"]
    pkg = state["pkg"]
    out = ["# cadence", "",
           "Human-friendly durations and schedules for Python, with no dependencies.", ""]
    if pkg["durations"]:
        out += ["```python", ">>> from cadence import parse_duration"]
        if pkg["formatting"]:
            out[-1] = ">>> from cadence import format_duration, parse_duration"
        out += ['>>> parse_duration("1h 30m")', "5400"]
        if pkg["formatting"]:
            out += [">>> format_duration(5400)", "'1h 30m'"]
        out += ["```", ""]
    out += ["## Install", "", "From a checkout: `pip install .` (Python 3.9 or newer).", ""]
    if pkg["durations"]:
        out += ["## Durations", "",
                "`parse_duration(text)` returns whole seconds as an `int`. A duration is one or more",
                "`<number><unit>` parts; parts may be separated by spaces and are added up."]
        if d["normalize"] != "strip" or state["readme"].get("case_note"):
            out += ["Unit names are case-insensitive: `2H`, `2h` and `2 Hours` are the same."]
        out += ["", "| Seconds | Unit names |", "|---|---|"]
        for seconds, names in unit_table(d):
            out.append(f"| {seconds} | {', '.join('`' + n + '`' for n in names)} |")
        out.append("")
        if d["iso"]:
            out += ["ISO 8601 durations are accepted when written with uppercase designators:",
                    "`PT1H30M`, `P1DT2H`, `PT45S`. Only days, hours, minutes and seconds are",
                    "supported (no years, months or weeks).", ""]
        if d["negative"]:
            out += ["A leading minus sign makes a duration negative: `-90m` is -5400, and",
                    "`-PT30M` is -1800.", ""]
        if state["tx"]["nfkc"]:
            out += ["Fullwidth letters and digits are accepted (`１ｈ ３０ｍ` is 5400): input is",
                    "NFKC-normalized before parsing.", ""]
    if pkg["formatting"]:
        out += ["## Formatting", "",
                "`format_duration(seconds)` turns seconds back into text: `format_duration(5400)` is",
                "`'1h 30m'`."]
        if state["fmt"]["long"]:
            out += ['Pass `style="long"` for `\'1 hour 30 minutes\'`.']
        if state["fmt"]["max_units"]:
            out += ["`max_units=2` keeps only the two largest units."]
        out.append("")
    if pkg["schedules"]:
        out += ["## Schedules", "",
                "`parse_schedule(text)` understands `every <duration>`"
                + (", `daily at HH:MM`" if state["sch"]["daily"] else "")
                + (" and `weekdays at HH:MM`" if state["sch"]["weekdays"] else "") + ".",
                "Keywords are case-insensitive: `Every 2h` and `DAILY AT 09:30` work too.",
                "`Schedule.next_after(moment)` returns the next run strictly after a naive datetime.", ""]
        if d["iso"]:
            out += ["ISO 8601 intervals work in schedules too: `every PT15M`.", ""]
    if pkg["cli"]:
        out += ["## Command line", "", "```", "$ python -m cadence parse \"1h 30m\"", "5400",
                "$ python -m cadence format 5400", "1h 30m"]
        if state["cli"]["next"]:
            out += ['$ python -m cadence next "daily at 09:30" --after 2025-03-01T10:00',
                    "2025-03-02T09:30:00"]
        out += ["```", ""]
    if state["examples"]:
        out += ["## More examples", ""]
        for title, code in state["examples"]:
            out += [f"{title}:", "", "```python", *code.splitlines(), "```", ""]
    if state["faq"]:
        out += ["## FAQ", ""]
        for q, a in state["faq"]:
            out += [f"**{q}**", "", a, ""]
    out += ["## Development", "",
            "Run the tests from the repository root with `python -m pytest -q`; the test",
            "configuration puts `src/` on the import path, so no install is needed.", ""]
    if "CONTRIBUTING.md" in state["misc"]:
        out += ["See CONTRIBUTING.md for the review and release process.", ""]
    out += ["## License", "", "MIT. See LICENSE."]
    return "\n".join(out) + "\n"


def render_changelog(state):
    out = ["# Changelog", "", "All notable changes to cadence are listed here.", ""]
    for heading, entries in state["changelog"]:
        if heading == "Unreleased" and not entries:
            continue
        out += [f"## {heading}", ""]
        out += [f"- {e}" for e in entries]
        out.append("")
    return "\n".join(out)


def render_pyproject(state):
    extra = state["pyproject_extra"]
    out = ["[build-system]", 'requires = ["setuptools>=61"]', 'build-backend = "setuptools.build_meta"', "",
           "[project]", 'name = "cadence"', f'version = "{state["version"]}"',
           'description = "Human-friendly durations and schedules"', 'readme = "README.md"',
           'requires-python = ">=3.9"', 'license = { text = "MIT" }']
    if "classifiers" in extra:
        out += ["classifiers = [",
                '    "Programming Language :: Python :: 3",',
                '    "License :: OSI Approved :: MIT License",',
                '    "Operating System :: OS Independent",',
                "]"]
    if "urls" in extra:
        out += ["", "[project.urls]", 'Changelog = "https://cadence.example/changelog"',
                'Documentation = "https://cadence.example/docs"']
    if state["pkg"]["cli"]:
        out += ["", "[project.scripts]", 'cadence = "cadence.cli:main"']
    out += ["", "[tool.setuptools.packages.find]", 'where = ["src"]', "",
            "[tool.pytest.ini_options]", 'pythonpath = ["src"]', 'testpaths = ["tests"]']
    if "pytest_strict" in extra:
        out += ['addopts = "--strict-markers"']
    return "\n".join(out) + "\n"


LICENSE_TEXT = """MIT License

Copyright (c) 2025 The cadence authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


def render_tree(state):
    files = {
        "LICENSE": LICENSE_TEXT,
        "README.md": render_readme(state),
        "pyproject.toml": render_pyproject(state),
        ".gitignore": "\n".join(state["gitignore"]) + "\n",
        "src/cadence/__init__.py": render_init(state),
    }
    if any(entries for _, entries in state["changelog"]):
        files["CHANGELOG.md"] = render_changelog(state)
    pkg = state["pkg"]
    if state["tx"]["exists"]:
        src_path, _, _, test_path = TEXT_PATHS[state["tx"]["path"]]
        files[src_path] = render_textutil(state)
        if state["tx"]["path"] == "_internal":
            files["src/cadence/_internal/__init__.py"] = '"""Internal helpers; not part of the public API."""\n'
        if state["tests"]["tx_cases"]:
            files[test_path] = render_test_textutil(state)
    if pkg["durations"]:
        files["src/cadence/durations.py"] = render_durations(state)
    if pkg["formatting"]:
        files["src/cadence/formatting.py"] = render_formatting(state)
    if pkg["schedules"]:
        files["src/cadence/schedules.py"] = render_schedules(state)
    if pkg["cli"]:
        files["src/cadence/cli.py"] = render_cli(state)
        files["src/cadence/__main__.py"] = render_main()
    t = state["tests"]
    if t["dur_cases"]:
        files["tests/test_durations.py"] = render_test_durations(state)
    if t["fmt_cases"]:
        files["tests/test_formatting.py"] = render_test_formatting(state)
    if t["sch_cases"]:
        files["tests/test_schedules.py"] = render_test_schedules(state)
    if t["cli_cases"]:
        files["tests/test_cli.py"] = render_test_cli(state)
    for name, body in state["recipes"].items():
        files[f"docs/recipes/{name}"] = body
    files.update(state["misc"])
    return files
