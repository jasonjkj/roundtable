"""test_audit.py — 判定点审计日志：一行四字段、不记正文。"""
import os

from rt import audit


def _lines(tmp_path):
    with open(os.path.join(str(tmp_path), audit.FILE_NAME), encoding="utf-8") as f:
        return f.read().splitlines()


def test_write_one_fixed_field_line(tmp_path):
    audit.write(str(tmp_path), "converge.interrupt", "members=4,spoken=3",
                "interrupted", "宿主插话旗标")
    lines = _lines(tmp_path)
    assert len(lines) == 1
    assert lines[0].count("|") == 3                 # 闸门 | 快照 | 结论 | 原因（四字段）
    assert "converge.interrupt" in lines[0]
    assert "members=4,spoken=3" in lines[0]


def test_write_appends_without_multiline(tmp_path):
    audit.write(str(tmp_path), "llm.retry", "attempt=1/3", "retry", "HTTP 500\nbody")
    audit.write(str(tmp_path), "retrieval.fallback", "engine=bing,kw_len=6",
                "skip", "RetrievalError: boom")
    lines = _lines(tmp_path)
    assert len(lines) == 2                          # 一条判定一行，不串行
    assert "body" in lines[0] and "|" in lines[0]


def test_write_silently_skips_without_session_dir(tmp_path):
    audit.write(None, "gate", "s", "c", "r")
    audit.write("", "gate", "s", "c", "r")
    assert not os.path.exists(os.path.join(str(tmp_path), audit.FILE_NAME))


def test_write_swallows_oserror_when_dir_missing(tmp_path):
    """观测面失败不阻断主流程：目录不存在时不抛异常。"""
    audit.write(os.path.join(str(tmp_path), "missing"), "gate", "s", "c", "r")


def test_write_truncates_each_field_to_120(tmp_path):
    audit.write(str(tmp_path), "g", "甲" * 200, "c", "乙" * 200)
    fields = _lines(tmp_path)[0].split(" | ")
    assert len(fields) == 4
    assert len(fields[1]) == 120 and len(fields[3]) == 120


def test_write_concurrent_lines_stay_intact(tmp_path):
    """并发写同一会话：每条判定独占一行，不串行/不截断。"""
    import threading

    def worker(n):
        for i in range(20):
            audit.write(str(tmp_path), f"g{n}", f"i={i}", "ok", "concurrent")

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    lines = _lines(tmp_path)
    assert len(lines) == 80
    assert all(line.count("|") == 3 for line in lines)
