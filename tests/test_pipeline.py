"""test_pipeline.py — 编排层单元测试（从 BFF 搬出的核心逻辑）。

覆盖：start 三分支（有疑义停下 / 无疑义直通 / 中断留痕）、answer、
会话 id 校验（防路径穿越）、LLM 重试审计接线。
"""
import os

import httpx
import pytest
import yaml

from rt import audit, llm
from rt import pipeline as P
from rt.session import STAGE_ORDER, Session

SID = "20260101-000000-abcd"
PROPOSAL = "方案名： A\n一句话： a\n关键取舍： t\n切入侧重： x"
MERGE = "名称： C\n定义： d\n为何入选： e\n\n被归并方案一览：\nA —— a"


def _write_cfg(tmp_path, cfg):
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    return str(p)


def scripted(*replies):
    """按顺序回话的假 LLM（最后一条兜底重复）。"""
    state = {"i": 0}

    async def call(ref, messages, temperature=0.7, seed=None):
        i = state["i"]
        state["i"] += 1
        return replies[min(i, len(replies) - 1)]

    return call


def _audit_gates(sess):
    path = os.path.join(sess.dir, audit.FILE_NAME)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [ln.split(" | ")[0] for ln in f if ln.strip()]


# ---------- start 三分支 ----------

@pytest.mark.asyncio
async def test_start_direct_through_when_no_ambiguity(cfg, tmp_path, monkeypatch):
    """无疑义 → 直通到底，返回 done + 清理提示，七环节全 done。"""
    monkeypatch.setenv("RT_FAKE_LLM", "1")  # 走 rt/fakes 的真接线，不注入替身
    home = tmp_path / "home"
    home.mkdir()
    events = []
    res = await P.start(_write_cfg(tmp_path, cfg), str(home),
                        topic="话题", goal="目标", constraints="a；b",
                        criteria="跑通", info_pack_path=None,
                        progress=events.append)
    assert res.ok is True and res.next == "done"
    assert "roundtable-bff delete --session" in res.send
    sid = res.meta["session_id"]
    assert os.path.isdir(os.path.join(str(home), "sessions", sid))

    st = await P.status(str(home), sid)
    assert st.ok is True and set(st.send.values()) == {"done"}
    # 七环节都有进度事件，summary 以 done 收尾
    assert {e["stage"] for e in events} == {
        "context", "clarify", "brainstorm", "merge",
        "converge", "rank", "summary"}
    assert [e for e in events if e["stage"] == "summary"][-1]["status"] == "done"


@pytest.mark.asyncio
async def test_start_stops_for_clarification(cfg, tmp_path, monkeypatch):
    """有疑义 → 返回问题清单 await_input，下游不启动。"""
    monkeypatch.setattr(P, "make_llm_call", lambda: scripted(
        "已知： ok / 未知： 无", "问题： 判断标准？\n问题： 时间窗？"))
    home = tmp_path / "home"
    home.mkdir()
    res = await P.start(_write_cfg(tmp_path, cfg), str(home),
                        topic="话题", goal="目标", constraints="",
                        criteria=None, info_pack_path=None)
    assert res.ok is True and res.next == "await_input"
    assert res.send == ["判断标准？", "时间窗？"]
    assert "answer" in res.meta["hint"]

    sid = res.meta["session_id"]
    st = await P.status(str(home), sid)
    assert st.send["context"] == "done" and st.send["clarify"] == "done"
    assert st.send["brainstorm"] == "pending"  # 有疑义必须停，不偷跑


@pytest.mark.asyncio
async def test_start_interrupted_converge_returns_await_input(cfg, tmp_path, monkeypatch):
    """中断留痕：converge 标 interrupted → 不跑 rank/summary，审计留一笔。"""
    home = tmp_path / "home"
    home.mkdir()
    sess = Session.open_session(str(home), session_id=SID)
    sess.request_interrupt()
    monkeypatch.setattr(P, "_open", lambda *a, **k: (cfg, sess))
    monkeypatch.setattr(P, "make_llm_call", lambda: scripted(
        "已知： ok / 未知： 无", "【无疑义】信息齐全",
        PROPOSAL, PROPOSAL, PROPOSAL, MERGE))

    res = await P.start(str(tmp_path / "unused.yaml"), str(home),
                        topic="话题", goal="目标", constraints="",
                        criteria="x", info_pack_path=None)
    assert res.ok is True and res.next == "await_input"
    assert "中断" in res.send
    assert res.meta["session_id"] == SID

    assert sess.state["stages"]["converge"]["status"] == "interrupted"
    assert "rank" not in sess.state["stages"]
    assert "summary" not in sess.state["stages"]
    assert "converge.interrupt" in _audit_gates(sess)


