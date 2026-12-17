#!/bin/bash
# Environment blocks list only keys assigned in that environment's override sections, so values that change through interpolation (public_url, database url) are missed.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """    for env in ENVS:
        doc["environments"][env] = ordered(difference(base, Context(statements, env).tree()))"""
new = """    for env in ENVS:
        full = difference(base, Context(statements, env).tree())
        direct = {(s["section"], s["upstream"], s["key"]) for s in statements if s["env"] == env}
        kept = {}
        for section, body in full.items():
            if section == "upstreams":
                for up, keys in body.items():
                    for name, value in keys.items():
                        base_key = name[:-3] if name.endswith("_ms") else name
                        if ("upstream", up, base_key) in direct:
                            kept.setdefault("upstreams", {}).setdefault(up, {})[name] = value
                continue
            for name, value in body.items():
                base_key = name
                for suffix in ("_ms", "_bytes"):
                    if name.endswith(suffix) and (section, None, name[:-len(suffix)]) in direct:
                        base_key = name[:-len(suffix)]
                if (section, None, base_key) in direct:
                    kept.setdefault(section, {})[name] = value
        doc["environments"][env] = ordered(kept)"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
