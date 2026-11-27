import json
import os
import subprocess
import sys

import bff as B

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_home_defaults_to_script_dir(monkeypatch):
    monkeypatch.delenv("RT_HOME", raising=False)
    assert B._home() == B._HERE


def test_home_follows_rt_home(monkeypatch, tmp_path):
    monkeypatch.setenv("RT_HOME", str(tmp_path))
    assert B._home() == os.path.abspath(str(tmp_path))


def test_home_expands_user(monkeypatch):
    monkeypatch.setenv("RT_HOME", "~/rt-home")
    assert B._home() == os.path.abspath(os.path.expanduser("~/rt-home"))


def _last_json(text):
    for line in reversed(text.strip().splitlines()):
        if line.strip():
            return json.loads(line)
    raise ValueError("no output line")


def test_rt_home_redirects_sessions_and_config(tmp_path):
    """RT_HOME 生效：会话与（缺省）配置都落到 RT_HOME，不写仓库目录。"""
    home = tmp_path / "rthome"
    home.mkdir()
    env = dict(os.environ, RT_FAKE_LLM="1", PYTHONPATH=ROOT, RT_HOME=str(home),
               RT_BASE_URL="https://x", RT_API_KEY="k", RT_MODEL="m")
    out = subprocess.run(
        [sys.executable, os.path.join(ROOT, "bff.py"), "start",
         "--topic", "t", "--goal", "g", "--criteria", "c"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, cwd=ROOT)
    payload = _last_json(out.stdout)
    assert payload["ok"] is True
    sid = payload["meta"]["session_id"]
    assert os.path.isdir(os.path.join(str(home), "sessions", sid))
    assert not os.path.isdir(os.path.join(ROOT, "sessions", sid))


def _env_without_rt_creds(home):
    """剥掉继承来的简单模式三件套，逼 bff 只能从 RT_HOME/.env 取。"""
    env = {k: v for k, v in os.environ.items()
           if k not in ("RT_BASE_URL", "RT_API_KEY", "RT_MODEL")}
    env.update(RT_FAKE_LLM="1", PYTHONPATH=ROOT, RT_HOME=str(home))
    return env


def _run_start(home, env):
    return subprocess.run(
        [sys.executable, os.path.join(ROOT, "bff.py"), "start",
         "--topic", "t", "--goal", "g", "--criteria", "c"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, cwd=ROOT)


def _progress_events(text):
    return [json.loads(ln)["progress"] for ln in text.splitlines()
            if ln.strip().startswith('{"progress"')]


def test_rt_home_env_file_is_loaded(tmp_path):
    """RT_HOME/.env 被 bff.main 载入：进程 env 不提供简单模式三件套，仍能开跑。

    覆盖缺口：RT_HOME 不仅承载 sessions/，还承载 .env 配置（宿主接线靠它）。
    """
    home = tmp_path / "rthome"
    home.mkdir()
    (home / ".env").write_text(
        "RT_BASE_URL=http://fake.local\nRT_API_KEY=fake-key\nRT_MODEL=fake-model\n",
        encoding="utf-8")
    out = _run_start(home, _env_without_rt_creds(home))
    payload = _last_json(out.stdout)
    assert payload["ok"] is True, out.stderr
    assert os.path.isdir(os.path.join(str(home), "sessions",
                                      payload["meta"]["session_id"]))


def test_rt_home_config_yaml_is_default_config_url(tmp_path):
    """RT_HOME/config.yaml 是缺省配置位置：不传 --config 也生效（成员数可观测）。"""
    import yaml
    home = tmp_path / "rthome"
    home.mkdir()
    with open(os.path.join(ROOT, "config.example.yaml"), encoding="utf-8") as f:
        data = yaml.safe_load(f)
    for tier in data["tiers"].values():
        for m in tier["models"]:
            m["model"] = "fake"
    data["members"]["count"] = 1
    (home / "config.yaml").write_text(
        yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")

    out = _run_start(home, _env_without_rt_creds(home))
    assert _last_json(out.stdout)["ok"] is True, out.stderr
    member_done = [e for e in _progress_events(out.stdout)
                   if e.get("status") == "member_done"]
    assert member_done, "缺方案风暴成员完成事件"
    assert all(e.get("total") == 1 for e in member_done), \
        "RT_HOME/config.yaml 的 members.count=1 未生效"


def test_default_config_falls_back_to_three_members(tmp_path):
    """对照：无 config.yaml（简单模式）时 members.count 取内置默认 3。"""
    home = tmp_path / "rthome"
    home.mkdir()
    env = dict(_env_without_rt_creds(home),
               RT_BASE_URL="http://fake.local", RT_API_KEY="fake-key",
               RT_MODEL="fake-model")
    out = _run_start(home, env)
    assert _last_json(out.stdout)["ok"] is True, out.stderr
    member_done = [e for e in _progress_events(out.stdout)
                   if e.get("status") == "member_done"]
    assert member_done and all(e.get("total") == 3 for e in member_done)
