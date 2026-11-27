import json
import os

import pytest
from rt import stages as S
from rt.session import Session


def fake_llm(script):
    """按顺序回话的假 LLM。script: list[str]。"""
    state = {"i": 0}

    async def call(ref, messages, temperature=0.7, seed=None):
        i = state["i"]
        state["i"] += 1
        return script[min(i, len(script) - 1)]

    return call


@pytest.mark.asyncio
async def test_clarify_no_ambiguity(cfg, tmp_path):
    sess = Session.open_session(str(tmp_path), session_id="t1")
    sess.save_input("话题", "目标", [], "标准")
    llm = fake_llm(["【无疑义】信息齐全"])
    qs = await S.run_clarify(sess, cfg, llm)
    assert qs == []
    assert "无疑义" in sess.read_stage("clarify")


@pytest.mark.asyncio
async def test_clarify_questions(cfg, tmp_path):
    sess = Session.open_session(str(tmp_path), session_id="t2")
    sess.save_input("话题", "目标", [], None)
    llm = fake_llm(["问题： 判断标准是什么？"])
    qs = await S.run_clarify(sess, cfg, llm)
    assert qs == ["判断标准是什么？"]


@pytest.mark.asyncio
async def test_brainstorm_parallel_and_retrieve(cfg, tmp_path, monkeypatch):
    sess = Session.open_session(str(tmp_path), session_id="t3")
    sess.save_input("话题", "目标", [], "标准")

    async def fake_run_retrievals(kws, rcfg, _transport=None, pool=None):
        return "以下为检索结果，仅作参考：xxx"

    monkeypatch.setattr(S, "run_retrievals", fake_run_retrievals)
    # 成员1 先检索再提方案；成员2/3 直接提方案
    script = ["[RETRIEVE] asyncio gather",
              "方案名： A\n一句话： a\n关键取舍： t\n切入侧重： 类比迁移",
              "方案名： B\n一句话： b\n关键取舍： t\n切入侧重： 逆向倒推",
              "方案名： C\n一句话： c\n关键取舍： t\n切入侧重： 辩证综合"]
    llm = fake_llm(script)
    out = await S.run_brainstorm(sess, cfg, llm, info_pack="信息包")
    assert "方案名： A" in out and "方案名： C" in out
    assert "成员" in out  # 署名留痕


@pytest.mark.asyncio
async def test_converge_interrupt_marks_stage(cfg, tmp_path):
    sess = Session.open_session(str(tmp_path), session_id="t4")
    sess.save_input("话题", "目标", [], "标准")
    sess.save_stage("merge", "名称： X\n定义： d\n为何入选： w")

    async def call(ref, messages, temperature=0.7, seed=None):
        return "观点： ..."

    sess.request_interrupt()
    out = await S.run_converge(sess, cfg, call)
    assert "中断" in out or "interrupt" in out.lower()


@pytest.mark.asyncio
async def test_converge_interrupt_cross_process(cfg, tmp_path):
    """C1：另一进程置中断（直接改盘上 state.json，不经内存态）也能轮级生效。"""
    sess = Session.open_session(str(tmp_path), session_id="t6")
    sess.save_input("话题", "目标", [], "标准")
    sess.save_stage("merge", "名称： X\n定义： d\n为何入选： w")

    async def call(ref, messages, temperature=0.7, seed=None):
        # 模拟另一进程 `bff.py interrupt`：只改盘上 state.json，本进程内存态不动
        with open(os.path.join(sess.dir, "state.json"), encoding="utf-8") as f:
            disk = json.load(f)
        disk["interrupt"] = True
        with open(os.path.join(sess.dir, "state.json"), "w", encoding="utf-8") as f:
            json.dump(disk, f, ensure_ascii=False)
        return "观点： 成员尚未察觉中断"

    assert sess.state.get("interrupt") is False  # 内存态确实未置——旧实现会漏
    out = await S.run_converge(sess, cfg, call)
    assert "中断" in out                                        # 以 Interrupted 收场
    assert "中断" in sess.read_stage("converge")                # 留痕落盘
    assert sess.state["stages"]["converge"]["status"] == "interrupted"  # 留痕含中断标注


