#!/usr/bin/env python3
"""mcp_server.py — 圆桌引擎 MCP 服务器（stdio 传输）。

把 bff.py 的子命令封装为 MCP 工具，供 Claude / WorkBuddy / 任意 MCP 客户端调用。
bff.py 以子进程方式运行：其 stdout 是 NDJSON 进度流 + 最终 JSON 契约行，
本服务器解析后返回结构化结果，MCP 自身的 stdout 通道不受污染。

工具一览（与 bff 子命令一一对应）：
  roundtable_start      新建会议：跑上下文整理与澄清，无疑义直通到底，有疑义返回问题
  roundtable_answer     答复澄清问题，继续跑完剩余环节
  roundtable_talk       会议中插话（落盘留痕，轮级生效）
  roundtable_rerun      重跑指定环节（brainstorm/merge/converge/rank/summary）
  roundtable_status     查看会话七环节状态
  roundtable_interrupt  置中断标志（下一轮调度前生效）
  roundtable_delete     删除会话记录
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from typing import Any

from mcp.server.fastmcp import FastMCP

from rt.format import format_progress_compact as _humanize_progress

_HERE = os.path.dirname(os.path.abspath(__file__))
_BFF = os.path.join(_HERE, "bff.py")


def _apply_platform_event_loop_policy() -> None:
    """Windows 下 stdio 必须用 Selector 事件循环（Proactor 与 anyio/mcp 不兼容）。

    docs/pitfalls.md 有对应条目：改启动段时保留该分支，否则 Windows 上
    MCP 握手会直接挂住。
    """
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


_apply_platform_event_loop_policy()

mcp = FastMCP(
    "roundtable",
    instructions=(
        "多 agent 对抗性 review 引擎：把一个纠结的决策题（选型/架构/策略等多方案强权衡、"
        "标准冲突、目标模糊的议题）交给多名 AI 成员，经「上下文整理→澄清→方案风暴→评审归并"
        "→收敛风暴→推荐排序→纪要」七环节对抗打磨，产出结论与纪要。只讨论不执行。"
        "典型流程：roundtable_start 发起 → 若返回 await_input 则用 roundtable_answer "
        "逐问答复 → 拿到纪要。中途可用 roundtable_talk 插话、roundtable_status 查进度。"
    ),
)


def _dbg(msg: str) -> None:
    """临时调试日志（RT_MCP_DEBUG_LOG 环境变量指向文件时启用）。"""
    path = os.environ.get("RT_MCP_DEBUG_LOG")
    if not path:
        return
    import time
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%H:%M:%S')} [pid={os.getpid()}] {msg}\n")


def _run_bff_blocking(argv: list[str], timeout: float) -> tuple[int, str, str, bool]:
    """阻塞跑 bff.py（在工作线程里执行，见 _run_bff 注释）。"""
    _dbg(f"spawn bff: {argv}")
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")  # 跨平台：bff 中文输出在 Windows 管道下不丢字
    try:
        proc = subprocess.run(
            [sys.executable, _BFF, *argv],
            stdin=subprocess.DEVNULL,  # bff 不读 stdin；避免继承 MCP stdio 管道句柄导致子进程卡死
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=_HERE, env=env, timeout=timeout,
        )
        _dbg(f"bff exited rc={proc.returncode} out={len(proc.stdout)}B")
        return (proc.returncode,
                proc.stdout.decode("utf-8", errors="replace"),
                proc.stderr.decode("utf-8", errors="replace"), False)
    except subprocess.TimeoutExpired as e:
        return (-1,
                (e.stdout or b"").decode("utf-8", errors="replace"),
                (e.stderr or b"").decode("utf-8", errors="replace"), True)


async def _run_bff(argv: list[str], timeout: float = 3600.0) -> dict[str, Any]:
    """跑 bff.py 子进程，解析 NDJSON 进度流 + 末行 JSON 契约。

    用 asyncio.to_thread + 阻塞 subprocess.run，而非 asyncio 子进程：
    Windows 上 MCP stdio 服务的事件循环里起 asyncio 子进程会卡死
    （实测 bff 直接跑 3s，在 FastMCP 循环内 create_subprocess_exec 永不返回），
    工作线程方案同时避免长任务（数分钟）阻塞服务器事件循环。
    """
    returncode, stdout, stderr, timed_out = await asyncio.to_thread(
        _run_bff_blocking, argv, timeout)
    _dbg(f"to_thread returned rc={returncode} timed_out={timed_out}")
    if timed_out:
        return {"ok": False, "send": f"bff 执行超时（{timeout:.0f}s）", "next": "error",
                "meta": {}}

    final: dict[str, Any] | None = None
    milestones: list[str] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "progress" in obj:
            text = _humanize_progress(obj["progress"])
            if text and (not milestones or milestones[-1] != text):
                milestones.append(text)
        elif "ok" in obj:
            final = obj

    if final is None:
        return {"ok": False,
                "send": f"bff 未返回结果（exit={returncode}）：{stderr[-500:]}",
                "next": "error", "meta": {}}
    if milestones:
        final.setdefault("meta", {})["progress"] = milestones[-10:]
    return final


def _fmt(result: dict[str, Any]) -> str:
    """bff JSON 契约 → 给 LLM 客户端看的可读文本。"""
    parts: list[str] = []
    send = result.get("send")
    if isinstance(send, list):
        parts.append("需要澄清的问题：")
        parts.extend(f"{i + 1}. {q}" for i, q in enumerate(send))
    elif send:
        parts.append(str(send))
    meta = result.get("meta") or {}
    if meta.get("session_id"):
        parts.append(f"\n会话 ID：{meta['session_id']}")
    progress = meta.get("progress")
    if progress:
        parts.append("\n过程摘要：\n" + "\n".join(f"- {m}" for m in progress))
    nxt = result.get("next")
    if nxt == "await_input":
        parts.append("\n状态：等待输入（用 roundtable_answer 答复后继续）")
    elif nxt == "error":
        parts.insert(0, "执行失败")
    return "\n".join(parts)


@mcp.tool()
async def roundtable_start(
    topic: str,
    goal: str,
    constraints: str = "",
    criteria: str = "",
    info_pack_path: str = "",
) -> str:
    """发起一场圆桌会议。适合多方案强权衡、标准冲突、目标模糊的决策题；
    不适合目标清晰、单一动作、只要快速结论的简单问题。

    Args:
        topic: 议题（评审什么）
        goal: 目标（想得到什么样的结论）
        constraints: 约束条件，多条用「；」分隔（可选）
        criteria: 判断标准（可选；不填时引擎可能在澄清环节提问）
        info_pack_path: 预搜材料文本文件的绝对路径（可选，喂入上下文环节）
    """
    argv = ["start", "--topic", topic, "--goal", goal]
    if constraints:
        argv += ["--constraints", constraints]
    if criteria:
        argv += ["--criteria", criteria]
    if info_pack_path:
        argv += ["--info-pack", info_pack_path]
    return _fmt(await _run_bff(argv))


@mcp.tool()
async def roundtable_answer(session: str, text: str) -> str:
    """答复澄清问题并继续跑完会议。多条答复用「；」分隔，与问题一一对应。

    Args:
        session: roundtable_start 返回的会话 ID
        text: 答复内容，多条用「；」分隔
    """
    return _fmt(await _run_bff(["answer", "--session", session, "--text", text]))


@mcp.tool()
async def roundtable_talk(session: str, text: str) -> str:
    """向进行中的会议插话（补充信息/纠正方向）。发言落盘留痕，轮级生效。

    Args:
        session: 会话 ID
        text: 插话内容
    """
    return _fmt(await _run_bff(["talk", "--session", session, "--text", text]))


@mcp.tool()
async def roundtable_rerun(session: str, stage: str) -> str:
    """重跑指定环节。下游环节标失效但不自动刷新，需依次 rerun。

    Args:
        session: 会话 ID
        stage: 环节名，可选 brainstorm/merge/converge/rank/summary
    """
    from rt.stages import RERUNNABLE
    if stage not in RERUNNABLE:
        return f"stage 必须是 {'/'.join(RERUNNABLE)} 之一"
    return _fmt(await _run_bff(["rerun", "--session", session, "--stage", stage]))


@mcp.tool()
async def roundtable_status(session: str) -> str:
    """查看会话七环节状态（pending/done/invalidated/interrupted）。

    Args:
        session: 会话 ID
    """
    return _fmt(await _run_bff(["status", "--session", session]))


@mcp.tool()
async def roundtable_interrupt(session: str) -> str:
    """给进行中的会议置中断标志（下一轮调度前生效），用于打断收敛风暴。

    Args:
        session: 会话 ID
    """
    return _fmt(await _run_bff(["interrupt", "--session", session]))


@mcp.tool()
async def roundtable_delete(session: str) -> str:
    """删除指定会话的全部落盘记录。

    Args:
        session: 会话 ID
    """
    return _fmt(await _run_bff(["delete", "--session", session]))


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
