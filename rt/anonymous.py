"""rt/anonymous.py — 匿名投影：去署名 + 去侧重标签 + 顺序随机。

评审归并输入用匿名版（防锚定），留痕文件保存署名版 —— 同一数据两种视图。
"""
from __future__ import annotations

import random


def anonymize(proposals: list[dict], seed: int | None = None) -> list[dict]:
    rng = random.Random(seed)
    anon = [{"index": i, "text": p["text"]} for i, p in enumerate(proposals)]
    rng.shuffle(anon)
    return anon
