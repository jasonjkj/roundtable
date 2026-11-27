import json
import subprocess
import sys
import os

import pytest
import yaml

import bff as B
from rt import stages as S
from rt.session import Session

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(autouse=True)
def rt_home(tmp_path, monkeypatch):
    """隔离数据根：子进程 bff 一律落 tmp，绝不写仓库 sessions/。"""
    home = tmp_path / "rt_home"
    home.mkdir()
    monkeypatch.setenv("RT_HOME", str(home))
    return home


def run_bff(args, env_extra=None):
    env = dict(os.environ, RT_FAKE_LLM="1", PYTHONPATH=ROOT)
    if env_extra:
        env.update(env_extra)
    return subprocess.run([sys.executable, os.path.join(ROOT, "bff.py")] + args,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, cwd=ROOT)


def _last_json(text):
    """输出含进度事件行 + 最终结果行（最后一行）——取最后一行解析。"""
    for line in reversed(text.strip().splitlines()):
        if line.strip():
            return json.loads(line)
    raise ValueError("no output line")


def test_format_progress_human_readable():
    """format_progress：进度事件 → 一行中文（展示层用，JSON 流仍机器契约）。"""
    assert B.format_progress({"stage": "brainstorm", "status": "start"}) == "【方案风暴】开始"
    assert B.format_progress({"stage": "rank", "status": "done"}) == "【推荐排序】完成"
    # done 带产物首行：阶段完成事件实时可见实质结果（评审/排序/纪要）
    assert B.format_progress({"stage": "rank", "status": "done",
                              "brief": "首选： A —— 理由 X"}) == \
        "【推荐排序】完成：首选： A —— 理由 X"
    assert B.format_progress({"stage": "clarify", "status": "done",
                              "brief": "需澄清 1 问：判断标准？"}) == \
        "【澄清】完成：需澄清 1 问：判断标准？"
    assert B.format_progress(
        {"stage": "brainstorm", "speaker": "成员2（逆向倒推）",
         "status": "member_done", "brief": "方案名： A"}) == \
        "【方案风暴】成员2（逆向倒推） 完成：方案名： A"
    assert B.format_progress(
        {"stage": "converge", "speaker": "评审", "status": "done",
         "brief": "观点： 已收敛"}) == "【收敛风暴】评审：观点： 已收敛"
    # 新事件：调用前「生成中」、耗时、序号/轮次——消灭调用期静默，区分慢与卡死
    assert B.format_progress(
        {"stage": "clarify", "status": "llm", "model": "qiyuan-auto"}) == \
        "【澄清】生成中（qiyuan-auto）"
    assert B.format_progress(
        {"stage": "brainstorm", "speaker": "成员1（类比迁移）", "status": "llm",
         "model": "mem-1"}) == "【方案风暴】成员1（类比迁移） 生成中（mem-1）"
    assert B.format_progress(
        {"stage": "merge", "status": "done", "brief": "名称： A", "elapsed": 12.5}) == \
        "【评审归并】完成：名称： A（12.5 s）"
    assert B.format_progress(
        {"stage": "brainstorm", "speaker": "成员1（类比迁移）",
         "status": "member_done", "brief": "方案名： A",
         "index": 1, "total": 3, "elapsed": 3.0}) == \
        "【方案风暴】1/3 成员1（类比迁移） 完成：方案名： A（3 s）"
    assert B.format_progress(
        {"stage": "converge", "speaker": "成员2", "status": "done",
         "brief": "观点： 附和", "round": 1, "elapsed": 2.5}) == \
        "【收敛风暴】第1轮 成员2：观点： 附和（2.5 s）"
    # 未知事件回退 JSON
    assert "progress" in B.format_progress({"progress": 1})


