"""test_wiring_contract.py — 锁定打包与接线契约（README「接入宿主 / 同步·版本」）。

下游经 `requirements.txt` 的 pin 行消费本包，入口二选一：
  - console script `roundtable-bff = bff:main`（pip 安装后）；
  - MCP server `mcp_server.py`（7 个工具，与子命令一一对应）。
两处入口一旦漂移，下游按 tag 拉到的新版就接线失败——但没有下游回归能发现。
本文件把「发布物结构」与「双入口集合」钉成可执行契约，确定且离线（仅内省）。
"""
import importlib
import importlib.metadata as md
import os
import sys
import tomllib

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYPROJECT = os.path.join(ROOT, "pyproject.toml")

SUBCOMMANDS = ["start", "answer", "talk", "rerun", "status", "interrupt", "delete"]


def _pyproject():
    with open(PYPROJECT, "rb") as f:
        return tomllib.load(f)


def test_pyproject_declares_console_entry_point():
    proj = _pyproject()["project"]
    assert proj["name"] == "roundtable"
    assert proj["scripts"]["roundtable-bff"] == "bff:main"


def test_pyproject_ships_bff_and_rt():
    tool = _pyproject()["tool"]["setuptools"]
    assert tool["packages"] == ["rt"]
    assert "bff" in tool["py-modules"]


def test_pyproject_version_is_semver():
    """版本号可解析且形如 MAJOR.MINOR.PATCH（宿主按 tag 锁版本，须可追溯）。"""
    import re
    version = _pyproject()["project"]["version"]
    assert re.match(r"^\d+\.\d+\.\d+$", version), version


def test_console_entry_point_target_is_importable_and_callable():
    """console script 指向的 `bff:main` 必须真实可导入、可调用。"""
    import bff
    assert callable(bff.main)


def test_console_script_metadata_registered_if_installed():
    """若本环境已安装（含 editable），元数据里应注册 roundtable-bff → bff:main。

    未安装时跳过（源码真源由 test_pyproject_declares_console_entry_point 把关）。
    """
    eps = [e for e in md.entry_points(group="console_scripts")
           if e.name == "roundtable-bff"]
    if not eps:
        pytest.skip("本环境未 pip 安装 roundtable（源码契约已由 pyproject 测试覆盖）")
    assert eps[0].value == "bff:main"


def test_mcp_tools_match_subcommands_one_to_one():
    """MCP server 暴露的工具集 = `roundtable_<子命令>`，7 个，一一对应。"""
    pytest.importorskip("mcp")
    sys.path.insert(0, ROOT)
    mcp_server = importlib.import_module("mcp_server")

    tm = mcp_server.mcp._tool_manager
    names = set(tm._tools.keys())

    assert names == {f"roundtable_{s}" for s in SUBCOMMANDS}
    assert len(names) == len(SUBCOMMANDS)


def test_mcp_rerun_tool_documents_same_stage_set():
    """MCP rerun 工具的 docstring 声明与 CLI --stage 集合一致（仅 brainstorming 外环节）。"""
    pytest.importorskip("mcp")
    sys.path.insert(0, ROOT)
    mcp_server = importlib.import_module("mcp_server")
    tool = mcp_server.mcp._tool_manager._tools["roundtable_rerun"]
    doc = tool.description
    for stage in ("brainstorm", "merge", "converge", "rank", "summary"):
        assert stage in doc