@pytest.mark.asyncio
async def test_merge_anonymous_strips_perspective_fingerprint(cfg, tmp_path):
    """I1：匿名盲评 prompt 剥离「切入侧重」视角指纹；署名留痕不动（两视图分离）。"""
    sess = Session.open_session(str(tmp_path), session_id="t7")
    sess.save_input("话题", "目标", [], "标准")
    sess.save_stage("brainstorm",
                    "## 成员1（类比迁移）\n方案名： A\n一句话： a\n关键取舍： t\n切入侧重： 类比迁移\n\n"
                    "## 成员2（逆向倒推）\n方案名： B\n一句话： b\n关键取舍： t\n切入侧重： 逆向倒推")
    captured = []

    async def call(ref, messages, temperature=0.7, seed=None):
        captured.extend(m.get("content", "") for m in messages)
        return "名称： A\n定义： d\n为何入选： w\n\n被归并方案一览：\nB —— b"

    await S.run_merge(sess, cfg, call)
    blob = "\n".join(captured)
    assert "切入侧重" not in blob                        # 盲评消息不带视角指纹
    assert "方案名： A" in blob and "方案名： B" in blob  # 方案本体仍在
    assert "切入侧重" in sess.read_stage("brainstorm")   # 03-brainstorm.md 署名留痕不动


@pytest.mark.asyncio
async def test_full_pipeline_to_summary(cfg, tmp_path):
    """全流程 happy path：各环节 fake 一次跑通，摘要可装配。"""
    sess = Session.open_session(str(tmp_path), session_id="t5")
    sess.save_input("话题", "目标", [], "标准")
    script = [
        "已知： 全部 / 未知： 无",                       # context
        "【无疑义】齐全",                                 # clarify
        "方案名： A\n一句话： a\n关键取舍： t\n切入侧重： 类比迁移",  # brainstorm ×3
        "方案名： B\n一句话： b\n关键取舍： t\n切入侧重： 逆向倒推",
        "方案名： C\n一句话： c\n关键取舍： t\n切入侧重： 辩证综合",
        "名称： A\n定义： d\n为何入选： w\n\n被归并方案一览：\nB —— b",  # merge
        "观点： ok【已收敛】",                            # converge
        "首选： A —— 理由 r\n二选： B —— r2\n三选： C —— r3\n评分表： ...",  # rank
    ]
    llm = fake_llm(script)
    await S.run_context(sess, cfg, "信息包", llm)
    await S.run_clarify(sess, cfg, llm)
    await S.run_brainstorm(sess, cfg, llm, info_pack="信息包")
    await S.run_merge(sess, cfg, llm)
    await S.run_converge(sess, cfg, llm)
    await S.run_rank(sess, cfg, llm)
    summary = await S.run_summary(sess, cfg)
    assert "首选" in summary or "话题" in summary


@pytest.mark.asyncio
async def test_speak_with_retrieval_exhaustion(cfg, tmp_path, monkeypatch):
    """检索轮数耗尽：末轮检索结果须被最终发言消化，[RETRIEVE] 标记不得泄入发言。"""
    calls = []

    async def fake_run_retrievals(kws, rcfg, _transport=None, pool=None):
        return f"检索结果（仅作参考）：{kws}"

    monkeypatch.setattr(S, "run_retrievals", fake_run_retrievals)

    async def llm(ref, messages, temperature=0.7, seed=None):
        calls.append([m["content"] for m in messages])
        if len(calls) <= 2:          # 前两轮都要求检索
            return "[RETRIEVE] 并发选型"
        return "基于检索的最终发言"    # 耗尽后的最终发言

    ref = {"model": "m", "base_url": "b", "api_key": "k"}
    out = await S.speak_with_retrieval(
        [{"role": "user", "content": "问题"}], ref, cfg, llm, max_loops=2)
    assert out == "基于检索的最终发言"   # 不带 [RETRIEVE] 协议标记
    # 末轮检索结果进了最终发言的上下文（不白白丢弃）
    assert any("检索结果（仅作参考）" in c for c in calls[-1])


