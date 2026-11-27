"""rt/format.py — 进度事件的展示层。

JSON 进度流（NDJSON）是机器契约；本模块只负责把同一条事件翻译成
人类可读的一行，供 CLI 宿主展示，不参与任何业务判定。
"""
from __future__ import annotations

import json
import time

_STAGE_NAMES = {
    "context": "上下文", "clarify": "澄清", "brainstorm": "方案风暴",
    "merge": "评审归并", "converge": "收敛风暴", "rank": "推荐排序",
    "summary": "纪要",
}


def brief_line(text: str, limit: int = 80) -> str:
    """进度事件用的短摘要：取首个非空行、去空白、截断（用户实时可见成员结论）。"""
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line[:limit]
    return text[:limit]


def elapsed_since(t0: float) -> float:
    """从 t0（time.monotonic）到现在的秒数，保留 1 位小数。"""
    return round(time.monotonic() - t0, 1)


def format_progress(ev: dict) -> str:
    """进度事件 → 一行人类可读文字（展示层用；JSON 流本身保持机器契约）。"""
    stage = _STAGE_NAMES.get(ev.get("stage", ""), ev.get("stage", ""))
    status = ev.get("status")
    brief = ev.get("brief", "")
    if status == "start":
        return f"【{stage}】开始"
    if status == "llm":
        # 调用前事件：消灭调用期间的长静默空档
        who = ev.get("speaker", "")
        model = ev.get("model", "")
        tag = f"{who} " if who else ""
        return f"【{stage}】{tag}生成中" + (f"（{model}）" if model else "")
    if status == "retrieving":
        kind = {"search": "联网检索", "fetch": "抓取网页",
                "readfile": "读取文件"}.get(ev.get("kind", ""), "检索")
        items = "、".join(str(i) for i in (ev.get("items") or [])[:3])
        return f"【{stage}】{kind}：{items}"
    if status == "member_done":
        text = f"【{stage}】{ev.get('speaker', '')} 完成：{brief}"
        idx, total = ev.get("index"), ev.get("total")
        if idx and total:
            text = f"【{stage}】{idx}/{total} {ev.get('speaker', '')} 完成：{brief}"
        return text + (f"（{ev['elapsed']:g} s）" if ev.get("elapsed") is not None else "")
    if status == "done":
        speaker = ev.get("speaker", "")
        prefix = f"第{ev.get('round')}轮 " if ev.get("round") else ""
        text = f"【{stage}】{prefix}{speaker}：{brief}" if speaker \
            else f"【{stage}】完成" + (f"：{brief}" if brief else "")
        return text + (f"（{ev['elapsed']:g} s）" if ev.get("elapsed") is not None else "")
    return json.dumps(ev, ensure_ascii=False)


def format_progress_compact(ev: dict) -> str:
    """MCP 宿主用的紧凑里程碑：保留原始环节名、只报关键节点（空串 = 不报）。

    bff 的 NDJSON 是机器契约；MCP 把进度折成少量里程碑回传宿主 agent，
    因此与 CLI 的 `format_progress` 口径不同（不译环节名、start 不报）。
    """
    stage = ev.get("stage", "")
    status = ev.get("status", "")
    brief = ev.get("brief", "")
    if status == "llm":
        # 调用前事件：消灭调用期间的长静默空档
        who = ev.get("speaker") or ""
        model = ev.get("model") or ""
        tag = f"{who} " if who else ""
        return f"[{stage}] {tag}生成中" + (f"（{model}）" if model else "")
    if status == "retrieving":
        # 检索中带条数/类型：比只报「检索中」信息更多
        kind = ev.get("kind", "search")
        count = ev.get("count")
        suffix = f"（{kind} {count} 条）" if count else f"（{kind}）"
        return f"[{stage}] 检索中{suffix}"
    if status == "member_done" and ev.get("speaker"):
        idx, total = ev.get("index"), ev.get("total")
        text = f"[{stage}] {ev['speaker']} 完成"
        if idx and total:
            text = f"[{stage}] {idx}/{total} {ev['speaker']} 完成"
    elif status == "done" and ev.get("speaker") and brief:
        # 收敛风暴发言：带轮次与发言者（优先于通用 done，因也带 brief）
        prefix = f"第{ev['round']}轮 " if ev.get("round") else ""
        text = f"[{stage}] {prefix}{ev['speaker']}：{brief}"
    elif status == "done" and brief:
        text = f"[{stage}] {brief}"
    else:
        return ""
    # done 类事件统一附带耗时：区分「慢」和「卡死」
    elapsed = ev.get("elapsed")
    if elapsed is not None:
        text = f"{text}（{elapsed:g} s）"
    return text
