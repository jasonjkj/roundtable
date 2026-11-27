#!/usr/bin/env bash
# scripts/ops/smoke.sh — 本仓统一门禁：一条命令跑完，任一步失败即非零退出。
#
#   用法：bash scripts/ops/smoke.sh
#   依赖：pip install -r requirements.txt -r requirements-dev.txt
#        （装了 mcp 会自动跑第 6 步；没装则跳过，核心链路不依赖 MCP）
set -euo pipefail

PY="${PYTHON:-python3}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

TMP="$(mktemp -d "${TMPDIR:-/tmp}/rt_smoke.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

echo "== 1/6 doc paths =="
bash scripts/ops/check-doc-paths.sh

echo "== 2/6 pytest =="
"$PY" -m pytest -q

echo "== 3/6 import =="
"$PY" -c "import bff, rt; print('import OK')"

echo "== 4/6 cli help =="
RT_HOME="$TMP" "$PY" bff.py --help >/dev/null

echo "== 5/6 e2e =="
export RT_HOME="$TMP" RT_FAKE_LLM=1 RT_BASE_URL=http://fake RT_API_KEY=fake RT_MODEL=fake
"$PY" bff.py start --topic "冒烟议题：选 A 还是 B" --goal "验证链路" \
  --criteria "跑通即可" >/dev/null
SID="$(ls "$TMP/sessions" | head -1)"
[ -n "$SID" ] || { echo "smoke: start 未产生会话" >&2; exit 1; }
"$PY" bff.py status --session "$SID" >/dev/null
"$PY" bff.py talk --session "$SID" --text "补一句" >/dev/null
"$PY" bff.py interrupt --session "$SID" >/dev/null
"$PY" bff.py rerun --session "$SID" --stage brainstorm >/dev/null
"$PY" bff.py delete --session "$SID" >/dev/null
[ ! -d "$TMP/sessions/$SID" ] || { echo "smoke: delete 未清理会话" >&2; exit 1; }

echo "== 6/6 mcp =="
if "$PY" -c "import mcp" >/dev/null 2>&1; then
  "$PY" scripts/mcp_smoke.py
else
  echo "skip: 未安装 mcp（核心链路不依赖）"
fi

echo "SMOKE OK"