@pytest.mark.asyncio
async def test_speak_with_retrieval_fetch_chain(cfg, tmp_path, monkeypatch):
    """[FETCH] 全链路：成员发言带 [FETCH] → fake web_fetch 被调 → 回贴进上下文。"""
    calls = []

    async def fake_run_fetch(urls, rcfg, _transport=None, pool=None, summarize=None):
        return "抓取内容（仅作参考）：" + ",".join(u[0] if isinstance(u, tuple) else u
                                                  for u in urls)

    monkeypatch.setattr(S, "run_fetch", fake_run_fetch)

    async def llm(ref, messages, temperature=0.7, seed=None):
        calls.append([m["content"] for m in messages])
        if len(calls) <= 1:
            return "[FETCH] https://docs.python.org/3/library/asyncio.html"
        return "基于抓取全文的最终发言"

    ref = {"model": "m", "base_url": "b", "api_key": "k"}
    out = await S.speak_with_retrieval(
        [{"role": "user", "content": "问题"}], ref, cfg, llm, max_loops=2)
    assert out == "基于抓取全文的最终发言"
    assert any("抓取内容（仅作参考）" in c for c in calls[-1])


@pytest.mark.asyncio
async def test_speak_with_retrieval_fetch_priority(cfg, tmp_path, monkeypatch):
    """同轮 [FETCH] 优先于 [RETRIEVE]：只执行 fetch，不执行 search。"""
    calls = []

    async def fake_run_fetch(urls, rcfg, _transport=None, pool=None, summarize=None):
        calls.append(("fetch", urls))
        return "抓取内容：x"

    async def fake_run_retrievals(kws, rcfg, _transport=None, pool=None):
        calls.append(("retrieve", kws))
        return "检索内容：x"

    monkeypatch.setattr(S, "run_fetch", fake_run_fetch)
    monkeypatch.setattr(S, "run_retrievals", fake_run_retrievals)

    async def llm(ref, messages, temperature=0.7, seed=None):
        if not calls:
            return "[RETRIEVE] 关键词 [FETCH] https://example.com/a"
        return "最终发言"

    ref = {"model": "m", "base_url": "b", "api_key": "k"}
    out = await S.speak_with_retrieval(
        [{"role": "user", "content": "问题"}], ref, cfg, llm, max_loops=2)
    assert out == "最终发言"
    # 只执行了 fetch；渐进式披露下传 (url, focus) 对
    assert calls == [("fetch", [("https://example.com/a", "")])]


@pytest.mark.asyncio
async def test_speak_with_retrieval_exhaustion_strips_fetch(cfg, tmp_path, monkeypatch):
    """检索轮数耗尽：[FETCH] 标记不得泄入发言。"""
    async def fake_run_fetch(urls, rcfg, _transport=None, pool=None, summarize=None):
        return "抓取内容：x"

    monkeypatch.setattr(S, "run_fetch", fake_run_fetch)

    async def llm(ref, messages, temperature=0.7, seed=None):
        if len(messages) < 4:
            return "[FETCH] https://example.com/a"
        return "[FETCH] https://example.com/a\n基于抓取的最终发言"

    ref = {"model": "m", "base_url": "b", "api_key": "k"}
    out = await S.speak_with_retrieval(
        [{"role": "user", "content": "问题"}], ref, cfg, llm, max_loops=2)
    assert "[FETCH]" not in out
    assert "基于抓取的最终发言" in out


