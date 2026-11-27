"""证据门禁：非池内 URL 不得冒充「已核验」（2026-11-10 真实 404 事故回归）。"""
import os

import pytest

from rt import stages as S
from rt.session import Session


def _sess(tmp_path):
    sess = Session.open_session(str(tmp_path))
    sess.save_input("t", "g", [], None)
    return sess


def test_non_pool_url_downgraded(tmp_path):
    sess = _sess(tmp_path)
    sess.save_stage("context", "信息包：https://pool.example/doc")
    pool = sess.materials_pool()
    pool.add("fetch:https://pool.example/doc", "fetch",
             "https://pool.example/doc", "正文")
    out = (
        "| 证据 | 状态 | 来源 |\n"
        "| E1 | 已核验 | https://pool.example/doc |\n"
        "| E2 | 已核验 | https://www.structlog.org/en/stable/stdlib.html |\n"
    )
    text, bad = S.enforce_evidence(sess, out)
    assert bad == ["https://www.structlog.org/en/stable/stdlib.html"]
    assert "| E2 | 未核验·非池内 |" in text
    assert "| E1 | 已核验 |" in text          # 池内引用不受影响
    assert "## 引擎证据复核（确定性）" in text
    assert "https://www.structlog.org/en/stable/stdlib.html" in text.split(
        "## 引擎证据复核")[1]
    with open(os.path.join(sess.dir, "00-audit.log"), encoding="utf-8") as f:
        assert "evidence_gate" in f.read()


def test_url_match_ignores_anchor_slash_and_case(tmp_path):
    sess = _sess(tmp_path)
    sess.materials_pool().add("fetch:https://pool.example/doc", "fetch",
                              "https://pool.example/doc", "正文")
    out = "| E1 | 已核验 | https://POOL.example/doc/#sec |\n"
    text, bad = S.enforce_evidence(sess, out)
    assert bad == []
    assert text == out


def test_no_url_untouched(tmp_path):
    sess = _sess(tmp_path)
    out = "结论：选 A。\n\n| 证据 | 状态 |\n| E1 | 已核验 |\n"
    text, bad = S.enforce_evidence(sess, out)
    assert bad == []
    assert text == out


@pytest.mark.asyncio
async def test_run_rank_applies_gate(cfg, tmp_path):
    """run_rank 落盘前过门禁：假 URL 的「已核验」被降级。"""
    sess = _sess(tmp_path)
    sess.save_stage("merge", "## 候选\nA 方案")
    sess.save_stage("converge", "[成员1] 收敛要点")

    async def llm(ref, messages, temperature=0.7, seed=None):
        return "| E1 | 已核验 | https://fake.example/404.html |\n结论：A"

    out = await S.run_rank(sess, cfg, llm)
    assert "未核验·非池内" in out
    assert "未核验·非池内" in sess.read_stage("rank")