# ---------- answer ----------

@pytest.mark.asyncio
async def test_answer_records_answers_then_runs_rest(cfg, tmp_path, monkeypatch):
    """answer：答案落 input.yaml（首问补 criteria）与澄清留痕，随后跑完。"""
    home = tmp_path / "home"
    home.mkdir()
    sess = Session.open_session(str(home), session_id=SID)
    sess.save_input("话题", "目标", [], None)
    monkeypatch.setattr(P, "make_llm_call", lambda: scripted(
        PROPOSAL, PROPOSAL, PROPOSAL, MERGE, "观点： 收敛【已收敛】",
        "首选： A —— r"))

    res = await P.answer(_write_cfg(tmp_path, cfg), str(home), SID, "答案一；答案二")
    assert res.ok is True and res.next == "done"
    inp = sess.read_input()
    assert inp["answers"] == ["答案一", "答案二"]
    assert inp["criteria"] == "答案一；答案二"
    clarify = sess.read_stage("clarify")
    assert "主人答复" in clarify and "答案一" in clarify


# ---------- 会话 id 校验 ----------

@pytest.mark.asyncio
async def test_session_commands_reject_path_traversal(cfg, tmp_path):
    """`../` 形态的会话 id 一律拒绝，且不得在 sessions 根外建目录。"""
    home = tmp_path / "home"
    home.mkdir()
    cfg_path = _write_cfg(tmp_path, cfg)
    bad = "../../escape"
    results = [
        await P.status(str(home), bad),
        await P.talk(str(home), bad, "x"),
        await P.interrupt(str(home), bad),
        await P.delete(str(home), bad),
        await P.answer(cfg_path, str(home), bad, "a"),
        await P.rerun(cfg_path, str(home), bad, "brainstorm"),
    ]
    for res in results:
        assert res.ok is False and res.next == "error"
        assert "非法" in res.send
    assert not (tmp_path / "escape").exists()


@pytest.mark.asyncio
async def test_session_id_trailing_newline_rejected(cfg, tmp_path):
    """`$` 会放过尾随换行：校验必须用 fullmatch。"""
    home = tmp_path / "home"
    home.mkdir()
    res = await P.status(str(home), SID + "\n")
    assert res.ok is False and "非法" in res.send


@pytest.mark.asyncio
async def test_rerun_rejects_creation_stages(cfg, tmp_path):
    """context/clarify 属创建期，rerun 给结构化 error 而非抛异常。"""
    home = tmp_path / "home"
    home.mkdir()
    Session.open_session(str(home), session_id=SID)
    res = await P.rerun(_write_cfg(tmp_path, cfg), str(home), SID, "context")
    assert res.ok is False and res.next == "error"
    assert "context/clarify" in res.send


@pytest.mark.asyncio
async def test_nonexistent_session_rejected_without_creating_dir(cfg, tmp_path):
    """形状合法但不存在的 id：查询类入口一律报「不存在」，只有 start 能建会话。"""
    home = tmp_path / "home"
    home.mkdir()
    cfg_path = _write_cfg(tmp_path, cfg)
    results = [
        await P.status(str(home), SID),
        await P.talk(str(home), SID, "x"),
        await P.interrupt(str(home), SID),
        await P.delete(str(home), SID),
        await P.answer(cfg_path, str(home), SID, "a"),
        await P.rerun(cfg_path, str(home), SID, "brainstorm"),
    ]
    for res in results:
        assert res.ok is False and res.next == "error"
        assert "会话不存在" in res.send
    assert not (home / "sessions" / SID).exists()  # 绝不按 id 建目录