@pytest.mark.asyncio
async def test_speak_with_retrieval_readfile_chain(cfg, tmp_path, monkeypatch):
    """[READFILE] 全链路：成员发言带 [READFILE] → fake run_readfiles 被调 → 回贴进上下文。"""
    calls = []

    async def fake_run_readfiles(files, rcfg, _transport=None, pool=None):
        return "文件内容（仅作参考）：" + ",".join(files)

    monkeypatch.setattr(S, "run_readfiles", fake_run_readfiles)

    async def llm(ref, messages, temperature=0.7, seed=None):
        calls.append([m["content"] for m in messages])
        if len(calls) <= 1:
            return "[READFILE] docs/design.md"
        return "基于文件的最终发言"

    ref = {"model": "m", "base_url": "b", "api_key": "k"}
    out = await S.speak_with_retrieval(
        [{"role": "user", "content": "问题"}], ref, cfg, llm, max_loops=2)
    assert out == "基于文件的最终发言"
    assert any("文件内容（仅作参考）" in c for c in calls[-1])


@pytest.mark.asyncio
async def test_speak_with_retrieval_readfile_priority(cfg, tmp_path, monkeypatch):
    """同轮 [READFILE] 优先于 [FETCH]/[RETRIEVE]：只执行 readfile。"""
    calls = []

    async def fake_run_readfiles(files, rcfg, _transport=None, pool=None):
        calls.append(("readfile", files))
        return "文件内容：x"

    async def fake_run_fetch(urls, rcfg, _transport=None, pool=None, summarize=None):
        calls.append(("fetch", urls))
        return "抓取内容：x"

    async def fake_run_retrievals(kws, rcfg, _transport=None, pool=None):
        calls.append(("retrieve", kws))
        return "检索内容：x"

    monkeypatch.setattr(S, "run_readfiles", fake_run_readfiles)
    monkeypatch.setattr(S, "run_fetch", fake_run_fetch)
    monkeypatch.setattr(S, "run_retrievals", fake_run_retrievals)

    async def llm(ref, messages, temperature=0.7, seed=None):
        if not calls:
            return "[RETRIEVE] 词 [FETCH] https://e.com/a [READFILE] docs/a.md"
        return "最终发言"

    ref = {"model": "m", "base_url": "b", "api_key": "k"}
    out = await S.speak_with_retrieval(
        [{"role": "user", "content": "问题"}], ref, cfg, llm, max_loops=2)
    assert out == "最终发言"
    assert calls == [("readfile", ["docs/a.md"])]  # 只执行了 readfile


@pytest.mark.asyncio
async def test_speak_with_retrieval_exhaustion_strips_readfile(cfg, tmp_path, monkeypatch):
    """检索轮数耗尽：[READFILE] 标记不得泄入发言。"""
    async def fake_run_readfiles(files, rcfg, _transport=None, pool=None):
        return "文件内容：x"

    monkeypatch.setattr(S, "run_readfiles", fake_run_readfiles)

    async def llm(ref, messages, temperature=0.7, seed=None):
        if len(messages) < 4:
            return "[READFILE] docs/a.md"
        return "[READFILE] docs/a.md\n基于文件的最终发言"

    ref = {"model": "m", "base_url": "b", "api_key": "k"}
    out = await S.speak_with_retrieval(
        [{"role": "user", "content": "问题"}], ref, cfg, llm, max_loops=2)
    assert "[READFILE]" not in out
    assert "基于文件的最终发言" in out


@pytest.mark.asyncio
async def test_speak_with_retrieval_threads_pool(cfg, tmp_path, monkeypatch):
    """speak_with_retrieval 接 pool 参数并透传给 run_fetch。"""
    from rt.materials import MaterialsPool
    captured = {}

    async def fake_run_fetch(urls, rcfg, _transport=None, pool=None, summarize=None):
        captured["pool"] = pool
        return "抓取块"

    monkeypatch.setattr(S, "run_fetch", fake_run_fetch)

    async def llm(ref, messages, temperature=0.7, seed=None):
        if not captured:
            return "[FETCH] https://example.com/x"
        return "最终发言"

    pool = MaterialsPool(str(tmp_path))
    out = await S.speak_with_retrieval(
        [{"role": "user", "content": "问题"}], {"model": "m"}, cfg, llm,
        max_loops=2, pool=pool)
    assert out == "最终发言"
    assert captured["pool"] is pool  # 池实例被透传下去


