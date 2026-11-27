#!/usr/bin/env python3
"""shadow_eval_tavily.py — Tavily 影子评测工具（升级项 3，独立手动脚本，不进引擎主链路）。

对冻结样本逐条对比 bing vs tavily（web_search 显式指定引擎），输出对比行 +
汇总（成功率 / 总结果数）；「英文技术类」是否净胜由人工看输出判断，不自动打分。
配置门控：env 无 TAVILY_API_KEY → 提示并以退出码 2 退出（无 key 不启用）。
独立运行：python3 roundtable/scripts/shadow_eval_tavily.py
跨目录加载：sys.path 注入 roundtable/ 后 from rt import（AGENTS.md 既有范式，无顶层跨模块 import）。
"""
import asyncio
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_RT_DIR = os.path.dirname(_HERE)  # roundtable/
if _RT_DIR not in sys.path:
    sys.path.insert(0, _RT_DIR)

from rt import config as C            # noqa: E402
from rt import retrieval as R         # noqa: E402

# 冻结样本：覆盖中文技术 / 英文技术 / 报错排查 / 官方文档 / 坏样本 5 类，各 ≥1 条
SAMPLES = [
    ("中文技术", "Python asyncio 线程安全 并发编程 最佳实践"),
    ("英文技术", "PEP 703 free-threaded CPython status update"),
    ("报错排查", "pydantic v2 model_config populate_by_name validation error"),
    ("官方文档", "Tavily API search documentation endpoint"),
    ("坏样本", "qzx!!!@@@### 完全不存在乱码关键词"),
]

CFG = {"search_engine": "bing", "search_engine_fallback": "baidu",
       "fetch_timeout_seconds": 15, "domain_whitelist": []}

_TITLE_MAX = 30


def _clip(s, n=_TITLE_MAX):
    s = (s or "").replace("\n", " ")
    return s if len(s) <= n else s[: n - 1] + "…"


def _cell(rs, err):
    """对比格：失败标记 / （无结果） / 首条标题（条数）。"""
    if err:
        return f"ERR:{_clip(err, 40)}"
    if not rs:
        return "（无结果）"
    return f"{_clip(rs[0].get('title'))}（{len(rs)}）"


async def run_one(query):
    out = {}
    for eng in ("bing", "tavily"):
        try:
            rs = await R.web_search(query, eng, CFG)
            out[eng] = (rs, None)
        except Exception as e:  # noqa: BLE001 —— 影子评测需分别暴露各引擎失败
            out[eng] = ([], str(e))
    return out


async def main() -> None:
    C.load_env_file(os.path.join(_RT_DIR, ".env"))
    if not os.environ.get("TAVILY_API_KEY"):
        print("未配置 TAVILY_API_KEY，跳过 tavily（配置门控：无 key 不启用）")
        sys.exit(2)
    print(f"{'类别':<4} {'查询':<28} {'bing 首条':<36} {'tavily 首条':<36}")
    stats = {"bing": {"ok": 0, "n": 0}, "tavily": {"ok": 0, "n": 0}}
    for cat, q in SAMPLES:
        res = await run_one(q)
        for eng in ("bing", "tavily"):
            rs, err = res[eng]
            stats[eng]["n"] += len(rs)
            if err is None:
                stats[eng]["ok"] += 1
        row = f"{cat:<4} {_clip(q, 26):<28} " \
              f"{_cell(res['bing'][0], res['bing'][1]):<36} " \
              f"{_cell(res['tavily'][0], res['tavily'][1]):<36}"
        print(row.rstrip())
    print("\n汇总：")
    for eng in ("bing", "tavily"):
        print(f"  {eng:<6} 成功率 {stats[eng]['ok']}/{len(SAMPLES)}，总结果 {stats[eng]['n']} 条")
    print("\n英文技术类净胜判断：看上表『英文技术』行 —— tavily 首条标题/条数明显优于 bing 即净胜"
          "（人工看输出判断，不自动打分）")


if __name__ == "__main__":
    asyncio.run(main())
