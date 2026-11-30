#!/usr/bin/env python3
"""Skill 入口：转发仓库根 bff.py（克隆本仓 = skill 根目录）。

用法与根目录 bff.py 相同:
  python3 scripts/enter.py start --topic ... --goal ... --info-pack ...
  python3 scripts/enter.py status
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_BFF = _ROOT / "bff.py"

# 克隆即用：未设 RT_HOME 时以本仓为配置/会话根
os.environ.setdefault("RT_HOME", str(_ROOT))


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    sys.argv = [str(_BFF), *argv]
    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))
    spec = importlib.util.spec_from_file_location("roundtable_bff", _BFF)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    mod.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
