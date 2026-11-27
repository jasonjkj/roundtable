"""rt.format.format_progress_compact：MCP 宿主可读里程碑（JSON 流仍是机器契约）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rt.format import format_progress_compact as _humanize_progress  # noqa: E402


def test_humanize_llm_event():
    """生成中事件：带发言者与模型，消灭调用期静默空档。"""
    assert _humanize_progress(
        {"stage": "clarify", "status": "llm", "model": "qiyuan-auto"}) == \
        "[clarify] 生成中（qiyuan-auto）"
    assert _humanize_progress(
        {"stage": "brainstorm", "speaker": "成员1（类比迁移）", "status": "llm",
         "model": "mem-1"}) == "[brainstorm] 成员1（类比迁移） 生成中（mem-1）"


def test_humanize_retrieving_with_count():
    """检索中事件带类型+条数。"""
    assert _humanize_progress(
        {"stage": "brainstorm", "status": "retrieving",
         "kind": "fetch", "count": 2}) == "[brainstorm] 检索中（fetch 2 条）"
    assert _humanize_progress(
        {"stage": "converge", "status": "retrieving", "kind": "search"}) == \
        "[converge] 检索中（search）"


def test_humanize_done_with_elapsed():
    """完成事件带耗时：区分「慢」和「卡死」。"""
    assert _humanize_progress(
        {"stage": "merge", "status": "done", "brief": "名称： A", "elapsed": 12.5}) == \
        "[merge] 名称： A（12.5 s）"


def test_humanize_member_done_position():
    """风暴成员完成带 序号/总数。"""
    assert _humanize_progress(
        {"stage": "brainstorm", "speaker": "成员1（类比迁移）",
         "status": "member_done", "brief": "方案名： A",
         "index": 1, "total": 3, "elapsed": 3.0}) == \
        "[brainstorm] 1/3 成员1（类比迁移） 完成（3 s）"


def test_humanize_converge_round():
    """收敛发言完成带 轮次/发言者（优先于通用 done，因也带 brief）。"""
    assert _humanize_progress(
        {"stage": "converge", "speaker": "成员2", "status": "done",
         "brief": "观点： 附和", "round": 1, "elapsed": 2.5}) == \
        "[converge] 第1轮 成员2：观点： 附和（2.5 s）"


def test_humanize_unknown_empty():
    """未知事件返回空串（不产生噪音里程碑）。"""
    assert _humanize_progress({"stage": "brainstorm", "status": "start"}) == ""