@pytest.mark.asyncio
async def test_speak_with_retrieval_fetch_uses_context_tier_summarizer(cfg, tmp_path,
                                                                      monkeypatch):
    """升级项5：speak_with_retrieval 对 [FETCH] 大内容用 context 所在槽（默认写作槽）做摘要。"""
    from rt import retrieval as R
    from rt.materials import MaterialsPool
    calls = []

    async def fake_web_fetch(url, rcfg, _transport=None):
        return "X" * 6000  # 大内容触发摘要

    monkeypatch.setattr(R, "web_fetch", fake_web_fetch)

    async def llm(ref, messages, temperature=0.7, seed=None):
        calls.append(ref.get("model", ""))
        return "[FETCH] https://example.com/x" if len(calls) == 1 else "最终结论"

    pool = MaterialsPool(str(tmp_path))
    out = await S.speak_with_retrieval(
        [{"role": "user", "content": "问题"}], {"model": "mem-1"}, cfg, llm,
        max_loops=3, pool=pool)
    assert out == "最终结论"
    assert "write-model" in calls  # 摘要走写作槽（机械杂活）


@pytest.mark.asyncio
async def test_speak_with_retrieval_max_loops_1_limits_retrieval_rounds(
        cfg, tmp_path, monkeypatch):
    """收敛成员检索限流：max_loops=1 只执行一轮检索，二次标记不重复触发。"""
    runs = {"n": 0}

    async def fake_run_retrievals(kws, rcfg, _transport=None, pool=None):
        runs["n"] += 1
        return "检索结果：x"

    monkeypatch.setattr(S, "run_retrievals", fake_run_retrievals)
    n = {"llm": 0}

    async def llm(ref, messages, temperature=0.7, seed=None):
        n["llm"] += 1
        if n["llm"] == 1:
            return "[RETRIEVE] 关键词A"
        return "最终发言"

    out = await S.speak_with_retrieval(
        [{"role": "user", "content": "问题"}], {"model": "mem-1"}, cfg, llm,
        max_loops=1, pool=None)
    assert out == "最终发言"
    assert runs["n"] == 1  # 每轮最多 1 次检索


@pytest.mark.asyncio
async def test_speak_with_retrieval_policy_off_blocks_retrieval(cfg, tmp_path,
                                                                monkeypatch):
    """升级项6：检索档位 off —— 成员 [RETRIEVE] 不执行，回「检索未启用」。"""
    runs = {"n": 0}

    async def fake_run_retrievals(kws, rcfg, _transport=None, pool=None):
        runs["n"] += 1
        return "检索结果：x"

    monkeypatch.setattr(S, "run_retrievals", fake_run_retrievals)
    cfg["retrieval"]["policy"] = "off"
    n = {"llm": 0}

    async def llm(ref, messages, temperature=0.7, seed=None):
        n["llm"] += 1
        if n["llm"] == 1:
            return "[RETRIEVE] 关键词A"
        return "基于已有材料的最终发言"

    out = await S.speak_with_retrieval(
        [{"role": "user", "content": "问题"}], {"model": "mem-1"}, cfg, llm,
        max_loops=3, pool=None)
    assert runs["n"] == 0                       # 检索未执行
    assert out == "基于已有材料的最终发言"        # 成员直接给结论


