"""Check the hidden reference resolver and the reference solution against the
worked examples in environment/docs, plus a few edge cases the docs define.

Both implementations must give the documented result. Run from the task dir:
    python3 -m pytest -q generator/test_doc_examples.py
(needs pyyaml for the solution module).
"""

import os
import sys

sys.dont_write_bytecode = True

import pytest

TASK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(TASK, "tests"))
sys.path.insert(0, os.path.join(TASK, "solution"))

import migrate  # noqa: E402
import reference_resolver  # noqa: E402


def via_reference(path):
    return reference_resolver.resolve_service(path)


def via_solution(path):
    statements = list(migrate.tokenize(path))
    out = {"base": migrate.Context(statements, None).tree()}
    for env in migrate.ENVS:
        out[env] = migrate.Context(statements, env).tree()
    return out


IMPLEMENTATIONS = [via_reference, via_solution]


def write(tmp_path, files):
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))
    return str(tmp_path / "services" / "svc.ini")


class ABSENT_KEY:
    """Expected result: the mapping at the path lacks this key."""

    def __init__(self, key):
        self.key = key


CASES = [
    # (description, files, context, dotted path, expected)
    ("continuation joins without a separator",
     {"services/svc.ini": "[http]\nallowed_origins = a, \\\n    b\n"},
     "base", "http.allowed_origins", ["a", "b"]),
    ("blank after = then # is a comment",
     {"services/svc.ini": "[service]\ndescription = # note\n"},
     "base", "service.description", ""),
    ("# right after = is text",
     {"services/svc.ini": "[service]\ndescription =#x\n"},
     "base", "service.description", "#x"),
    ("# inside a URL is text",
     {"services/svc.ini": "[upstream \"a\"]\nurl = https://h.example/a#top ; c\n"},
     "base", "upstreams.a.url", "https://h.example/a#top"),
    ("a;b is one list item",
     {"services/svc.ini": "[service]\ntags = a;b\n"},
     "base", "service.tags", ["a;b"]),
    ("1h30m", {"services/svc.ini": "[http]\nrequest_timeout = 1h30m\n"},
     "base", "http.request_timeout_ms", 5400000),
    ("1.5s", {"services/svc.ini": "[http]\nrequest_timeout = 1.5s\n"},
     "base", "http.request_timeout_ms", 1500),
    ("bare duration is seconds", {"services/svc.ini": "[http]\nidle_timeout = 45\n"},
     "base", "http.idle_timeout_ms", 45000),
    ("1.5GiB", {"services/svc.ini": "[cache]\nmax_size = 1.5GiB\n"},
     "base", "cache.max_size_bytes", 1610612736),
    ("0.5MB", {"services/svc.ini": "[cache]\nmax_size = 0.5MB\n"},
     "base", "cache.max_size_bytes", 500000),
    ("size with a space", {"services/svc.ini": "[cache]\nmax_size = 2 KiB\n"},
     "base", "cache.max_size_bytes", 2048),
    ("int with underscores", {"services/svc.ini": "[limits]\nqueue_depth = 10_000\n"},
     "base", "limits.queue_depth", 10000),
    ("timeout = 30 becomes 30s", {"services/svc.ini": "[http]\ntimeout = 30\n"},
     "base", "http.request_timeout_ms", 30000),
    ("size_mb is mebibytes", {"services/svc.ini": "[cache]\nsize_mb = 2\n"},
     "base", "cache.max_size_bytes", 2097152),
    ("verbose false is info", {"services/svc.ini": "[logging]\nverbose = OFF\n"},
     "base", "logging.level", "info"),
    ("[db] pool sets database.pool_size",
     {"services/svc.ini": "[db]\npool = 10\n"},
     "base", "database.pool_size", 10),
    ("deprecated key acts at its position",
     {"services/svc.ini": "[http]\nkeep_alive = no\nkeepalive = yes\n[http]\n"},
     "base", "http.keep_alive", True),
    ("reference through a deprecated name",
     {"services/svc.ini": "[db]\nhost = h\n[service]\ndescription = on ${db.host}\n"},
     "base", "service.description", "on h"),
    ("reference gets the text before conversion",
     {"services/svc.ini": "[http]\nrequest_timeout = 30s\n[service]\ndescription = t=${http.request_timeout}\n"},
     "base", "service.description", "t=30s"),
    ("$${ is a literal ${ and is not rescanned",
     {"services/svc.ini": "[service]\nname = $${x}\ndescription = <${service.name}>\n"},
     "base", "service.description", "<${x}>"),
    ("single quotes are literal",
     {"services/svc.ini": "[service]\ndescription = '${service.name} \\n'\nname = n\n"},
     "base", "service.description", "${service.name} \\n"),
    ("double-quote escapes",
     {"services/svc.ini": "[service]\ndescription = \"a\\\"b\\\\c\\td\" ; c\n"},
     "base", "service.description", "a\"b\\c\td"),
    ("interpolation is per environment",
     {"services/svc.ini": "[http]\nport = 80\npublic_url = x:${http.port}\n[http@production]\nport = 443\n"},
     "production", "http.public_url", "x:443"),
    ("override sections come after all base sections",
     {"services/svc.ini": "[limits@staging]\nrate = 1\n[limits]\nrate = 2\n"},
     "staging", "limits.rate", 1),
    ("+= on an unset list acts like =",
     {"services/svc.ini": "[service]\ntags += a\ntags += b\n"},
     "base", "service.tags", ["a", "b"]),
    ("empty value empties a list",
     {"services/svc.ini": "[service]\ntags = a\ntags =\ntags += c\n"},
     "base", "service.tags", ["c"]),
    ("include path is relative to the including file; re-include resets",
     {"services/svc.ini": "%include ../shared/a.ini\n[limits]\nrate = 5\n%include ../shared/sub/b.ini\n",
      "shared/a.ini": "[limits]\nrate = 1\n",
      "shared/sub/b.ini": "%include ../a.ini\n"},
     "base", "limits.rate", 1),
    ("section is restored after an include",
     {"services/svc.ini": "[limits]\n%include ../shared/c.ini\nrate = 7\n",
      "shared/c.ini": "[limits@production]\nrate = 9\n"},
     "base", "limits.rate", 7),
    ("BOM and CRLF are ignored, names are case-insensitive",
     {"services/svc.ini": "\ufeff[HTTP]\r\nPort = 81\r\n[Logging@Production]\r\nLEVEL = WARN\r\n"},
     "production", "logging.level", "warn"),
    ("bool spellings",
     {"services/svc.ini": "[features]\nA = On\nb = 0\n"},
     "base", "features", {"a": True, "b": False}),
    # ---- v2 rules
    ("%include? of a missing file is ignored",
     {"services/svc.ini": "[limits]\nrate = 1\n%include? ../shared/nope.ini\n"},
     "base", "limits.rate", 1),
    ("%include? path is relative to the including file",
     {"services/svc.ini": "%include ../shared/sub/a.ini\n",
      "shared/sub/a.ini": "%include? b.ini ; local\n",
      "shared/sub/b.ini": "[limits]\nrate = 3\n"},
     "base", "limits.rate", 3),
    ("%unset removes a value; a later += starts a new list",
     {"services/svc.ini": "[service]\ntags = a, b\n%unset tags\ntags += c\n"},
     "base", "service.tags", ["c"]),
    ("%unset with a deprecated name unsets the replacement",
     {"services/svc.ini": "[http]\nkeep_alive = yes\n[http@production]\n%unset keepalive ; lb\n"},
     "production", "http", ABSENT_KEY("keep_alive")),
    ("%unset in [db] with the old key name",
     {"services/svc.ini": "[database]\npool_size = 4\n[db@staging]\n%unset pool\n"},
     "staging", "database", ABSENT_KEY("pool_size")),
    ("documented inheritance example: own overrides after the parent's",
     {"services/svc.ini": "%environment staging inherits production\n[http@staging]\nport = 8443\n"
                          "[http@production]\nport = 443\n"},
     "staging", "http.port", 8443),
    ("inheritance: the parent's overrides apply",
     {"services/svc.ini": "[http]\nport = 80\n[http@production]\nport = 443\ntls = on\n"
                          "%environment staging inherits production\n"},
     "staging", "http.tls", True),
    ("inheritance is transitive and may be declared in an included file",
     {"services/svc.ini": "[limits]\nrate = 1\n[limits@production]\nburst = 9\n"
                          "%include ../shared/e.ini\n%environment development inherits staging\n",
      "shared/e.ini": "%environment STAGING inherits Production\n"},
     "development", "limits.burst", 9),
    ("inheritance does not touch the base context",
     {"services/svc.ini": "%environment development inherits production\n[limits]\nrate = 1\n"
                          "[limits@production]\nrate = 2\n"},
     "base", "limits.rate", 1),
    ("an %unset inherited from the parent",
     {"services/svc.ini": "%environment development inherits production\n[limits]\nrate = 1\n"
                          "[limits@production]\n%unset rate\n"},
     "development", "limits", ABSENT_KEY("rate")),
    ("default used for a missing key",
     {"services/svc.ini": "[service]\ndescription = ${service.region:-global}\n"},
     "base", "service.description", "global"),
    ("default used for an empty value",
     {"services/svc.ini": "[service]\nregion = eu\ndescription = ${service.region:-global}\n"
                          "[service@development]\nregion =\n"},
     "development", "service.description", "global"),
    ("no default needed when the key has a value",
     {"services/svc.ini": "[service]\nregion = eu\ndescription = ${service.region:-global}\n"},
     "base", "service.description", "eu"),
    ("default text is not scanned",
     {"services/svc.ini": "[service]\ndescription = ${service.region:-a$$b ${x}\n"},
     "base", "service.description", "a$$b ${x"),
    ("$$ is one $",
     {"services/svc.ini": "[service]\ndescription = cost $$5 and $${HOME} and $$$${x} and $x\n"},
     "base", "service.description", "cost $5 and ${HOME} and $${x} and $x"),
    ("$$ inside double quotes",
     {"services/svc.ini": "[service]\ndescription = \"$$1 ; not a comment\"\n"},
     "base", "service.description", "$1 ; not a comment"),
    ("$$ is kept in single quotes",
     {"services/svc.ini": "[service]\ndescription = '$$1'\n"},
     "base", "service.description", "$$1"),
    ("2.7KiB rounds down", {"services/svc.ini": "[http]\nmax_body = 2.7KiB\n"},
     "base", "http.max_body_bytes", 2764),
    ("0.0015s rounds down", {"services/svc.ini": "[http]\nrequest_timeout = 0.0015s\n"},
     "base", "http.request_timeout_ms", 1),
    ("exact decimal: 8.2MB", {"services/svc.ini": "[logging]\nrotate_size = 8.2MB\n"},
     "base", "logging.rotate_size_bytes", 8200000),
    ("exact decimal: 4.1m", {"services/svc.ini": "[http]\nidle_timeout = 4.1m\n"},
     "base", "http.idle_timeout_ms", 246000),
    ("parts are added before rounding",
     {"services/svc.ini": "[http]\nidle_timeout = 0.0006s0.0006s\n"},
     "base", "http.idle_timeout_ms", 1),
    ("debug -> verbose -> level", {"services/svc.ini": "[logging]\ndebug = on\n"},
     "base", "logging.level", "debug"),
    ("reference through a chained deprecated name",
     {"services/svc.ini": "[logging]\nlevel = warn\n[service]\ndescription = ${logging.debug}\n"},
     "base", "service.description", "warn"),
]


def dig(tree, dotted):
    cur = tree
    for part in dotted.split("."):
        cur = cur[part]
    return cur


@pytest.mark.parametrize("impl", IMPLEMENTATIONS, ids=lambda f: f.__name__)
@pytest.mark.parametrize("case", CASES, ids=[c[0] for c in CASES])
def test_documented_behaviour(tmp_path, impl, case):
    _, files, context, path, expected = case
    result = impl(write(tmp_path, files))
    if isinstance(expected, ABSENT_KEY):
        section = dig(result[context], path) if path in result[context] else {}
        assert expected.key not in section
        return
    value = dig(result[context], path)
    assert type(value) is type(expected) and value == expected


def test_environment_diff_writes_null_for_a_lost_key():
    base = {"http": {"port": 80, "keep_alive": True}, "features": {"a": True}}
    prod = {"http": {"port": 80}}
    assert migrate.difference(base, prod) == {"http": {"keep_alive": None}, "features": None}
