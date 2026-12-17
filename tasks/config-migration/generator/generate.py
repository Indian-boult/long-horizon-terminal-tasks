#!/usr/bin/env python3
"""Generate the legacy config tree for tasks/config-migration.

Deterministic (fixed seed, stdlib only). Writes:
  environment/legacy/shared/**.ini      hand-written shared fragments
  environment/legacy/services/*.ini     34 generated and 6 hand-written service files
  tests/legacy_snapshot.tar.gz          pristine copy for the verifier
  tests/legacy_manifest.json            sha256 of every legacy file
  tests/service-config.schema.json      verifier copy of the schema
  generator/coverage.json               which services exercise which trap

Every service is resolved with the hidden reference resolver as a smoke test, so
a generated file with a dangling reference or a bad value fails here.

Usage: python3 generator/generate.py   (from the task directory)
"""

import gzip
import hashlib
import io
import json
import os
import random
import shutil
import sys
import tarfile

sys.dont_write_bytecode = True

TASK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEGACY = os.path.join(TASK, "environment", "legacy")
sys.path.insert(0, os.path.join(TASK, "tests"))
import reference_resolver  # noqa: E402

SEED = 20261217

# --------------------------------------------------------------------------
# Shared fragments. Paths are relative to legacy/shared/.

SHARED = {
    "base.ini": """\
# Platform defaults. Every service includes this file first.
# Keep it small: more than thirty services depend on it.

[logging]
level = info
format = json
destinations = stdout

[limits]
max_connections = 512
rate = 200
burst = 400

[http]
bind = 0.0.0.0
keepalive = yes            ; old spelling, still accepted
idle_timeout = 75s
max_body = 1MiB
request_timeout = 30s

# Per-site additions. Most installations do not have this file.
%include? site/base-site.ini
""",
    "edge/tls.ini": """\
# TLS termination for internet-facing listeners.
# Re-applies the platform defaults so every edge listener runs with them.
%include ../base.ini

[http@staging]
tls = on

[http@production]
tls = on
port = 443
""",
    "edge/public.ini": """\
# Plain listener behind the shared load balancer (TLS ends at the balancer).
[http]
port = 8080

[http@production]
port = 80
""",
    "db/postgres.ini": """\
# Shared Postgres settings.
# Services set [database] host and user (or the old [db] names) themselves.
[db]
port = 5432
pool = 10
connect_timeout = 5
url = postgres://${db.user:-postgres}@${database.host}:${db.port}/${service.name}

[db@staging]
host = pg-staging.internal

[db@production]
host = pg-main.internal
pool = 40
""",
    "db/replica.ini": """\
# Read replica. Include after db/postgres.ini.
[database]
read_only = true

[database@production]
host = pg-replica.internal
""",
    "cache/redis.ini": """\
[cache]
backend = redis
size_mb = 256
ttl = 5m
servers = redis-a.internal:6379, redis-b.internal:6379

[cache@development]
servers = localhost:6379
size_mb = 32
""",
    "cache/memory.ini": """\
[cache]
backend = memory
max_size = 64MB
ttl = 90
""",
    "logging/files.ini": """\
[logging]
destinations += file:/var/log/${service.name}/app.log
rotate_size = 50MB
retention = 14d

[logging@development]
verbose = yes
""",
    "logging/audit.ini": """\
; Audit trail shipping. Retention is a compliance requirement, do not shorten.
[logging]
destinations += syslog://audit.internal:514
format = TEXT
retention = 400d
""",
    "regions/eu.ini": """\
[service]
region = eu
maintenance_window = 03:00

[http]
allowed_origins += https://eu.example.net

%include? eu-local.ini     ; cluster-local additions, if this cluster has any
""",
    "regions/nordic.ini": """\
# Oslo cluster
[service]
region = no
maintenance_window = 22:30

[http]
allowed_origins += https://no.example.net

%include? nordic-local.ini     ; cluster-local additions, if this cluster has any
""",
    "regions/nordic-local.ini": """\
# Local additions for the Oslo cluster.
[http@production]
allowed_origins += https://no-backup.example.net

[service@production]
%unset maintenance_window      ; production follows the cluster-wide window
""",
    "envs/staging-mirrors-production.ini": """\
# Staging runs as a copy of production: it gets every production override,
# then its own [section@staging] overrides on top.
%environment staging inherits production
""",
    "common/origin.ini": """\
# Media origin pool. Included by services and by site-local fragments.
[upstream "origin"]
url = http://origin.internal:8080/media
hosts = origin-1.internal, origin-2.internal
timeout = 2.5s
""",
    "local/edge-cache.ini": """\
# Site-local settings for edge-cache on this installation.
%include ../common/origin.ini

[cache]
backend = memory
max_size = 0.7GiB
ttl = 0.333333h

[upstream "origin"@production]
%unset hosts            ; production finds the origin through service discovery
""",
    "local/cron-hub.ini": """\
# Site-local settings for cron-hub on this installation.
%environment staging inherits production

[limits@production]
rate = 5
burst = 5
""",
    "regions/us.ini": """\
[service]
region = us
maintenance_window = 14:45

[http]
allowed_origins += https://us.example.net
""",
    "upstreams/auth.ini": """\
[upstream "auth"]
url = http://auth.internal:8080/verify#v2
timeout = 2s
retries = 3

[upstream "auth"@production]
hosts = auth-1.internal, auth-2.internal
""",
    "upstreams/search.ini": """\
[upstream "search"]
url = "http://search.internal:9200/_search?q=* ; scored"
timeout = 1500ms
weight = 2
hosts = search-1.internal, \\
        search-2.internal

[upstream "search"@production]
timeout = 3s
hosts += search-3.internal
""",
    "features/platform.ini": """\
[features]
new_ui = off
strict_cors = yes
legacy_auth = 1
""",
    "limits/batch.ini": """\
[limits]
rate = 20
burst = 20
queue_depth = 10_000

[limits@production]
queue_depth = 250_000
""",
}

