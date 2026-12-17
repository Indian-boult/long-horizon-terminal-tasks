# Service configuration, YAML format (schema version 2)

One YAML file per service replaces the legacy INI file and all of its includes. The file is
self-contained: there are no includes, no interpolation and no deprecated names. It is validated by
`/app/schema/service-config.schema.json`.

## Layout

```yaml
schema_version: 2
service: thumbnailer            # the service name, equal to the file name without .yaml
defaults:                       # the configuration of the base context
  service:
    name: thumbnailer
    tier: standard
  http:
    port: 8080
    request_timeout_ms: 30000
  upstreams:
    auth:
      url: http://auth.internal:8080/check
      timeout_ms: 2000
  features:
    new_ui: false
environments:                   # all three keys must be present; an empty mapping is allowed
  development: {}
  staging:
    http:
      tls: true
  production:
    http:
      port: 443
      tls: true
```

- `defaults` and each environment hold the same structure: one mapping per section (`service`, `http`,
  `database`, `cache`, `logging`, `limits`, `features`), plus `upstreams`, a mapping from upstream name to
  that upstream's keys.
- Key names come from `key-catalog.md`: durations get the suffix `_ms`, sizes the suffix `_bytes`.
- Values are typed: integers for `int`, durations (milliseconds) and sizes (bytes); booleans for `bool`;
  strings for `string` and `enum` (enum values in lower case); sequences of strings for `list`.
- Only keys that have a value are written. There are no defaults.
- `null` is allowed only inside `environments`, where it removes a key (see below). `defaults` never
  contains `null`.

## Resolving a context

- The base context is `defaults`.
- An environment `E` is `deep_merge(defaults, environments[E])`:
  - if the value in `environments[E]` is `null`, the key is removed from the result, together with
    everything below it; removing a key that is not there has no effect;
  - otherwise, if both sides have a mapping under the same key, the mappings are merged recursively;
  - otherwise the value from `environments[E]` replaces the value from `defaults` (this includes lists: a
    list in an environment replaces the whole list, it is not appended);
  - keys present only in `defaults` keep their value.
- An empty mapping is the same as an absent key. A section mapping with no keys may be written or
  omitted.

A legacy environment can lose a key that the base context has (with `%unset`, see `legacy-format.md`).
The migrated environment then sets that key to `null`:

```yaml
defaults:
  http:
    port: 8080
    keep_alive: true
environments:
  development: {}
  staging: {}
  production:
    http:
      keep_alive: null          # production has no keep_alive value
```

There is no inheritance between YAML environments: each environment is merged with `defaults` only, so
every environment block must describe its own differences from `defaults`.

## Reading the file

Files are read with PyYAML (`yaml.safe_load`), which follows YAML 1.1. Under YAML 1.1 a plain (unquoted)
scalar such as `no`, `on`, `off`, `yes`, `1.10`, `22:30`, `2026-01-05`, `null` or `~` is not a string.
String values must be written so that they load as strings. A plain `null`, `~` or empty value loads as
`null`, which removes a key in an environment.