@pytest.mark.asyncio
async def test_converge_member_retrieval_aggressive_two_rounds(cfg, tmp_path,
                                                               monkeypatch):
    """升级项6：强化档 —— 收敛成员每轮最多 2 次检索（max_loops=2）。"""
    sess = Session.open_session(str(tmp_path), session_id="t-ag")
    sess.save_input("话题", "目标", [], "标准")
    sess.save_stage("merge", "名称： A\n定义： d\n为何入选： w")
    cfg["retrieval"]["policy"] = "aggressive"
    calls = {"retrieve": 0, "member": 0}

    async def fake_run_retrievals(kws, rcfg, _transport=None, pool=None):
        calls["retrieve"] += 1
        return "检索结果：x"

    monkeypatch.setattr(S, "run_retrievals", fake_run_retrievals)

    async def call(ref, messages, temperature=0.7, seed=None):
        sys_msgs = [m.get("content", "") for m in messages if m.get("role") == "system"]
        if any("主理人" in s for s in sys_msgs):
            return "观点： 已核验【已收敛】"
        calls["member"] += 1
        if calls["member"] <= 2:
            return "[RETRIEVE] 关键词"
        return "观点： 附和"

    await S.run_converge(sess, cfg, call)
    assert calls["retrieve"] == 2  # 强化档该成员检索了 2 轮


@pytest.mark.asyncio
async def test_run_brainstorm_progress_events(cfg, tmp_path):
    """进度流：风暴成员完成后吐 speaker + brief（用户实时可见成员结论）。"""
    sess = Session.open_session(str(tmp_path), session_id="t-pr")
    sess.save_input("话题", "目标", [], "标准")
    events = []

    async def llm(ref, messages, temperature=0.7, seed=None):
        return "方案名： A\n一句话： 一句话概括"

    await S.run_brainstorm(sess, cfg, llm, info_pack="信息包",
                           progress=events.append)
    mems = [e for e in events if e.get("status") == "member_done"]
    assert len(mems) == cfg["members"]["count"]
    assert all(e.get("speaker") and e.get("brief") for e in mems)
    assert mems[0]["brief"] == "方案名： A"


@pytest.mark.asyncio
async def test_run_converge_progress_events(cfg, tmp_path):
    """进度流：收敛中成员/主理人发言完吐 speaker + brief。"""
    sess = Session.open_session(str(tmp_path), session_id="t-prc")
    sess.save_input("话题", "目标", [], "标准")
    sess.save_stage("merge", "名称： A\n定义： d\n为何入选： w")
    events = []

    async def call(ref, messages, temperature=0.7, seed=None):
        sys_msgs = [m.get("content", "") for m in messages if m.get("role") == "system"]
        if any("主理人" in s for s in sys_msgs):
            return "观点： 已核验【已收敛】"
        return "观点： 附和"

    await S.run_converge(sess, cfg, call, progress=events.append)
    sp = [e for e in events if e.get("status") == "done"]
    assert sp and all(e.get("speaker") and e.get("brief") for e in sp)
    assert any(e["speaker"] == "评审" for e in sp)
    assert any(e["speaker"].startswith("成员") for e in sp)


@pytest.mark.asyncio
async def test_llm_event_before_each_call(cfg, tmp_path):
    """生成中事件：context/clarify/merge 每次 LLM 调用前发一条 llm（带模型），消灭调用期静默。"""
    sess = Session.open_session(str(tmp_path), session_id="t-llm")
    sess.save_input("话题", "目标", [], "标准")
    sess.save_stage("brainstorm", "## 成员1（类比迁移）\n方案名： A")
    sess.save_stage("merge", "名称： A\n定义： d\n为何入选： w")
    sess.save_stage("converge", "观点： 已收敛【已收敛】")
    events = []
    called = {"n": 0}

    async def llm(ref, messages, temperature=0.7, seed=None):
        called["n"] += 1
        return "已整理"

    await S.run_context(sess, cfg, "信息包", llm, progress=events.append)
    llm_events = [e for e in events if e.get("status") == "llm"]
    assert len(llm_events) == 1 and llm_events[0]["stage"] == "context"
    assert llm_events[0]["model"]  # 带模型名，用户知道在等谁

    events.clear()
    await S.run_clarify(sess, cfg, llm, progress=events.append)
    assert [e.get("status") for e in events] == ["llm"]

    events.clear()
    await S.run_merge(sess, cfg, llm, progress=events.append)
    assert [e.get("status") for e in events] == ["llm"]

    # 风暴成员（经 speak_with_retrieval）：每次 LLM 调用都有 llm 事件
    events.clear()
    async def mem_llm(ref, messages, temperature=0.7, seed=None):
        return "方案名： B\n一句话： b"
    await S.run_brainstorm(sess, cfg, mem_llm, info_pack="信息包",
                           progress=events.append)
    n_llm = len([e for e in events if e.get("status") == "llm"])
    assert n_llm >= cfg["members"]["count"]  # 每成员至少一次调用前事件
    assert called["n"] >= 0  # 不依赖真实调用计数，仅锁事件结构