def test_start_no_ambiguity_full_pipeline(tmp_path):
    cfg = tmp_path / "config.yaml"
    import yaml, shutil
    shutil.copy(os.path.join(ROOT, "config.example.yaml"), cfg)
    # 示例配置 model 为空——测试注入假模型名
    data = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    for tier in data["tiers"].values():
        for m in tier["models"]:
            m["model"] = "fake"
    cfg.write_text(yaml.safe_dump(data), encoding="utf-8")
    out = run_bff(["start", "--topic", "话题", "--goal", "目标",
                  "--criteria", "标准", "--config", str(cfg)])
    payload = _last_json(out.stdout)
    assert payload["ok"] is True
    assert payload["next"] == "done"
    assert "会议纪要" in payload["send"] or "交接卡" in payload["send"]
    assert "delete --session" in payload["send"]   # done 尾部会话清理提示
    assert '"progress"' in out.stdout      # 进度事件流已输出
    assert "member_done" in out.stdout     # 风暴成员完成事件（成员结论实时可见）
    # 阶段完成事件带产物首行：评审归并/推荐排序 done 必须给实质内容，不是空壳
    events = [json.loads(ln)["progress"] for ln in out.stdout.splitlines()
              if ln.strip().startswith('{"progress"')]
    for stage in ("merge", "rank"):
        done = [e for e in events
                if e.get("stage") == stage and e.get("status") == "done"]
        assert done and done[0].get("brief"), f"{stage} 完成事件缺产物摘要"
    sid = payload["meta"]["session_id"]
    status = run_bff(["status", "--session", sid, "--config", str(cfg)])
    assert _last_json(status.stdout)["ok"] is True


def _fake_config(tmp_path):
    """复制示例配置并注入假模型名（新测试共用）。"""
    import shutil
    cfg = tmp_path / "config.yaml"
    shutil.copy(os.path.join(ROOT, "config.example.yaml"), cfg)
    data = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    for tier in data["tiers"].values():
        for m in tier["models"]:
            m["model"] = "fake"
    cfg.write_text(yaml.safe_dump(data), encoding="utf-8")
    return cfg


def test_talk_appends_to_log(tmp_path, rt_home):
    """talk 声称「已记录」就要真落盘：talk-log.md 追加发言。"""
    cfg = _fake_config(tmp_path)
    out = run_bff(["start", "--topic", "话题", "--goal", "目标",
                   "--criteria", "标准", "--config", str(cfg)])
    sid = _last_json(out.stdout)["meta"]["session_id"]
    talk = run_bff(["talk", "--session", sid, "--text", "主人插话：换个思路",
                    "--config", str(cfg)])
    assert _last_json(talk.stdout)["ok"] is True
    log = os.path.join(str(rt_home), "sessions", sid, "talk-log.md")
    assert os.path.exists(log)
    with open(log, encoding="utf-8") as f:
        assert "主人插话：换个思路" in f.read()


def test_answer_records_answers_keeps_criteria(tmp_path, rt_home):
    """criteria 已存在时 answer 不丢答案：answers 落 input，criteria 不被覆盖。"""
    cfg = _fake_config(tmp_path)
    out = run_bff(["start", "--topic", "话题", "--goal", "目标",
                   "--criteria", "原有标准", "--config", str(cfg)])
    assert _last_json(out.stdout)["next"] == "done"  # fake 无疑义 → criteria 已存在
    sid = _last_json(out.stdout)["meta"]["session_id"]
    ans = run_bff(["answer", "--session", sid, "--text", "答一；答二",
                   "--config", str(cfg)])
    assert _last_json(ans.stdout)["ok"] is True
    with open(os.path.join(str(rt_home), "sessions", sid, "input.yaml"),
              encoding="utf-8") as f:
        inp = yaml.safe_load(f)
    assert inp["criteria"] == "原有标准"      # 未被答案覆盖
    assert inp["answers"] == ["答一", "答二"]  # 答案已记录


def test_interrupted_converge_blocks_downstream(tmp_path):
    """converge 中断留痕标 interrupted：rank/summary 拒跑（ok=false error）。

    fake LLM 下确定：MiniGroupChat 每轮调度前先查中断标志（先于任何 speak），
    故 rerun converge 必在 LLM 调用前被中断，无需依赖假回复内容。
    """
    cfg = _fake_config(tmp_path)
    out = run_bff(["start", "--topic", "话题", "--goal", "目标",
                   "--criteria", "标准", "--config", str(cfg)])
    sid = _last_json(out.stdout)["meta"]["session_id"]
    run_bff(["interrupt", "--session", sid, "--config", str(cfg)])
    conv = run_bff(["rerun", "--session", sid, "--stage", "converge",
                    "--config", str(cfg)])
    assert _last_json(conv.stdout)["ok"] is True  # rerun 本身成功（留痕+标 interrupted）
    st = _last_json(run_bff(["status", "--session", sid,
                             "--config", str(cfg)]).stdout)
    assert st["send"]["converge"] == "interrupted"
    for stage in ("rank", "summary"):
        r = run_bff(["rerun", "--session", sid, "--stage", stage,
                     "--config", str(cfg)])
        payload = _last_json(r.stdout)
        assert payload["ok"] is False
        assert payload["next"] == "error"


