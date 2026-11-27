"""test_cli_contract.py — 锁定「子命令契约」（原先只散落在 --help 里）。

README 的「API / 模块参考 · 子命令契约」把 7 个子命令的参数/必需性/`--config`
位置写成了文档；本文件用 `argparse` 的真实行为（`--help` 退出 0、缺必需参退出 2、
`--config` 只挂在子命令上）做黑盒回归，不联网、确定可重复。

背景：子命令集合与参数曾只靠 `--help` 人工发现，无回归锚点（recon 记录的缺口）。
"""
import json
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BFF = os.path.join(ROOT, "bff.py")

# 与 README 子命令契约表一致的 7 个子命令
SUBCOMMANDS = ["start", "answer", "talk", "rerun", "status", "interrupt", "delete"]

# 每个子命令文档声明的自有参数（--config 由公共父解析器提供，见下）
SUBCOMMAND_FLAGS = {
    "start": ["--topic", "--goal", "--constraints", "--criteria", "--info-pack"],
    "answer": ["--session", "--text"],
    "talk": ["--session", "--text"],
    "rerun": ["--session", "--stage"],
    "status": ["--session"],
    "interrupt": ["--session"],
    "delete": ["--session"],
}

_TOPLEVEL_SUBS_RE = re.compile(r"\{([a-z,]+)\}")


def _help(args, home):
    env = dict(os.environ, RT_HOME=str(home), PYTHONPATH=ROOT)
    return subprocess.run([sys.executable, BFF, *args, "--help"],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, cwd=ROOT)


def test_toplevel_help_lists_exactly_seven_subcommands(tmp_path):
    out = _help([], tmp_path)
    assert out.returncode == 0, out.stderr
    m = _TOPLEVEL_SUBS_RE.search(out.stdout)
    assert m, f"--help 未列出子命令集合:\n{out.stdout}"
    assert m.group(1).split(",") == SUBCOMMANDS


@pytest.mark.parametrize("sub", SUBCOMMANDS)
def test_subcommand_help_exits_0_and_documents_its_flags(sub, tmp_path):
    out = _help([sub], tmp_path)
    assert out.returncode == 0, out.stderr
    for flag in SUBCOMMAND_FLAGS[sub] + ["--config"]:
        assert flag in out.stdout, f"{sub} --help 缺 {flag}"


def test_rerun_stage_choices_match_documented_set(tmp_path):
    """rerun --stage 的 argparse choices = 七环节全集（与 README 一致）。"""
    out = _help(["rerun"], tmp_path)
    choices = re.search(r"--stage (\{[^}]+\})", out.stdout)
    assert choices, out.stdout
    stages = choices.group(1).strip("{}").split(",")
    assert stages == ["context", "clarify", "brainstorm", "merge",
                      "converge", "rank", "summary"]


def _run(args, home):
    env = dict(os.environ, RT_HOME=str(home), PYTHONPATH=ROOT)
    return subprocess.run([sys.executable, BFF, *args],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, cwd=ROOT)


def test_missing_required_args_exit_2(tmp_path):
    """缺必需参数 → argparse 退出码 2（契约：必需性由解析器把关）。"""
    for args in (["start", "--topic", "t"],          # 缺 --goal
                 ["status"],                          # 缺 --session
                 ["answer", "--session", "s"]):       # 缺 --text
        out = _run(args, tmp_path)
        assert out.returncode == 2, f"{args} 应报缺参，实际 rc={out.returncode}"


def test_config_flag_placement_after_subcommand(tmp_path):
    """`--config` 挂在子命令上：放子命令之后合法；放子命令之前被拒（rc=2）。

    这条正是 README 子命令契约里「--config 子命令后置」的理由——父解析器
    只把 --config 注册到各子命令，主命令不认。
    """
    after = _run(["status", "--session", "20260101-000000-abcd",
                  "--config", str(tmp_path / "nope.yaml")], tmp_path)
    assert after.returncode == 0, after.stderr

    before = _run(["--config", str(tmp_path / "nope.yaml"), "status",
                   "--session", "20260101-000000-abcd"], tmp_path)
    assert before.returncode == 2, before.stdout


def _last_json(text):
    for line in reversed(text.strip().splitlines()):
        if line.strip():
            return json.loads(line)
    raise ValueError("no output line")


def test_rerun_creation_stage_is_structured_error_not_traceback(tmp_path):
    """向后兼容：context/clarify 不能单独重跑——rc=0 + ok=false，不是异常栈。"""
    out = _run(["rerun", "--session", "20260101-000000-abcd",
                "--stage", "context"], tmp_path)
    assert out.returncode == 0, out.stderr
    payload = _last_json(out.stdout)
    assert payload["ok"] is False and payload["next"] == "error"
    assert "Traceback" not in out.stderr


def test_status_rejects_traversal_session_id(tmp_path):
    """会话 id 校验前移到编排层：CLI 传入 `../` 不得在数据根外建目录。"""
    bad = "../../escape_" + tmp_path.name
    out = _run(["status", "--session", bad], tmp_path)
    assert out.returncode == 0, out.stderr
    payload = _last_json(out.stdout)
    assert payload["ok"] is False and "非法" in payload["send"]
    assert not (tmp_path.parent / f"escape_{tmp_path.name}").exists()