@pytest.mark.asyncio
async def test_retrieving_event_has_count(cfg, tmp_path, monkeypatch):
    """检索中事件带条数：宿主可报「fetch 2 条」，而非只有条目名。"""
    events = []

    async def fake_run_fetch(urls, rcfg, _transport=None, pool=None, summarize=None):
        return "抓取内容：x"

    monkeypatch.setattr(S, "run_fetch", fake_run_fetch)

    async def llm(ref, messages, temperature=0.7, seed=None):
        return "[FETCH] https://example.com/a\n[FETCH] https://example.com/b\n最终发言"

    ref = {"model": "m", "base_url": "b", "api_key": "k"}
    out = await S.speak_with_retrieval(
        [{"role": "user", "content": "问题"}], ref, cfg, llm,
        progress=events.append, stage="brainstorm", speaker="成员1（类比迁移）")
    retr = [e for e in events if e.get("status") == "retrieving"]
    assert retr and retr[0]["kind"] == "fetch" and retr[0]["count"] == 2
    assert out == "最终发言"


@pytest.mark.asyncio
async def test_brainstorm_member_done_carries_position_and_elapsed(cfg, tmp_path):
    """风暴成员完成事件带 序号/总数/耗时：用户可看到第 i/N 位、耗时（区分慢与卡死）。"""
    sess = Session.open_session(str(tmp_path), session_id="t-pos")
    sess.save_input("话题", "目标", [], "标准")
    events = []

    async def llm(ref, messages, temperature=0.7, seed=None):
        return "方案名： A\n一句话： 一句话概括"

    await S.run_brainstorm(sess, cfg, llm, info_pack="信息包",
                           progress=events.append)
    mems = [e for e in events if e.get("status") == "member_done"]
    assert len(mems) == cfg["members"]["count"]
    assert all(e.get("index") == i + 1 and e.get("total") == len(mems)
               and isinstance(e.get("elapsed"), (int, float))
               for i, e in enumerate(mems))


@pytest.mark.asyncio
async def test_converge_done_carries_round_and_elapsed(cfg, tmp_path):
    """收敛发言完成事件带 轮次/序号/耗时。"""
    sess = Session.open_session(str(tmp_path), session_id="t-rd")
    sess.save_input("话题", "目标", [], "标准")
    sess.save_stage("merge", "名称： A\n定义： d\n为何入选： w")
    events = []

    async def call(ref, messages, temperature=0.7, seed=None):
        sys_msgs = [m.get("content", "") for m in messages if m.get("role") == "system"]
        if any("主理人" in s for s in sys_msgs):
            return "观点： 已核验【已收敛】"
        return "观点： 附和"

    await S.run_converge(sess, cfg, call, progress=events.append)
    sp = [e for e in events if e.get("status") == "done"]
    assert sp and all(e.get("round") == 1 for e in sp)  # 首轮即收敛
    assert all(e.get("index") == i + 1 for i, e in enumerate(sp))
    assert all(isinstance(e.get("elapsed"), (int, float)) for e in sp)