# Traps a shared fragment brings into every service that includes it.
SHARED_TRAPS = {
    "base.ini": {"deprecated_base", "optional_include_missing"},
    "regions/eu.ini": {"optional_include_missing"},
    "regions/nordic.ini": {"yaml_implicit_types", "optional_include_present",
                           "unset_in_environment"},
    "envs/staging-mirrors-production.ini": {"env_inheritance"},
    "edge/tls.ini": {"include_relative_path", "include_two_depths"},
    "db/postgres.ini": {"deprecated_section", "deprecated_override", "deprecated_reference",
                        "env_interpolation", "bare_int_duration", "reference_default"},
    "db/replica.ini": set(),
    "cache/redis.ini": {"deprecated_override"},
    "cache/memory.ini": {"decimal_size_units", "bare_int_duration"},
    "logging/files.ini": {"plus_equals", "decimal_size_units", "deprecated_override"},
    "logging/audit.ini": {"plus_equals", "enum_case"},
    "regions/us.ini": {"yaml_implicit_types"},
    "upstreams/auth.ini": {"url_hash_not_comment", "upstream_timeout_not_deprecated"},
    "upstreams/search.ini": {"quoted_comment_chars", "continuation_line", "plus_equals",
                             "upstream_timeout_not_deprecated"},
}

NAMES = [
    "ingest-gateway", "thumbnailer", "search-indexer", "notify-worker", "session-broker",
    "feed-ranker", "upload-receiver", "media-transcoder", "audit-trail", "geo-lookup",
    "rate-guard", "link-shortener", "report-builder", "schedule-runner", "inventory-sync",
    "profile-store", "comment-moderator", "email-dispatch", "webhook-relay", "metrics-rollup",
    "config-watcher", "image-edge", "pdf-renderer", "queue-janitor", "tenant-router",
    "token-minter", "catalog-api", "map-tiler", "translation-cache", "spam-filter",
    "backup-agent", "status-page", "ticket-desk", "chat-presence",
]
TEAMS = ["platform", "media", "search", "growth", "data", "messaging", "identity", "storage"]
VERSIONS = ["1.10", "2.0", "3.4.1", "1.9", "0.12", "4.2", "2.10", "5.0.3"]
CREATED = ["2019-04-02", "2020-11-17", "2021-06-30", "2022-01-05", "2023-09-12", "2024-03-08"]
PLAIN_TAGS = ["edge", "internal", "batch", "pii", "gdpr", "beta", "tier2", "legacy", "core"]
YAML_TAGS = ["on", "yes", "off", "null", "true"]

