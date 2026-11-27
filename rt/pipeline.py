"""rt/pipeline.py — 会议流程编排（BFF 之外的业务层）。

BFF 只做 argparse → 调这里的 runner → 输出；本模块负责打开会话、调度环节、
组装统一结果 `Result`（ok / send / next / meta）。

结果契约保持不变：`{"ok": bool, "send": ..., "next": str, "meta": {...}}`。
"""
from __future__ import annotations

import os
import shutil
import time
from contextlib import contextmanager
from dataclasses import dataclass, field

import yaml

from . import audit
from . import config as C
from . import stages as S
from .format import brief_line, elapsed_since
from .llm import make_llm_call, reset_retry_hook, set_retry_hook
from .session import SESSION_ID_RE, Session, STAGE_ORDER


@dataclass
class Result:
    ok: bool
    send: object
    next: str
    meta: dict = field(default_factory=dict)


def merged_info_pack(sess) -> str:
    """context 与 clarify 合并成信息包——澄清问答随信息包进每个成员。

    clarify 为空串（未跑/无疑义且无答复）时保持 context 原样不拼。
    """
    context = sess.read_stage("context")
    clarify = sess.read_stage("clarify")
    if not clarify:
        return context
    return context + "\n\n" + clarify


def _cleanup_hint(sid: str) -> str:
    """done 结果尾部追加的会话清理提示（宿主可转述用户决定是否删记录）。

    入口名用 console script `roundtable-bff`（pyproject 注册、宿主按 pip 安装消费）；
    仓库直跑时同一子命令也可用 `python3 bff.py delete --session <id>`。
    """
    return (f"\n\n---\n（本次会议记录已保留；如需删除："
            f"roundtable-bff delete --session {sid}）")


def _session_error(home: str, session_id: str) -> Result | None:
    """外部会话 id 的统一准入（单一真源）：形状合法 + 目录真实存在。

    形状真源是 rt.session.SESSION_ID_RE；用 fullmatch 而非 match，
    避免 `$` 放过尾随换行。`start` 是唯一允许创建会话的入口，不走这里；
    其余命令遇到不存在的 id 一律报错，绝不按 id 建目录。
    """
    if not SESSION_ID_RE.fullmatch(session_id):
        return Result(False, f"非法的会话 id: {session_id}", "error")
    if not os.path.isdir(os.path.join(home, "sessions", session_id)):
        return Result(False, f"会话不存在: {session_id}", "error")
    return None


def _open(config_path: str, home: str, session_id: str | None = None):
    """加载配置并打开会话；仅新建会话时按配置启用池化修剪。"""
    cfg = C.load_config(config_path)
    max_retain = cfg.get("sessions", {}).get("max_retain", 10) if session_id is None else 0
    sess = Session.open_session(home, session_id=session_id, max_retain=max_retain)
    return cfg, sess


@contextmanager
def _audit_retries(sess):
    """把 LLM 重试判定写进会话审计（状态码/异常类/耗时，不记响应体与提示词）。"""
    def hook(ev):
        status = ev["status"] if ev["status"] is not None else "-"
        audit.write(sess.dir, "llm.retry",
                    f"attempt={ev['attempt']}/{ev['total']},status={status},"
                    f"error={ev['error_type']},elapsed={ev['elapsed']}s",
                    "retry" if ev["attempt"] < ev["total"] else "raise",
                    "上游调用失败")
    token = set_retry_hook(hook)
    try:
        yield
    finally:
        reset_retry_hook(token)


async def _run_rest(sess, cfg, llm, progress=None):
    """跑方案风暴之后的五个环节；收敛被中断时返回 None（下游不得静默消费）。"""
    progress = progress or (lambda ev: None)

    async def _wrap(stage, coro, *, t0=None):
        progress({"stage": stage, "status": "start"})
        await coro
        text = sess.read_stage(stage) or ""
        # done 带产物首行：评审归并→候选首段 / 推荐排序→首选行 / 纪要→首行，
        # 用户实时可见每个阶段的实质结果，而非只看到「开始/完成」空壳
        ev = {"stage": stage, "status": "done", "brief": brief_line(text)}
        if t0 is not None:
            ev["elapsed"] = elapsed_since(t0)  # 环节耗时：区分「慢」和「卡死」
        progress(ev)

    await _wrap("brainstorm", S.run_brainstorm(
        sess, cfg, llm, info_pack=merged_info_pack(sess), progress=progress))
    await _wrap("merge", S.run_merge(sess, cfg, llm, progress=progress),
                t0=time.monotonic())
    await _wrap("converge", S.run_converge(sess, cfg, llm, progress=progress))
    if sess.state.get("stages", {}).get("converge", {}).get("status") == "interrupted":
        return None  # 中断留痕不完整，不得被 rank/summary 静默消费
    await _wrap("rank", S.run_rank(sess, cfg, llm, progress=progress),
                t0=time.monotonic())
    progress({"stage": "summary", "status": "start"})
    summary = await S.run_summary(sess, cfg)
    progress({"stage": "summary", "status": "done", "brief": brief_line(summary)})
    return summary


def _interrupted_result(sid: str) -> Result:
    return Result(True,
                  "收敛风暴已被中断，未跑下游；处理插话后 rerun --stage converge 续跑",
                  "await_input", {"session_id": sid})


