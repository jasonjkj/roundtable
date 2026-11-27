#!/usr/bin/env bash
# scripts/ops/check-doc-paths.sh — 文档路径纪律自检。
#
# 仓库内 Markdown 一律不得出现开发机绝对路径：换台机器就不成立，
# 复制进交付物会泄漏本机目录结构。只允许仓库内相对路径或占位符。
# 命中即非零退出，由 smoke.sh / pre-commit 拦截提交。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

# /Users/<name>/、/home/<name>/、/mnt/c/、Windows 盘符绝对路径
PATTERN='(/Users/[^/[:space:]]+/|/home/[^/[:space:]]+/|/mnt/[a-z]/|[A-Za-z]:\\Users\\)'

HITS="$(git ls-files '*.md' | xargs grep -nE "$PATTERN" 2>/dev/null || true)"
if [ -n "$HITS" ]; then
  echo "文档出现开发机绝对路径（文档路径纪律）：" >&2
  echo "$HITS" >&2
  echo "请改为仓库内相对路径或 <占位符>。" >&2
  exit 1
fi

echo "doc paths OK"