# --------------------------------------------------------------------------
# Hand-written services. Not built from the template above: each one combines
# several rare constructs in its own layout, so that checking a few template
# services by hand does not show every rule. Traps are listed by hand.

HANDWRITTEN = {
    "archive-export": ("""\
# Archive export: moves closed tenants to cold storage every night.
# Staging replays production traffic, and development follows staging.
%environment development inherits staging   ; staging follows production, see envs/ below

[service@production]
description = "Archive export ($$0.40 per GB-month, ${service.region:-global} bucket)"

[service]
name = archive-export
owner = storage
host = archive-export.svc.internal
tier = batch
tags = batch, cold-storage
version = 2.10
created = 2021-06-30
description = Archive export for the ${service.region:-global} bucket

%include ../shared/base.ini
%include ../shared/regions/eu.ini
%include ../shared/envs/staging-mirrors-production.ini

[http]
port = 8410
public_url = https://${service.host}:${http.port}/exports
max_body = 0.7GiB

[db]
host = localhost
user = archive_export
%include ../shared/db/postgres.ini

[database@staging]
%unset pool          ; staging uses the driver default pool size

[cache]
%include ../shared/cache/redis.ini
ttl = 0.333333h

[logging@development]
debug = yes

[service@staging]
region =             ; staging buckets are not regional
""", {"env_inheritance", "inheritance_chain", "double_dollar", "reference_default",
      "default_on_empty", "unset_deprecated_name", "unset_in_environment", "size_rounded_down",
      "duration_rounded_down", "deprecated_chain", "section_restored_after_include",
      "deprecated_section", "yaml_implicit_types", "optional_include_missing"}),

    "edge-cache": ("""\
; Edge cache in front of the media origin.
[service]
name = edge-cache
team = media
host = edge-cache.svc.internal
tier = critical
tags = edge, cdn
version = 3.4.1
created = 2022-01-05

%include ../shared/base.ini
%include ../shared/edge/tls.ini
%include ../shared/common/origin.ini

[upstream "origin"]
hosts = origin-canary.internal    ; the site-local include below applies origin.ini again
weight = 3

%include? ../shared/local/edge-cache.ini
%include? ../shared/local/edge-cache-extra.ini   ; not present on this site

[http]
port = 8443
public_url = https://${service.host}:${http.port}/
max_body = 1.3MiB
idle_timeout = 4.1m
""", {"optional_include_present", "optional_include_missing", "include_two_depths",
      "reinclude_reset", "unset_in_environment", "size_rounded_down", "duration_rounded_down",
      "exact_decimal", "deprecated_base", "env_interpolation", "yaml_implicit_types"}),

    "sms-gateway": ("""\
# SMS gateway. Delivery receipts must reach the audit trail in every environment.
%include ../shared/base.ini

[logging]
%unset destinations                    ; no stdout logging for this service
destinations += syslog://sms-audit.internal:514
format = text

[http]
%unset idle_timeout
port = 8025
public_url = http://${service.host}:${http.port}/send

%include ../shared/regions/us.ini
%include ../shared/base.ini            ; platform defaults again, logging destinations included

[logging]
destinations += file:/var/log/sms-gateway/app.log
rotate_size = 8.2MB
level = warn

[logging@production]
debug = no

[service]
name = sms-gateway
owner = messaging
host = sms-gateway.svc.internal
tier = Critical
tags = pii, \\
       messaging
version = 5.0.3
created = 2019-04-02
description = "Owned by ${service.owner:-the messaging on-call}"

[service@development]
owner =                                ; nobody owns the development copy

[upstream "carrier"]
url = https://carrier.example.net/v3/messages?key=$${CARRIER_KEY}
timeout = 8s
retries = 2
""", {"unset_base", "plus_equals", "unset_then_append", "reinclude_reset", "exact_decimal",
      "deprecated_chain", "default_on_empty", "reference_default", "enum_case",
      "continuation_line", "dollar_escape", "yaml_implicit_types", "deprecated_base"}),

    "cron-hub": ("""\
# Cron hub: runs scheduled jobs for other services.
[service]
name = cron-hub
owner = platform
host = cron-hub.svc.internal
tier = standard
tags = internal, scheduler
version = 1.9
created = 2020-11-17
maintenance_window = 04:15
description = "Job templates use $$$${job.id}; billed at $$1 per 1000 runs"

%include ../shared/base.ini
%include? ../shared/local/cron-hub.ini

[http]
port = 8130
public_url = https://${service.host:-cron-hub.internal}:${http.port}/jobs

[service@production]
%unset host          ; production reaches the hub through the scheduler DNS name

[limits]
queue_depth = 50_000

[http@staging]
port = 8131
""", {"optional_include_present", "env_inheritance", "reference_default",
      "unset_in_environment", "double_dollar", "env_interpolation", "yaml_implicit_types",
      "optional_include_missing", "deprecated_base"}),

    "font-server": ("""\
# Font server: serves web fonts to the storefront.
%include ../shared/base.ini
%include ../shared/features/platform.ini

[ service ]
name = font-server
team = storefront
host = font-server.svc.internal
tier = standard
tags = edge, static
version = 0.12
created = 2023-09-12

[ http ]
port = 8088
public_url = https://${service.host}:${http.port}/fonts
idle_timeout = 4.1m
max_body = 2.7KiB

[cache]
%include ../shared/cache/memory.ini
ttl = 0.333333h

[logging]
debug = off

[features@production]
%unset legacy_auth
new_ui = on

%environment development inherits production
""", {"exact_decimal", "size_rounded_down", "duration_rounded_down", "deprecated_chain",
      "unset_in_environment", "env_inheritance", "section_restored_after_include",
      "deprecated_base", "utf8_bom", "crlf_line_endings", "yaml_implicit_types",
      "optional_include_missing"}),

    "label-printer": ("""\
# Label printer bridge for the warehouse floor.
[service]
name = label-printer
owner = storage
host = label-printer.svc.internal
tier = standard
tags = internal, warehouse
version = 4.2
created = 2024-03-08
description = Prints shipping labels; contact ${service.owner:-ops} (budget $$300/month)

%include ../shared/base.ini
%include ../shared/regions/nordic.ini
%include ../shared/logging/files.ini

[database]
host = localhost
user = label_printer
%include ../shared/db/postgres.ini

[database@development]
user =                 ; development connects with the default role

%include ../shared/upstreams/auth.ini

[upstream "auth"@production]
%unset hosts           ; production uses the auth load balancer

[logging]
rotate_size = 8.2MB

[http]
port = 8099
public_url = http://${service.host}:${http.port}/print

%environment development inherits staging

[http@staging]
port = 8199
""", {"default_on_empty", "reference_default", "double_dollar", "unset_in_environment",
      "optional_include_present", "exact_decimal", "env_inheritance", "plus_equals",
      "env_interpolation", "yaml_implicit_types", "url_hash_not_comment",
      "deprecated_override", "optional_include_missing", "deprecated_base"}),
}
# font-server is stored with a byte order mark and Windows line endings.
HANDWRITTEN_ENCODING = {"font-server": ("﻿", "\r\n")}



