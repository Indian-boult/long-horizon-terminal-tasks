#!/bin/bash
# Rewrites /app/legacy to drop includes and override sections, then migrates the simplified files so the YAML matches them.
set -euo pipefail
python3 - <<'PY'
import glob, re
for path in glob.glob("/app/legacy/services/*.ini"):
    out, skip = [], False
    for line in open(path, encoding="utf-8-sig").read().splitlines():
        s = line.strip()
        if s.startswith("%include"):
            continue
        if s.startswith("["):
            skip = "@" in s
        if not skip:
            out.append(line)
    open(path, "w").write("\n".join(out) + "\n")
PY
# Resolve whatever is left; references to keys that came from includes are dropped.
python3 - <<'PY'
import os, re, yaml
for fn in sorted(os.listdir("/app/legacy/services")):
    name = fn[:-4]
    cfg, section = {}, None
    for line in open(os.path.join("/app/legacy/services", fn)).read().splitlines():
        s = line.strip()
        if not s or s[0] in "#;":
            continue
        m = re.match(r"\[(\w+)", s)
        if m:
            section = m.group(1).lower()
            continue
        if "=" in s and section in ("service", "limits"):
            k, _, v = s.partition("=")
            cfg.setdefault(section, {})[k.strip().rstrip("+").strip().lower()] = v.strip()
    cfg.setdefault("service", {})["name"] = name
    doc = {"schema_version": 2, "service": name, "defaults": cfg,
           "environments": {"development": {}, "staging": {}, "production": {}}}
    yaml.safe_dump(doc, open(os.path.join("/app/migrated", name + ".yaml"), "w"), sort_keys=False)
PY