@pytest.mark.asyncio
async def test_rerun_dispatches_through_stage_registry(cfg, tmp_path, monkeypatch):
    """rerun 只查 rt.stages.RERUNNERS；新增/替换环节无需改 pipeline。"""
    from rt import stages as S

    home = tmp_path / "home"
    home.mkdir()
    Session.open_session(str(home), session_id=SID)
    called = {}

    async def fake_runner(sess, cfg, llm, info_pack):
        called["hit"] = (sess.id, info_pack)

    monkeypatch.setitem(S.RERUNNERS, "brainstorm", fake_runner)
    res = await P.rerun(_write_cfg(tmp_path, cfg), str(home), SID, "brainstorm")
    assert res.ok is True and called["hit"][0] == SID

    # 注册表与 RERUNNABLE 同源，且恰好是创建期之外的五个环节
    assert S.RERUNNABLE == tuple(S.RERUNNERS)
    assert set(S.RERUNNABLE) == set(STAGE_ORDER) - {"context", "clarify"}


# ---------- LLM 重试审计 ----------

@pytest.mark.asyncio
async def test_audit_retries_writes_retry_then_raise(tmp_path):
    """_audit_retries：每次重试一行；末次结论 raise；不落提示词正文。"""
    sess = Session.open_session(str(tmp_path), session_id=SID)

    def handler(request):
        return httpx.Response(500, text="upstream boom")

    transport = httpx.MockTransport(handler)
    ref = {"model": "m", "base_url": "https://fake/v1", "api_key": "k"}
    with pytest.raises(llm.LLMError):
        with P._audit_retries(sess):
            await llm.chat(ref, [{"role": "user", "content": "秘密正文"}],
                           max_retries=1, _transport=transport, _retry_delay=0)

    with open(os.path.join(sess.dir, audit.FILE_NAME), encoding="utf-8") as f:
        lines = [ln for ln in f if ln.strip()]
    assert len(lines) == 2
    assert "llm.retry" in lines[0] and "attempt=1/2" in lines[0] and "retry" in lines[0]
    assert "attempt=2/2" in lines[1] and "raise" in lines[1]
    # 脱敏口径：状态码 / 异常类 / 耗时保留；提示词与响应体正文一律不落盘
    assert all("status=500" in ln and "error=LLMError" in ln and "elapsed=" in ln
               for ln in lines)
    assert all("秘密正文" not in ln and "upstream boom" not in ln for ln in lines)
    assert llm._RETRY_HOOK.get() is None  # 退出后钩子必须复位


@pytest.mark.asyncio
async def test_audit_retries_scrubs_malformed_body(tmp_path):
    """200 但响应体畸形：只记异常类名，不记响应体片段。"""
    sess = Session.open_session(str(tmp_path), session_id=SID)

    def handler(request):
        return httpx.Response(200, text="<html>敏感响应体</html>")

    transport = httpx.MockTransport(handler)
    ref = {"model": "m", "base_url": "https://fake/v1", "api_key": "k"}
    with pytest.raises(llm.LLMError):
        with P._audit_retries(sess):
            await llm.chat(ref, [{"role": "user", "content": "hi"}],
                           max_retries=0, _transport=transport, _retry_delay=0)

    with open(os.path.join(sess.dir, audit.FILE_NAME), encoding="utf-8") as f:
        line = next(ln for ln in f if ln.strip())
    assert "status=200" in line and "error=LLMError" in line
    assert "敏感响应体" not in line


@pytest.mark.asyncio
async def test_audit_retries_survives_unwritable_session(tmp_path):
    """审计写不出（会话目录被删）不得拖垮主流程。"""
    sess = Session.open_session(str(tmp_path), session_id=SID)
    import shutil
    shutil.rmtree(sess.dir)

    def handler(request):
        return httpx.Response(500, text="boom")

    transport = httpx.MockTransport(handler)
    ref = {"model": "m", "base_url": "https://fake/v1", "api_key": "k"}
    with pytest.raises(llm.LLMError):  # 原异常照常抛出，审计失败不掩盖它
        with P._audit_retries(sess):
            await llm.chat(ref, [{"role": "user", "content": "hi"}],
                           max_retries=0, _transport=transport, _retry_delay=0)