async def start(config_path: str, home: str, *, topic: str, goal: str,
                constraints: str, criteria: str | None,
                info_pack_path: str | None, progress=None) -> Result:
    """新建会话：上下文 → 澄清；无疑义直通到底，有疑义返回问题清单。"""
    progress = progress or (lambda ev: None)
    cfg, sess = _open(config_path, home)
    info_pack = ""
    if info_pack_path:
        with open(info_pack_path, encoding="utf-8") as f:
            info_pack = f.read()
    sess.save_input(topic, goal,
                    constraints.split("；") if constraints else [], criteria)
    with _audit_retries(sess):
        llm = make_llm_call()
        progress({"stage": "context", "status": "start"})
        await S.run_context(sess, cfg, info_pack, llm, progress=progress)
        progress({"stage": "context", "status": "done"})
        progress({"stage": "clarify", "status": "start"})
        questions = await S.run_clarify(sess, cfg, llm, progress=progress)
        if questions:
            # 澄清内容实时可见：需澄清哪几问，而不是只有「开始/完成」空壳
            progress({"stage": "clarify", "status": "done",
                      "brief": f"需澄清 {len(questions)} 问：" +
                               brief_line("；".join(questions))})
            return Result(True, questions, "await_input",
                          {"session_id": sess.id, "hint": "用 answer 子命令逐问作答"})
        progress({"stage": "clarify", "status": "done", "brief": "无疑义，信息齐全"})
        summary = await _run_rest(sess, cfg, llm, progress=progress)
        if summary is None:
            return _interrupted_result(sess.id)
        return Result(True, summary + _cleanup_hint(sess.id), "done",
                      {"session_id": sess.id})


async def answer(config_path: str, home: str, session_id: str, text: str,
                 progress=None) -> Result:
    """逐问答复澄清问题，随后跑完剩余环节。"""
    bad = _session_error(home, session_id)
    if bad:
        return bad
    progress = progress or (lambda ev: None)
    cfg, sess = _open(config_path, home, session_id=session_id)
    answers = [a.strip() for a in text.split("；") if a.strip()]
    inp = sess.read_input()
    inp.setdefault("answers", []).extend(answers)  # 答案总是记录，不因 criteria 已存在而丢
    if not inp.get("criteria"):
        inp["criteria"] = "；".join(answers)  # 第一问默认补判断标准
    with open(os.path.join(sess.dir, "input.yaml"), "w", encoding="utf-8") as f:
        yaml.safe_dump(inp, f, allow_unicode=True)
    if answers:
        # 答复追加进澄清留痕（02-clarify.md 有问必有答），
        # 且随 merged_info_pack 进后续每个成员的信息包
        with open(sess.stage_path("clarify"), "a", encoding="utf-8") as f:
            f.write("\n主人答复：\n" + "".join(f"- {a}\n" for a in answers))
    summary = None
    with _audit_retries(sess):
        summary = await _run_rest(sess, cfg, make_llm_call(), progress=progress)
    if summary is None:
        return _interrupted_result(sess.id)
    return Result(True, summary + _cleanup_hint(sess.id), "done",
                  {"session_id": sess.id})


async def talk(home: str, session_id: str, text: str) -> Result:
    """会议中插话：落盘留痕，轮级生效。"""
    bad = _session_error(home, session_id)
    if bad:
        return bad
    sess = Session.open_session(home, session_id=session_id)
    with open(os.path.join(sess.dir, "talk-log.md"), "a", encoding="utf-8") as f:
        f.write(f"- {text}\n")
    return Result(True,
                  f"已记录：{text}（插话将轮级生效；用 rerun --stage 触发重跑）",
                  "await_input", {"session_id": session_id})


async def rerun(config_path: str, home: str, session_id: str, stage: str,
                progress=None) -> Result:
    """重跑单个环节；context/clarify 属会话创建期，不提供单独重跑。"""
    bad = _session_error(home, session_id)
    if bad:
        return bad
    cfg, sess = _open(config_path, home, session_id=session_id)
    llm = make_llm_call()
    runner = S.RERUNNERS.get(stage)
    if runner is None:
        return Result(False, "context/clarify 属会话创建期，单独重跑请新建会话（start）",
                      "error")
    if stage in ("rank", "summary") and \
            sess.state.get("stages", {}).get("converge", {}).get("status") == "interrupted":
        return Result(False, "converge 已被中断，先 rerun --stage converge 续跑", "error")
    with _audit_retries(sess):
        await runner(sess, cfg, llm, merged_info_pack(sess))
    return Result(True, f"已重跑 {stage}；下游环节已标失效（status 可查），"
                        "需刷新下游请依次 rerun",
                  "await_input", {"session_id": sess.id})


async def status(home: str, session_id: str) -> Result:
    """七环节状态表（pending/done/invalidated/interrupted）。"""
    bad = _session_error(home, session_id)
    if bad:
        return bad
    sess = Session.open_session(home, session_id=session_id)
    table = {st: sess.state.get("stages", {}).get(st, {}).get("status", "pending")
             for st in STAGE_ORDER}
    return Result(True, table, "done", {"session_id": sess.id})


async def interrupt(home: str, session_id: str) -> Result:
    """置中断标志（下一轮调度前生效）。"""
    bad = _session_error(home, session_id)
    if bad:
        return bad
    sess = Session.open_session(home, session_id=session_id)
    sess.request_interrupt()
    return Result(True, "中断标志已置（下一轮调度前生效）", "await_input",
                  {"session_id": sess.id})


async def delete(home: str, session_id: str) -> Result:
    """删除会话记录；id 与存在性校验统一走 _session_error。"""
    bad = _session_error(home, session_id)
    if bad:
        return bad
    shutil.rmtree(os.path.join(home, "sessions", session_id))
    return Result(True, f"已删除会话记录 {session_id}", "done",
                  {"session_id": session_id})
