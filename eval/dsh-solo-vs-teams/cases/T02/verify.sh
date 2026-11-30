#!/usr/bin/env bash
set -euo pipefail
WS="${1:-}"
[[ -n "$WS" && -d "$WS" ]] || { echo "usage: verify.sh <workspace_dir>" >&2; exit 2; }
python3 - <<'PY' "$WS/config.yaml"
import sys, yaml
p = sys.argv[1]
with open(p, encoding="utf-8") as f:
    data = yaml.safe_load(f)
assert data["features"]["dark_mode"] is True, data
assert data["limits"]["max_items"] == 42, data
print("OK")
PY