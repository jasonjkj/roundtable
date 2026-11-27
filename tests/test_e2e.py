"""test_e2e.py — 端到端黑盒 e2e（CLI 级入口，假 LLM，tmp_path 数据根）。

硬性隔离：数据根一律用 pytest 的 tmp_path 作 RT_HOME，绝不碰真实数据目录
（生产数据根或仓库根 sessions/）。走 subprocess 真实调用 bff.py 二进制入口，
覆盖 start→answer→talk→rerun→status→interrupt→delete 全生命周期，
逐条断言统一 JSON 契约 {"ok","send","next","meta"}、ok=true 与状态流转。
"""
import json
import os
import re
import subprocess
import sys

import pytest
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BFF = os.path.join(ROOT, "bff.py")

# 会话 id 形状契约（真源 rt/session.py:SESSION_ID_RE）；此处保留独立字面量，
# 让 e2e 用期望值校验产物，而不是从被测代码里取答案自证。
SESSION_ID_RE = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{4}$")
CONTRACT_KEYS = {"ok", "send", "next", "meta"}
SEVEN_STAGES = ["context", "clarify", "brainstorm", "merge",
                "converge", "rank", "summary"]


@pytest.fixture
def home(tmp_path):
    """隔离数据根：config/.env/sessions 全落 tmp_path，不写宿主目录。"""
    h = tmp_path / "rt_home"
    h.mkdir()
    return h


def _env(home):
    # 简单模式三件套 + 假 LLM：无需 config.yaml、不联网、不烧 token
    return dict(os.environ, RT_FAKE_LLM="1", RT_HOME=str(home),
                RT_BASE_URL="http://fake.local", RT_API_KEY="fake-key",
                RT_MODEL="fake-model", PYTHONPATH=ROOT)


def run_bff(args, home):
    return subprocess.run(
        [sys.executable, BFF, *args], capture_output=True, text=True,
        encoding="utf-8", errors="replace", env=_env(home), cwd=ROOT)


def _last_json(text):
    """末行才是结果 JSON（前面是 NDJSON 进度行）。"""
    for line in reversed(text.strip().splitlines()):
        if line.strip():
            return json.loads(line)
    raise ValueError("no output line")


def _result(out):
    """校验退出码 + 统一 JSON 契约，返回末行结果。"""
    assert out.returncode == 0, f"非零退出码 {out.returncode}: {out.stderr}"
    payload = _last_json(out.stdout)
    assert set(payload) == CONTRACT_KEYS, f"契约键不符: {set(payload)}"
    return payload


def _state(home, sid):
    with open(os.path.join(str(home), "sessions", sid, "state.json"),
              encoding="utf-8") as f:
        return json.load(f)


def test_e2e_full_lifecycle(home):
    """一条会话走完 start→answer→talk→rerun→status→interrupt→delete。"""
    start = _result(run_bff(["start", "--topic", "冒烟议题：选 A 还是 B",
                             "--goal", "验证端到端链路", "--criteria", "跑通即可"],
                            home))
    assert start["ok"] is True
    assert start["next"] == "done"
    sid = start["meta"]["session_id"]
    assert SESSION_ID_RE.match(sid)
    assert "delete --session" in start["send"]  # done 尾部清理提示
    sess_dir = os.path.join(str(home), "sessions", sid)
    assert os.path.isdir(sess_dir)

    # 全环节跑完
    st = _result(run_bff(["status", "--session", sid], home))
    assert st["next"] == "done"
    assert list(st["send"]) == SEVEN_STAGES
    assert all(v == "done" for v in st["send"].values())

    # answer：答复落盘并续跑，criteria 不被覆盖
    ans = _result(run_bff(["answer", "--session", sid, "--text", "答一；答二"],
                          home))
    assert ans["ok"] is True
    assert ans["next"] == "done"
    with open(os.path.join(sess_dir, "input.yaml"), encoding="utf-8") as f:
        inp = yaml.safe_load(f)
    assert inp["criteria"] == "跑通即可"          # 原有标准未被覆盖
    assert inp["answers"] == ["答一", "答二"]      # 答案已记录

    # talk：插话追加进 talk-log.md，等到驱动
    talk = _result(run_bff(["talk", "--session", sid, "--text", "补一句"],
                           home))
    assert talk["ok"] is True
    assert talk["next"] == "await_input"
    with open(os.path.join(sess_dir, "talk-log.md"), encoding="utf-8") as f:
        assert "补一句" in f.read()

    # rerun brainstorm：只重跑该环节，下游标失效
    rr = _result(run_bff(["rerun", "--session", sid, "--stage", "brainstorm"],
                         home))
    assert rr["ok"] is True
    assert rr["next"] == "await_input"
    st2 = _result(run_bff(["status", "--session", sid], home))
    assert st2["send"]["brainstorm"] == "done"
    assert st2["send"]["context"] == "done"
    assert st2["send"]["clarify"] == "done"
    for stg in ("merge", "converge", "rank", "summary"):
        assert st2["send"][stg] == "invalidated"

    # interrupt：中断标志落 state.json
    itr = _result(run_bff(["interrupt", "--session", sid], home))
    assert itr["ok"] is True
    assert itr["next"] == "await_input"
    assert _state(home, sid)["interrupt"] is True

    # delete：会话目录消失
    dele = _result(run_bff(["delete", "--session", sid], home))
    assert dele["ok"] is True
    assert dele["next"] == "done"
    assert not os.path.exists(sess_dir)


