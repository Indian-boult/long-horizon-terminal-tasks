# Key catalog

Every key that may appear in a legacy file, with its type (see `legacy-format.md`, section 4) and the
name it gets in YAML (see `yaml-format.md`). A key that is not listed here, or that appears in another
section, is an error.

YAML names: a key of type `duration` gets the suffix `_ms` and a key of type `size` gets the suffix
`_bytes` (`request_timeout` becomes `request_timeout_ms`). All other keys keep their name.

## [service]

| Key | Type | Notes |
|---|---|---|
| `name` | string | |
| `owner` | string | team that owns the service |
| `host` | string | |
| `region` | string | short region code such as `eu`, `us`, `no` |
| `tier` | enum | `critical`, `standard`, `batch` |
| `tags` | list | |
| `description` | string | |
| `version` | string | release line such as `1.10`; a string, not a number |
| `maintenance_window` | string | `HH:MM` start time, a string |
| `created` | string | `YYYY-MM-DD`, a string |

## [http]

| Key | Type | Notes |
|---|---|---|
| `port` | int | |
| `bind` | string | listen address |
| `public_url` | string | |
| `request_timeout` | duration | |
| `idle_timeout` | duration | |
| `keep_alive` | bool | |
| `max_body` | size | |
| `allowed_origins` | list | |
| `tls` | bool | |

## [database]

| Key | Type | Notes |
|---|---|---|
| `host` | string | |
| `port` | int | |
| `user` | string | |
| `url` | string | |
| `pool_size` | int | |
| `connect_timeout` | duration | |
| `read_only` | bool | |

## [cache]

| Key | Type | Notes |
|---|---|---|
| `backend` | enum | `memory`, `redis`, `none` |
| `max_size` | size | |
| `ttl` | duration | |
| `servers` | list | |

## [logging]

| Key | Type | Notes |
|---|---|---|
| `level` | enum | `debug`, `info`, `warn`, `error` |
| `format` | enum | `text`, `json` |
| `destinations` | list | |
| `rotate_size` | size | |
| `retention` | duration | |

## [limits]

| Key | Type | Notes |
|---|---|---|
| `max_connections` | int | |
| `rate` | int | requests per second |
| `burst` | int | |
| `queue_depth` | int | |

## [upstream "name"]

One section per upstream service; the quoted name identifies it. The same keys are valid in every
upstream section.

| Key | Type | Notes |
|---|---|---|
| `url` | string | |
| `timeout` | duration | not deprecated: only `[http] timeout` is |
| `retries` | int | |
| `weight` | int | |
| `hosts` | list | |

## [features]

Any key name (letters, digits and `_`) is allowed. Every value has type `bool`.

## Deprecated names

A deprecated name is still accepted in legacy files and behaves exactly as if its replacement had been
written at the same position (`legacy-format.md`, section 6). Deprecated names must not appear in the
migrated YAML.

| Deprecated | Replacement | Value rule |
|---|---|---|
| section `[db]`, also `[db@env]` | section `[database]`, `[database@env]` | keys keep their names (then the key rules below apply) |
| `[http] timeout` | `[http] request_timeout` | the value is an integer number of seconds `N`; the replacement value is `Ns` (`timeout = 30` is `request_timeout = 30s`) |
| `[http] keepalive` | `[http] keep_alive` | same value |
| `[database] pool` | `[database] pool_size` | same value |
| `[cache] size_mb` | `[cache] max_size` | the value is an integer number of mebibytes `N`; the replacement value is `NMiB` |
| `[logging] verbose` | `[logging] level` | a bool; true becomes `debug`, false becomes `info` |
| `[logging] debug` | `[logging] verbose` | same value |
| `[service] team` | `[service] owner` | same value |

A replacement can itself be deprecated. The rules are then applied again until the name is current:
`[logging] debug = on` is `verbose = on`, which is `level = debug`. Wherever a deprecated name appears
(an assignment, a `%unset` directive or a `${...}` reference), it stands for its final replacement.

The values of `timeout`, `size_mb`, `verbose` and `debug` are always literal (they never contain `${...}`
references). The deprecated key rules also apply inside `[db]` sections, so `[db] pool = 10` sets
`[database] pool_size`.
