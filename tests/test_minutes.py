from rt.session import Session, STAGE_ORDER
from rt.minutes import render_minutes, render_handoff_card


def _filled(tmp_path):
    s = Session.open_session(str(tmp_path), session_id="m1")
    s.save_input(topic="话题T", goal="目标G", constraints=["c1"], criteria="标准S")
    s.save_stage("context", "已知： k")
    s.save_stage("clarify", "【无疑义】")
    s.save_stage("brainstorm", "## 成员1\n方案名： A")
    s.save_stage("merge", "名称： A\n定义： d\n为何入选： w")
    s.save_stage("converge", "[成员1] 观点： x")
    s.save_stage("rank", "首选： A —— 理由 r\n二选： B\n三选： C\n评分表： t")
    return s


def test_minutes_five_sections(tmp_path):
    s = _filled(tmp_path)
    m = render_minutes(s)
    for heading in ["一、会议信息", "二、各环节纪要", "三、会议结论", "四、风险与待确认点", "五、下一步"]:
        assert heading in m
    assert "话题T" in m and "首选： A" in m


def test_minutes_invalidated_warning(tmp_path):
    s = _filled(tmp_path)
    s.save_stage("brainstorm", "重跑")   # 下游全 invalidated
    m = render_minutes(s)
    assert "已失效" in m


def test_run_summary_no_self_invalidated_warning(tmp_path):
    """重跑下游后 run_summary：summary 不得出现在「已失效」警告里（先落 done 再渲染）。"""
    s = _filled(tmp_path)
    s.save_stage("brainstorm", "重跑")   # merge/converge/rank/summary 全 invalidated

    async def _run():
        from rt import stages as S
        return await S.run_summary(s, {})

    import asyncio
    out = asyncio.run(_run())
    assert "已失效" in out                                # 上游失效提示保留
    assert "summary" not in out.split("已失效")[1].split("\n")[0]  # 但 summary 不在失效清单里
    assert "会议纪要" in out                              # 五段式正常产出
    assert s.state["stages"]["summary"]["status"] == "done"


def test_handoff_card_five_elements(tmp_path):
    s = _filled(tmp_path)
    c = render_handoff_card(s)
    for k in ["话题", "结论", "理由", "关键背景", "下一步"]:
        assert k in c


def test_handoff_card_reason_takes_convergence_opinion(tmp_path):
    """理由应取「收敛意见：」后的实质内容，而不是成员标题行。"""
    s = _filled(tmp_path)
    s.save_stage("converge",
                 "[成员1]\n观点： 支持线程车队\n\n"
                 "收敛意见： 线程车队为主干、异步边界为演进开关")
    c = render_handoff_card(s)
    assert "异步边界为演进开关" in c
    assert "[成员1]" not in c


def test_minutes_clarify_shows_owner_answers(tmp_path):
    """纪要澄清节应展示主人答复（Q&A 完整性），不只显示问题。"""
    s = _filled(tmp_path)
    s.save_stage("clarify", "问题： 主要 IO 类型是什么？\n\n主人答复：\n- 网络请求为主")
    m = render_minutes(s)
    assert "问题： 主要 IO 类型是什么？" in m
    assert "网络请求为主" in m