def title(name):
    return name.replace("-", " ").title()


class Service:
    def __init__(self, index, name, rng):
        self.index = index
        self.name = name
        self.rng = rng
        self.lines = []
        self.traps = set()
        self.includes = []

    def add(self, *lines):
        self.lines.extend(lines)

    def include(self, rel):
        self.includes.append(rel)
        self.add("%include ../shared/" + rel)
        self.traps |= SHARED_TRAPS.get(rel, set())


def build(index, name, rng):
    s = Service(index, name, rng)
    k = index  # deterministic rotation so every trap lands on several services
    team = TEAMS[k % len(TEAMS)]
    s.add("# %s service configuration" % title(name),
          "# Maintained by the %s team. Ask in the team channel before changing limits." % team,
          "")
    s.include("base.ini")
    region = ["regions/eu.ini", "regions/nordic.ini", "regions/us.ini", None][k % 4]
    if region:
        s.include(region)
    if k % 10 == 0:
        s.include("envs/staging-mirrors-production.ini")
    s.add("")

    # ---- [service]
    header = "[service]" if k % 7 != 3 else "[Service]"
    if k % 7 == 3:
        s.traps.add("case_insensitive_names")
    s.add(header, "name = " + name)
    if k % 3 == 0:
        s.add("team = " + team)                    # deprecated plain rename
        s.traps.add("deprecated_base")
    else:
        s.add("owner = " + team)
    if k % 5 == 3:
        s.add("host = %s.${service.region:-global}.svc.internal" % name)
        s.traps.add("reference_default")
    else:
        s.add("host = %s.svc.internal" % name)
    s.add("tier = " + ["standard", "critical", "batch", "Standard"][k % 4])
    if k % 4 == 3:
        s.traps.add("enum_case")
    tags = rng.sample(PLAIN_TAGS, 2)
    if k % 5 == 1:
        tags.append(YAML_TAGS[(k // 5) % len(YAML_TAGS)])
        s.traps.add("yaml_implicit_types")
    if k % 6 == 2:
        # list reset followed by appends
        s.add("tags = " + ", ".join(tags), "tags =", "tags += " + tags[0], "tags += migrated")
        s.traps.add("list_reset")
    elif k % 6 == 5:
        s.add("tags = %s, \\" % tags[0], "       " + ", ".join(tags[1:]))
        s.traps.add("continuation_line")
    else:
        s.add("tags = " + ", ".join(tags))
    desc_kind = k % 9
    if desc_kind == 0:
        s.add('description = "Handles %s: requests # not a comment"' % name.split("-")[0])
        s.traps |= {"quoted_comment_chars", "yaml_implicit_types"}
    elif desc_kind == 1:
        s.add("description = '%s; template placeholders like ${user.id} pass through'" % title(name))
        s.traps.add("single_quoted_literal")
    elif desc_kind == 2:
        s.add("description = *%s* owned by ${service.team}" % title(name))
        s.traps |= {"deprecated_reference", "yaml_implicit_types"}
        if k % 3 != 0:
            # owner is set under its new name; the old-name reference still resolves to it
            pass
    elif desc_kind == 3:
        s.add("description = %s;batch jobs only   ; trailing comment" % title(name))
        s.traps.add("semicolon_in_value")
    elif desc_kind == 4:
        s.add('description = ""')
        s.traps.add("yaml_implicit_types")
    elif desc_kind == 5:
        s.add("description = !important: keep %s warm" % name)
        s.traps.add("yaml_implicit_types")
    elif desc_kind == 6:
        s.add("description = '%s (literal $${HOME})'" % title(name))
        s.traps.add("single_quoted_literal")
    elif desc_kind == 7:
        s.add('description = "Line one\\nLine two\\t(tabbed)"')
    else:
        s.add("description = %s service, billed at $$0.02 per call" % title(name))
        s.traps.add("double_dollar")
    s.add("version = " + VERSIONS[k % len(VERSIONS)])
    if VERSIONS[k % len(VERSIONS)] in ("1.10", "2.0", "1.9", "0.12", "4.2", "2.10"):
        s.traps.add("yaml_implicit_types")
    s.add("created = " + CREATED[k % len(CREATED)])
    s.traps.add("yaml_implicit_types")
    s.add("")

    # ---- [http]
    edge = ["tls", "public", "none"][k % 3]
    # Services in reset_case set base.ini keys and only then include edge/tls.ini,
    # which includes base.ini again and so puts the platform values back.
    reset_case = edge == "tls" and k % 2 == 0
    effective = not reset_case   # False: the base.ini keys below are reset later
    if edge == "tls" and not reset_case:
        s.include("edge/tls.ini")
        s.add("")
    http_header = "[http]" if k % 7 != 4 else "[HTTP]"
    if k % 7 == 4:
        s.traps.add("case_insensitive_names")
    s.add(http_header)
    if edge != "public":
        port = 8000 + (k * 37) % 900
        if k % 5 == 2:
            s.add("Port = %d   # main listener" % port)
            s.traps |= {"case_insensitive_names", "inline_comment"}
        else:
            s.add("port = %d" % port)
    if k % 4 == 1:
        s.add("bind = ::")
        if effective:
            s.traps.add("yaml_implicit_types")
    path = ["v1", "api", "#/home", "$${tenant}/api", "v2/public"][k % 5]
    s.add("public_url = https://${service.host}:${http.port}/" + path)
    if edge in ("tls", "public"):
        s.traps.add("env_interpolation")
    if path == "#/home":
        s.traps.add("url_hash_not_comment")
    if path.startswith("$${"):
        s.traps.add("dollar_escape")
    if k % 4 == 0:
        s.add("timeout = %d" % (10 + k))            # deprecated, bare seconds
        if effective:
            s.traps |= {"deprecated_base", "bare_int_duration"}
    elif k % 4 == 2:
        s.add("request_timeout = 1m30s")
    if k % 5 == 3:
        s.add("max_body = 2.5MB")
        if effective:
            s.traps.add("decimal_size_units")
    elif k % 10 == 9:
        s.add("max_body = 2.7KiB")
        if effective:
            s.traps.add("size_rounded_down")
    elif k % 5 == 4:
        s.add("max_body = 512KiB")
    if k % 6 == 1:
        s.add("idle_timeout = 1.5m")
        s.traps.add("fractional_units")
    if k % 13 == 9:
        s.add("idle_timeout = 4.1m")
        if effective:
            s.traps.add("exact_decimal")
    if k % 3 == 1:
        s.add("allowed_origins += https://app.example.net, \\",
              "                   https://admin.example.net")
        s.traps |= {"plus_equals", "continuation_line"}
    if k % 8 == 5:
        s.add("keep_alive = no")                    # after the deprecated base value
        if effective:
            s.traps.add("deprecated_and_new_order")
    if k % 10 == 7:
        s.add("%unset idle_timeout        ; long-lived streams, no idle cut-off")
        if effective:
            s.traps.add("unset_base")
    s.add("")

    if reset_case:
        s.add("# tuned for this service", "[limits]", "rate = %d" % (40 + k), "")
        s.add("[logging]", "level = warn", "")
        s.include("edge/tls.ini")
        s.traps.add("reinclude_reset")
    elif edge == "public":
        s.include("edge/public.ini")
    if not reset_case:
        s.add("", "[limits]")
        if k % 4 == 2:
            # Batch services pull in the batch limits inside their [limits] block and
            # keep writing [limits] keys after the include (the section is restored).
            s.add("%include ../shared/limits/batch.ini", "rate = %d" % (30 + k))
            s.traps.add("section_restored_after_include")
        s.add("max_connections = %d" % (256 * (1 + k % 4)))
    s.add("")

    # ---- database
    if k % 3 != 2:
        use_old = k % 2 == 0
        sec = "[db]" if use_old else "[database]"
        if use_old:
            s.traps.add("deprecated_section")
        s.add(sec, "host = localhost", "user = " + name.replace("-", "_"))
        if k % 5 == 0:
            s.add("pool = 15")
        s.add("")
        s.include("db/postgres.ini")
        if k % 4 == 3:
            s.include("db/replica.ini")
        if k % 6 == 1:
            s.add("", "[database@staging]", "pool_size = 5")
        if k % 10 == 1:
            s.add("", sec[:-1] + "@development]",
                  "%unset pool           ; development uses the driver default")
            s.traps |= {"unset_deprecated_name", "unset_in_environment"}
        if k % 7 == 0:
            s.add("", "[database@development]",
                  "user =                ; development connects with the default role")
            s.traps.add("default_on_empty")
        s.add("")

    # ---- cache
    cache = ["redis", "memory", None][k % 3 if k % 2 == 0 else (k + 1) % 3]
    if cache == "redis":
        s.include("cache/redis.ini")
        if k % 4 == 2:
            s.add("", "[cache]", "ttl = 0.5h")
            s.traps.add("fractional_units")
    elif cache == "memory":
        s.include("cache/memory.ini")
        if k % 5 == 0:
            s.add("", "[cache]", "max_size = 1.5GiB")
            s.traps.add("fractional_units")
    s.add("")

    # ---- logging
    if k % 2 == 1:
        s.include("logging/files.ini")
    if k % 5 == 4:
        s.include("logging/audit.ini")
    if k % 7 == 2:
        s.add("", "[Logging@Production]", "LEVEL = WARN")
        s.traps |= {"case_insensitive_names", "enum_case"}
    if k % 8 == 1:
        s.add("", "[logging]", "verbose = yes", "level = error")
        s.traps.add("deprecated_and_new_order")
    if k % 11 == 6:
        s.add("", "[logging]", "rotate_size = 8.2MB")
        s.traps.add("exact_decimal")
    if k % 9 == 3:
        s.add("", "[logging@staging]", "debug = on")
        s.traps.add("deprecated_chain")
    s.add("")

    # ---- upstreams
    if k % 3 == 0:
        s.include("upstreams/auth.ini")
    if k % 4 == 1:
        s.include("upstreams/search.ini")
    if k % 5 == 2:
        s.add("", '[upstream "event-export"]', "url = http://export.internal:7000/push",
              "timeout = 45", "retries = 5")
        s.traps.add("bare_int_duration")
    s.add("")

    # ---- features
    s.include("features/platform.ini")
    s.add("", "[features]")
    flags = rng.sample(["fast_path", "async_ack", "shadow_writes", "gzip", "prefetch"], 2)
    s.add("%s = %s" % (flags[0], ["on", "Off", "TRUE", "0", "no"][k % 5]))
    s.add("%s = %s" % (flags[1], ["yes", "false", "1", "ON"][k % 4]))
    s.traps.add("bool_spellings")
    if k % 6 == 3:
        s.add("strict_cors = no")
    s.add("")

    # ---- environment overrides written in the service file itself
    if k % 3 == 1:
        s.add("[http@production]", "allowed_origins += https://partners.example.net")
        s.traps.add("plus_equals")
        if k % 2 == 1:
            s.add("timeout = 120")                  # deprecated key in an override
            s.traps.add("deprecated_override")
        s.add("")
    if k % 4 == 0:
        s.add("[http@staging]", "port = %d" % (9000 + k), "")
        s.traps.add("env_interpolation")
    if k % 5 == 1:
        s.add("[limits@production]", "rate = %d" % (1000 + 10 * k), "burst = 2_000", "")
    if k % 6 == 4:
        s.add("[service@development]", "host = localhost", "")
        s.traps.add("env_interpolation")
    if k % 7 == 5:
        s.add("[features@staging]", "new_ui = on", "")
    if k % 7 == 6:
        s.add("[http@production]",
              "%unset keepalive      ; the production balancer manages keep-alive", "")
        s.traps |= {"unset_deprecated_name", "unset_in_environment"}
    if k % 9 == 6:
        s.add("[features@production]", "%unset legacy_auth", "")
        s.traps.add("unset_in_environment")
    if k % 8 == 6:
        s.add("[http@staging]", "%unset allowed_origins",
              "allowed_origins += https://staging.example.net", "")
        s.traps |= {"unset_in_environment", "unset_then_append"}
    if k % 10 == 8:
        s.add("[service@development]", "region =      ; development is not tied to a region", "")
        s.traps.add("default_on_empty")
    if k % 10 == 5:
        s.include("envs/staging-mirrors-production.ini")
        s.add("%environment development inherits staging   ; developers test against staging", "")
        s.traps.add("inheritance_chain")

    # Last: a re-include of base.ini with nothing changed in between is harmless.
    text = "\n".join(s.lines).rstrip("\n") + "\n"
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    encoding_traps = set()
    if k % 11 == 4:
        text = "﻿" + text
        encoding_traps.add("utf8_bom")
    if k % 9 == 7:
        text = text.replace("\n", "\r\n")
        encoding_traps.add("crlf_line_endings")
    s.traps |= encoding_traps
    return s, text


def deterministic_tar(src_dir, out_path):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for root, dirs, files in os.walk(src_dir):
            dirs.sort()
            for fn in sorted(files):
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, src_dir)
                info = tarfile.TarInfo("legacy/" + rel)
                data = open(full, "rb").read()
                info.size = len(data)
                info.mtime = 0
                info.mode = 0o644
                info.uid = info.gid = 0
                info.uname = info.gname = "root"
                tar.addfile(info, io.BytesIO(data))
    with open(out_path, "wb") as fh:
        with gzip.GzipFile(fileobj=fh, mode="wb", mtime=0, filename="") as gz:
            gz.write(buf.getvalue())


def main():
    rng = random.Random(SEED)
    if os.path.isdir(LEGACY):
        shutil.rmtree(LEGACY)
    for rel, text in SHARED.items():
        path = os.path.join(LEGACY, "shared", rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", newline="") as fh:
            fh.write(text)
    # One shared fragment is stored with Windows line endings.
    crlf = os.path.join(LEGACY, "shared", "cache", "memory.ini")
    with open(crlf, "w", newline="") as fh:
        fh.write(SHARED["cache/memory.ini"].replace("\n", "\r\n"))

    coverage = {}
    os.makedirs(os.path.join(LEGACY, "services"), exist_ok=True)
    for index, name in enumerate(NAMES):
        svc, text = build(index, name, rng)
        path = os.path.join(LEGACY, "services", name + ".ini")
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        for trap in svc.traps:
            coverage.setdefault(trap, []).append(name)
        reference_resolver.resolve_service(path)  # smoke test: must not raise
    for name, (text, traps) in HANDWRITTEN.items():
        bom, newline = HANDWRITTEN_ENCODING.get(name, ("", "\n"))
        path = os.path.join(LEGACY, "services", name + ".ini")
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(bom + text.replace("\n", newline))
        for trap in traps | {"hand_written"}:
            coverage.setdefault(trap, []).append(name)
        reference_resolver.resolve_service(path)

    manifest = {}
    for root, _, files in os.walk(LEGACY):
        for fn in files:
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, LEGACY)
            manifest[rel] = hashlib.sha256(open(full, "rb").read()).hexdigest()
    manifest = dict(sorted(manifest.items()))
    with open(os.path.join(TASK, "tests", "legacy_manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=1)
        fh.write("\n")
    deterministic_tar(LEGACY, os.path.join(TASK, "tests", "legacy_snapshot.tar.gz"))
    # The verifier validates against its own copy of the schema.
    shutil.copyfile(os.path.join(TASK, "environment", "schema", "service-config.schema.json"),
                    os.path.join(TASK, "tests", "service-config.schema.json"))

    coverage = {k: sorted(v) for k, v in sorted(coverage.items())}
    with open(os.path.join(TASK, "generator", "coverage.json"), "w") as fh:
        json.dump(coverage, fh, indent=1)
        fh.write("\n")
    thin = [k for k, v in coverage.items() if len(v) < 2]
    print("services: %d, files: %d" % (len(NAMES) + len(HANDWRITTEN), len(manifest)))
    for k, v in coverage.items():
        print("  %-32s %2d" % (k, len(v)))
    if thin:
        sys.exit("traps with fewer than 2 services: %s" % thin)


if __name__ == "__main__":
    main()
