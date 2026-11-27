"""rt/minutes.py — 会议纪要（五段式）+ 交接卡（五要素），确定性装配。

不调 LLM：从环节文件与 state 拼装（环节缺失填「（未产出）」，
invalidated 环节显著提示）——重跑粒度 = 环节，纪要永远反映当前盘面。
"""
from __future__ import annotations

from .session import STAGE_ORDER, Session

_STAGE_TITLES = {"context": "探索上下文", "clarify": "澄清", "brainstorm": "方案风暴",
                 "merge": "评审归并", "converge": "收敛风暴", "rank": "推荐排序"}


def _first_line(text: str, limit: int = 200) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line[:limit]
    return "（未产出）"


def _clarify_summary(sess: Session) -> str:
    """澄清节摘要：首行问题 + 主人答复段（如有），Q&A 完整性。"""
    text = sess.read_stage("clarify")
    if not text:
        return "（未产出）"
    head = _first_line(text)
    tail = text.partition("主人答复：")[2].strip().replace("\n", " ")
    if tail:
        head += f"｜答复：{tail[:200]}"
    return head


def _converged_opinion(sess: Session) -> str:
    """交接卡理由：取收敛风暴首条「收敛意见：」的实质内容，而非成员标题行。"""
    text = sess.read_stage("converge")
    for line in text.splitlines():
        line = line.strip()
        if "收敛意见：" in line:
            return line.partition("收敛意见：")[2].strip()[:200]
    return _first_line(text)


def _ranked(sess: Session) -> str:
    return sess.read_stage("rank") or "（未产出）"


def render_minutes(sess: Session) -> str:
    inp = sess.read_input()
    invalid = [st for st in STAGE_ORDER
               if sess.state.get("stages", {}).get(st, {}).get("status") == "invalidated"]
    warn = (f"\n> ⚠️ 以下环节产物已失效（上游重跑，需重跑下游刷新）："
            f"{'、'.join(invalid)}\n" if invalid else "")
    info = (f"话题：{inp['topic']}｜目标：{inp['goal']}\n"
            f"约束：{'；'.join(inp.get('constraints') or []) or '（无）'}｜"
            f"判断标准：{inp.get('criteria') or '（未提供）'}")
    stages_md = "\n".join(
        f"- **{_STAGE_TITLES[st]}**：{_first_line(sess.read_stage(st))}"
        for st in ["brainstorm", "merge", "converge"] if _STAGE_TITLES.get(st))
    clarify_line = f"- **{_STAGE_TITLES['clarify']}**：{_clarify_summary(sess)}"
    stages_md = f"{clarify_line}\n{stages_md}"
    return f"""# 会议纪要

{warn}## 一、会议信息

{info}

## 二、各环节纪要

{stages_md}

## 三、会议结论·最终方案

{_ranked(sess)}

## 四、风险与待确认点

（由推荐排序环节的适用条件与评分表承载，见上节；判断标准缺权重的按等权处理并已明示。）

## 五、下一步

主人拍板首选/二选/三选；如需深挖可点名环节重跑（下游自动标记失效）。
"""


def render_handoff_card(sess: Session) -> str:
    inp = sess.read_input()
    rank = _ranked(sess)
    return f"""### 交接卡

- **话题**：{inp['topic']}
- **结论**：{_first_line(rank)}
- **理由**：{_converged_opinion(sess)}
- **关键背景**：目标 {inp['goal']}；判断标准 {inp.get('criteria') or '（未提供）'}
- **下一步**：拍板方案 / 补约束再触发 / 点名环节重跑
"""
