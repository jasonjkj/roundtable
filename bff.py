#!/usr/bin/env python3
"""bff.py — 圆桌引擎对外唯一入口（宿主接入层）。

只做三件事：argparse → 调 rt.pipeline 的 runner → 输出 JSON / NDJSON。
业务编排在 rt/pipeline.py，进度展示在 rt/format.py，离线假 LLM 在 rt/fakes.py。

统一 JSON 契约：{"ok": bool, "send": str|list|dict|None, "next": str, "meta": {...}}
环境变量 RT_FAKE_LLM=1 时由 rt.llm.make_llm_call 选离线假 LLM（不联网、不烧 token）。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from rt import config as C  # noqa: E402
from rt import pipeline as P  # noqa: E402
from rt.format import format_progress  # noqa: E402,F401 —— README 公开面兼容
from rt.pipeline import Result, merged_info_pack  # noqa: E402,F401 —— 同上
from rt.session import STAGE_ORDER  # noqa: E402


def _home() -> str:
    """配置与状态根目录：RT_HOME 环境变量优先（pip 安装后指向数据目录），
    缺省回退脚本所在目录（仓库内 / skill 目录模式零配置可用）。"""
    return os.path.abspath(os.path.expanduser(os.environ.get("RT_HOME") or _HERE))


def _out(ok: bool, send, next_: str, **meta):
    print(json.dumps({"ok": ok, "send": send, "next": next_, "meta": meta},
                     ensure_ascii=False))


def _progress(ev: dict) -> None:
    """进度事件（NDJSON 行）：宿主可实时解析展示，最终结果仍在最后一行。"""
    print(json.dumps({"progress": ev}, ensure_ascii=False), flush=True)


def _emit(result: Result) -> None:
    """编排结果 → 统一 JSON 契约行。"""
    _out(result.ok, result.send, result.next, **result.meta)


async def cmd_start(args) -> None:
    _emit(await P.start(
        args.config, _home(), topic=args.topic, goal=args.goal,
        constraints=args.constraints, criteria=args.criteria,
        info_pack_path=args.info_pack, progress=_progress))


async def cmd_answer(args) -> None:
    _emit(await P.answer(args.config, _home(), args.session, args.text,
                         progress=_progress))


async def cmd_talk(args) -> None:
    _emit(await P.talk(_home(), args.session, args.text))


async def cmd_rerun(args) -> None:
    _emit(await P.rerun(args.config, _home(), args.session, args.stage,
                        progress=_progress))


async def cmd_status(args) -> None:
    _emit(await P.status(_home(), args.session))


async def cmd_interrupt(args) -> None:
    _emit(await P.interrupt(_home(), args.session))


async def cmd_delete(args) -> None:
    _emit(await P.delete(_home(), args.session))


def _build_parser() -> argparse.ArgumentParser:
    """七个子命令的 argparse 组装（只做参数声明，不含业务）。"""
    parser = argparse.ArgumentParser(description="圆桌引擎 BFF")
    # --config 用公共父解析器挂进每个子命令（argparse 要求主参在子命令前，
    # 父解析器让 "--session X --config Y" 这种子命令后置写法也合法）
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", default=os.path.join(_home(), "config.yaml"))
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("start", parents=[common])
    p.add_argument("--topic", required=True)
    p.add_argument("--goal", required=True)
    p.add_argument("--constraints", default="")
    p.add_argument("--criteria", default=None)
    p.add_argument("--info-pack", default=None)
    p.set_defaults(func=cmd_start)

    p = sub.add_parser("answer", parents=[common])
    p.add_argument("--session", required=True)
    p.add_argument("--text", required=True)
    p.set_defaults(func=cmd_answer)

    p = sub.add_parser("talk", parents=[common])
    p.add_argument("--session", required=True)
    p.add_argument("--text", required=True)
    p.set_defaults(func=cmd_talk)

    p = sub.add_parser("rerun", parents=[common])
    p.add_argument("--session", required=True)
    p.add_argument("--stage", required=True, choices=STAGE_ORDER)
    p.set_defaults(func=cmd_rerun)

    p = sub.add_parser("status", parents=[common])
    p.add_argument("--session", required=True)
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("interrupt", parents=[common])
    p.add_argument("--session", required=True)
    p.set_defaults(func=cmd_interrupt)

    p = sub.add_parser("delete", parents=[common])
    p.add_argument("--session", required=True)
    p.set_defaults(func=cmd_delete)
    return parser


def main() -> None:
    C.load_env_file(os.path.join(_home(), ".env"))
    args = _build_parser().parse_args()
    try:
        asyncio.run(args.func(args))
    except Exception as e:  # noqa: BLE001 —— BFF 边界统一报错
        _out(False, str(e), "error")


if __name__ == "__main__":
    main()