@pytest.mark.asyncio
async def test_run_brainstorm_injects_pool_summary(cfg, tmp_path):
    """方案风暴成员 prompt 注入池摘要（共享事实）；不注入全文、不泄露他人方案。"""
    sess = Session.open_session(str(tmp_path), session_id="t-p1")
    sess.save_input("话题", "目标", [], "标准")
    pool = sess.materials_pool()
    pool.add("fetch:https://e.com", "fetch", "https://e.com", "X" * 500)
    captured = []

    async def llm(ref, messages, temperature=0.7, seed=None):
        captured.append(messages[-1].get("content", ""))
        return "方案名： A\n一句话： a\n关键取舍： t\n切入侧重： 类比迁移"

    await S.run_brainstorm(sess, cfg, llm, info_pack="信息包")
    blob = "\n".join(captured)
    assert "共享资料" in blob              # 池摘要注入每个成员
    assert "https://e.com" in blob        # 条目来源可见
    assert "X" * 151 not in blob          # 不注入全文（预览截断到 150 字）


@pytest.mark.asyncio
async def test_run_rank_reviewer_retrieval_on_doubt(cfg, tmp_path, monkeypatch):
    """排序评审存疑时 [RETRIEVE] 二次验证：检索被调、结果进评分上下文、产物不带标记。"""
    sess = Session.open_session(str(tmp_path), session_id="t-r1")
    sess.save_input("话题", "目标", [], "标准")
    sess.save_stage("merge", "名称： A\n定义： d\n为何入选： w")
    sess.save_stage("converge", "观点： 已收敛【已收敛】")
    calls = []

    async def fake_run_retrievals(kws, rcfg, _transport=None, pool=None):
        return "核验结果（仅作参考）：" + ",".join(kws)

    monkeypatch.setattr(S, "run_retrievals", fake_run_retrievals)

    async def llm(ref, messages, temperature=0.7, seed=None):
        calls.append([m["content"] for m in messages])
        if len(calls) <= 1:
            return "[RETRIEVE] A 方案的吞吐数据"
        return "首选： A —— 理由 r\n评分表： A 各标准均分"

    out = await S.run_rank(sess, cfg, llm)
    assert "首选" in out
    assert any("核验结果（仅作参考）" in c for c in calls[-1])  # 核验结果进评分上下文
    assert "[RETRIEVE]" not in out  # 标记不泄入排序产物


@pytest.mark.asyncio
async def test_converge_reviewer_retrieval_on_doubt(cfg, tmp_path, monkeypatch):
    """收敛评审存疑时 [RETRIEVE] 二次验证：检索被调、核验结果进评审上下文。"""
    sess = Session.open_session(str(tmp_path), session_id="t-r2")
    sess.save_input("话题", "目标", [], "标准")
    sess.save_stage("merge", "名称： A\n定义： d\n为何入选： w")
    calls = []
    reviewer_calls = {"n": 0}

    async def fake_run_retrievals(kws, rcfg, _transport=None, pool=None):
        return "核验结果（仅作参考）：x"

    monkeypatch.setattr(S, "run_retrievals", fake_run_retrievals)

    async def call(ref, messages, temperature=0.7, seed=None):
        sys_msgs = [m.get("content", "") for m in messages if m.get("role") == "system"]
        calls.append([m["content"] for m in messages])
        if any("主理人" in s for s in sys_msgs):
            reviewer_calls["n"] += 1
            if reviewer_calls["n"] == 1:
                return "[RETRIEVE] A 方案引用的数据"
            return "观点： 已核验【已收敛】"
        return "观点： 附和"

    await S.run_converge(sess, cfg, call)
    assert any("核验结果（仅作参考）" in c for c in calls[-1])  # 核验结果进评审上下文
    assert "已核验" in sess.read_stage("converge")  # 收敛留痕含评审结论