def test_e2e_start_contract_and_progress_stream(home):
    """start：末行 JSON 契约 + 进度 NDJSON 流 + 会话落 RT_HOME。"""
    out = run_bff(["start", "--topic", "话题", "--goal", "目标",
                   "--criteria", "标准"], home)
    payload = _result(out)
    assert payload["ok"] is True and payload["next"] == "done"
    assert "session_id" in payload["meta"]
    assert SESSION_ID_RE.match(payload["meta"]["session_id"])
    # 进度事件流（NDJSON）真实输出
    progress_lines = [ln for ln in out.stdout.splitlines()
                      if ln.strip().startswith('{"progress"')]
    assert progress_lines, "缺进度事件流"
    for ln in progress_lines:
        assert "progress" in json.loads(ln)
    # 会话落在隔离数据根，不落仓库 sessions/
    sid = payload["meta"]["session_id"]
    assert os.path.isdir(os.path.join(str(home), "sessions", sid))
    assert not os.path.isdir(os.path.join(ROOT, "sessions", sid))


def test_e2e_status_stage_table(home):
    """status：send 为七环节状态表且顺序与 STAGE_ORDER 一致。"""
    start = _result(run_bff(["start", "--topic", "t", "--goal", "g",
                             "--criteria", "c"], home))
    sid = start["meta"]["session_id"]
    st = _result(run_bff(["status", "--session", sid], home))
    assert st["ok"] is True
    assert st["next"] == "done"
    assert list(st["send"]) == SEVEN_STAGES
    assert all(v == "done" for v in st["send"].values())


def test_e2e_rerun_invalidates_downstream(home):
    """rerun merge：该环节 done，其后环节 invalidated。"""
    start = _result(run_bff(["start", "--topic", "t", "--goal", "g",
                             "--criteria", "c"], home))
    sid = start["meta"]["session_id"]
    rr = _result(run_bff(["rerun", "--session", sid, "--stage", "merge"], home))
    assert rr["ok"] is True and rr["next"] == "await_input"
    st = _result(run_bff(["status", "--session", sid], home))
    assert st["send"]["merge"] == "done"
    for stg in ("converge", "rank", "summary"):
        assert st["send"][stg] == "invalidated"


def test_e2e_interrupt_blocks_converge_downstream(home):
    """interrupt 后 rerun converge 留痕 interrupted，rank/summary 拒跑。"""
    start = _result(run_bff(["start", "--topic", "t", "--goal", "g",
                             "--criteria", "c"], home))
    sid = start["meta"]["session_id"]
    _result(run_bff(["interrupt", "--session", sid], home))
    conv = _result(run_bff(["rerun", "--session", sid, "--stage", "converge"],
                           home))
    assert conv["ok"] is True
    st = _result(run_bff(["status", "--session", sid], home))
    assert st["send"]["converge"] == "interrupted"
    for stg in ("rank", "summary"):
        r = run_bff(["rerun", "--session", sid, "--stage", stg], home)
        payload = _result(r)
        assert payload["ok"] is False
        assert payload["next"] == "error"


def test_e2e_delete_rejects_bad_or_missing_id(home):
    """delete：合法 id 删除成功；非法/不存在报 error。"""
    start = _result(run_bff(["start", "--topic", "t", "--goal", "g",
                             "--criteria", "c"], home))
    sid = start["meta"]["session_id"]
    ok = _result(run_bff(["delete", "--session", sid], home))
    assert ok["ok"] is True
    assert not os.path.exists(os.path.join(str(home), "sessions", sid))
    bad = _result(run_bff(["delete", "--session", "../../etc/passwd"], home))
    assert bad["ok"] is False and bad["next"] == "error"
    miss = _result(run_bff(["delete", "--session", "20260101-000000-abcd"],
                           home))
    assert miss["ok"] is False and miss["next"] == "error"
