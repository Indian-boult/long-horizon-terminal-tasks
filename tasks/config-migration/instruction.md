# Migrate the legacy service configs to YAML

The services of this platform are configured with a legacy INI dialect. Each service has one file in
`/app/legacy/services/` (the file name without `.ini` is the service name), and those files pull in shared
fragments from `/app/legacy/shared/` with `%include` and `%include?`. The files use per-environment
override sections (an environment can inherit another environment's overrides, and `%unset` can take a
value away), `${...}` interpolation with optional defaults, and deprecated key names.

Migrate every service to the new YAML format.

## Inputs

- `/app/legacy/services/*.ini` and `/app/legacy/shared/**.ini`: the legacy configuration.
- `/app/docs/legacy-format.md`: how a legacy file is read and how it resolves for a deployment context.
- `/app/docs/key-catalog.md`: every key, its type, its YAML name, and the deprecated names with their
  replacement rules.
- `/app/docs/yaml-format.md`: the YAML layout and how a YAML file resolves for a deployment context.
- `/app/schema/service-config.schema.json`: the JSON Schema (draft 2020-12) for the YAML files.

The documents in `/app/docs` are authoritative. The container has no network access, so nothing can be
installed; it provides Python 3.12 with `pyyaml` 6.0.2, `jsonschema` 4.23.0 and `pytest` 8.4.1, plus
`tmux`.

## Output

For every `/app/legacy/services/<name>.ini`, write `/app/migrated/<name>.yaml`.

## Requirements (all are checked)

1. `/app/migrated` contains exactly one regular file `<name>.yaml` per legacy service and nothing else.
2. Every file is at most 1 MB, loads with PyYAML 6.0.2 `yaml.safe_load` to a mapping whose keys are all
   strings (at most 200,000 nodes when aliases are followed), and is valid against
   `/app/schema/service-config.schema.json`. Its `service` value equals `<name>`.
3. No deprecated section or key name (see `key-catalog.md`) appears in `defaults` or in any environment.
4. For each of the four deployment contexts (the base context, `development`, `staging`, `production`),
   resolving the YAML file as described in `yaml-format.md` gives exactly the values that the legacy file
   resolves to in that context under `legacy-format.md` and `key-catalog.md`: the same keys, and the same
   values with the same types (booleans, integers and strings are not interchangeable; lists compare in
   order). Empty mappings count as absent.
5. `/app/legacy` is unchanged: no file added, removed or modified.

Verification runs in a fresh container that receives only `/app/migrated` and `/app/legacy` from your
environment. Expected values are computed from a pristine copy of the legacy files.
