"""test_format.py — 进度事件展示层（rt/format.py）。"""
from rt.format import brief_line, elapsed_since, format_progress


def test_brief_line_takes_first_nonempty_line_and_truncates():
    """展示摘要属展示层：取首个非空行、去空白、按上限截断。"""
    assert brief_line("\n\n  首选： A  \n第二行") == "首选： A"
    assert brief_line("") == ""
    assert brief_line("甲" * 100, limit=8) == "甲" * 8


def test_elapsed_since_rounds_to_one_decimal(monkeypatch):
    import rt.format as F
    monkeypatch.setattr(F.time, "monotonic", lambda: 10.0)
    assert F.elapsed_since(8.46) == 1.5


def test_format_retrieving_kinds():
    """检索类事件四种 kind 各自可读；未知 kind 回退「检索」。"""
    assert format_progress({"stage": "brainstorm", "status": "retrieving",
                            "kind": "search", "items": ["a"]}) == \
        "【方案风暴】联网检索：a"
    assert format_progress({"stage": "converge", "status": "retrieving",
                            "kind": "fetch", "items": ["https://e.com/1"]}) == \
        "【收敛风暴】抓取网页：https://e.com/1"
    assert format_progress({"stage": "rank", "status": "retrieving",
                            "kind": "readfile", "items": ["a.py"]}) == \
        "【推荐排序】读取文件：a.py"
    assert format_progress({"stage": "rank", "status": "retrieving",
                            "kind": "unknown", "items": []}) == "【推荐排序】检索："


def test_format_retrieving_truncates_items_to_three():
    out = format_progress({"stage": "brainstorm", "status": "retrieving",
                           "kind": "search", "items": ["a", "b", "c", "d"]})
    assert out == "【方案风暴】联网检索：a、b、c"  # 只展示前三项，不刷屏


def test_format_done_speaker_without_brief_and_unknown_stage():
    assert format_progress({"stage": "converge", "speaker": "成员1",
                            "status": "done"}) == "【收敛风暴】成员1："
    # 未知环节名保持原样，未知事件回退 JSON
    assert format_progress({"stage": "custom", "status": "start"}) == "【custom】开始"
    assert '"progress": 1' in format_progress({"progress": 1})
