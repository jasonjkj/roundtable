#!/usr/bin/env bash
set -euo pipefail
WS="${1:-}"
if [[ -z "$WS" || ! -d "$WS" ]]; then
  echo "usage: verify.sh <workspace_dir>" >&2
  exit 2
fi
cd "$WS"
python3 -m pytest -q tests/test_all.py