# ---- C2：澄清答复进下游（helper 单测 + 直证 info_pack + 子进程留痕链路） ----

def test_merged_info_pack_combines_context_and_clarify(tmp_path):
    """C2：context 与 clarify 合并成信息包——澄清问答随包进每个成员。"""
    import bff

    sess = Session.open_session(str(tmp_path), session_id="t-pack")
    sess.save_stage("context", "## 预制信息包\n已知： A")
    sess.save_stage("clarify", "问题： 判断标准？\n\n主人答复：\n- 标准是 X")
    pack = bff.merged_info_pack(sess)
    assert "已知： A" in pack
    assert "主人答复" in pack and "标准是 X" in pack


def test_merged_info_pack_keeps_context_when_no_clarify(tmp_path):
    """C2：clarify 为空串（未跑/无答复）时不拼，context 原样返回。"""
    import bff

    sess = Session.open_session(str(tmp_path), session_id="t-pack2")
    sess.save_stage("context", "ctx")
    assert bff.merged_info_pack(sess) == "ctx"


@pytest.mark.asyncio
async def test_brainstorm_members_receive_clarify_answers(cfg, tmp_path):
    """C2 直证：合并信息包喂真 run_brainstorm，答复文本出现在成员 prompt。"""
    import bff

    sess = Session.open_session(str(tmp_path), session_id="t-pack3")
    sess.save_input("话题", "目标", [], "标准")
    sess.save_stage("context", "已知： A")
    sess.save_stage("clarify", "问题： 判断标准？\n\n主人答复：\n- 标准是 X")
    captured = []

    async def llm(ref, messages, temperature=0.7, seed=None):
        captured.extend(m.get("content", "") for m in messages)
        return "方案名： A\n一句话： a\n关键取舍： t\n切入侧重： 类比迁移"

    await S.run_brainstorm(sess, cfg, llm, info_pack=bff.merged_info_pack(sess))
    assert any("标准是 X" in c for c in captured)  # 澄清答复进成员 prompt
    assert any("已知： A" in c for c in captured)   # context 仍在


def test_answer_appends_clarify_trace(tmp_path, rt_home):
    """C2 子进程链路：answer 把答复追加进 02-clarify.md 留痕（有问必有答）。"""
    cfg = _fake_config(tmp_path)
    out = run_bff(["start", "--topic", "话题", "--goal", "目标",
                   "--criteria", "原有标准", "--config", str(cfg)])
    sid = _last_json(out.stdout)["meta"]["session_id"]
    ans = run_bff(["answer", "--session", sid, "--text", "答一；答二",
                   "--config", str(cfg)])
    assert _last_json(ans.stdout)["ok"] is True
    with open(os.path.join(str(rt_home), "sessions", sid, "02-clarify.md"),
              encoding="utf-8") as f:
        trace = f.read()
    assert "主人答复：" in trace
    assert "- 答一" in trace and "- 答二" in trace


def test_delete_session_removes_dir(tmp_path, rt_home):
    """delete 子命令：删除指定会话目录；非法 id / 不存在报 error。"""
    cfg = _fake_config(tmp_path)
    out = run_bff(["start", "--topic", "话题", "--goal", "目标",
                   "--criteria", "标准", "--config", str(cfg)])
    sid = _last_json(out.stdout)["meta"]["session_id"]
    sess_dir = os.path.join(str(rt_home), "sessions", sid)
    assert os.path.isdir(sess_dir)
    ok = run_bff(["delete", "--session", sid, "--config", str(cfg)])
    assert _last_json(ok.stdout)["ok"] is True
    assert not os.path.exists(sess_dir)
    # 非法 id（路径穿越形）拒绝
    bad = run_bff(["delete", "--session", "../../etc/passwd", "--config", str(cfg)])
    p = _last_json(bad.stdout)
    assert p["ok"] is False and p["next"] == "error"
    # 合法格式但不存在
    miss = run_bff(["delete", "--session", "20260101-000000-abcd",
                    "--config", str(cfg)])
    assert _last_json(miss.stdout)["ok"] is False


def test_cleanup_hint_format():
    """done 清理提示：含 delete 子命令与 session id（宿主可转述用户）。"""
    from rt.pipeline import _cleanup_hint
    hint = _cleanup_hint("20261002-120000-abcd")
    assert "delete --session 20261002-120000-abcd" in hint
    assert "会议记录已保留" in hint
