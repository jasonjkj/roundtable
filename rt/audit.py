"""rt/audit.py — 判定点审计日志（一行四字段，不记对话正文）。

判定点 = 中断、降级、重试这类「做了取舍」的位置。每次只写一行：

    闸门名 | 输入快照 | 结论 | 原因

输入快照只允许写计数/标识（轮次、成员数、引擎名、关键词长度），
禁止写议题、成员发言或检索正文。审计写失败不得影响主流程。
"""
from __future__ import annotations

import os

FILE_NAME = "00-audit.log"
_FIELD_MAX = 120


def _clean(value) -> str:
    """压成单行并截断：审计只留判定依据的概要。"""
    text = " ".join(str(value).split())
    return text[:_FIELD_MAX]


def write(session_dir: str | None, gate: str, snapshot, conclusion: str, reason) -> None:
    """追加一行审计；session_dir 为空时静默跳过（如未挂资料池的裸调用）。"""
    if not session_dir:
        return
    fields = (gate, snapshot, conclusion, reason)
    line = " | ".join(_clean(f) for f in fields)
    try:
        with open(os.path.join(session_dir, FILE_NAME), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass  # 观测面失败不阻断主流程
