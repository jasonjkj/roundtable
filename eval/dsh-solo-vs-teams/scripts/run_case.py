#!/usr/bin/env python3
"""跑一道冻结题：solo 或 teams。

用法（在仓库根或本目录均可）:

  python3 eval/dsh-solo-vs-teams/scripts/run_case.py T01 solo
  python3 eval/dsh-solo-vs-teams/scripts/run_case.py T02 teams

工作区落在 eval/dsh-solo-vs-teams/runs/<CASE>/<mode>/（gitignore）。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from adapter import prepare_case_workspace, run_prompt, verify_case  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[2] not in ("solo", "teams"):
        print("usage: run_case.py T0N solo|teams", file=sys.stderr)
        return 2
    case_id, mode = argv[1], argv[2]
    dest = ROOT / "runs" / case_id / mode
    prepare_case_workspace(case_id, dest)
    prompt = (dest / "PROMPT.md").read_text(encoding="utf-8")
    prompt += (
        "\n\n工作目录已是当前项目。直接改文件直到可验收。"
        "不要只给建议。\n"
    )
    if mode == "teams":
        prompt += "若支持 Teams：开 2～3 名成员分工；共享文件勿互相覆盖。\n"

    res = run_prompt(prompt=prompt, cwd=dest, mode=mode)
    print("RUN:", {k: res.get(k) for k in ("ok", "next")} | {"meta": res.get("meta")})
    if res.get("ok"):
        print("SEND_HEAD:", (res.get("send") or "")[:300])
    else:
        print("SEND:", res.get("send"))

    v = verify_case(case_id, dest)
    print("VERIFY:", {"ok": v["ok"], "exit": v["exit"]})
    if not v["ok"]:
        print(v.get("stdout") or v.get("stderr"))
    return 0 if res.get("ok") and v["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
