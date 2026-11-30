#!/usr/bin/env bash
set -euo pipefail
WS="${1:-}"
[[ -n "$WS" && -d "$WS" ]] || { echo "usage: verify.sh <workspace_dir>" >&2; exit 2; }
cd "$WS"
python3 -m pytest -q tests/test_slug.py