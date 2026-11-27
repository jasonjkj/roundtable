"""rt/session.py — 会话目录：环节拆文件、级联失效、中断标志。

环节文件 = 01-context.md … 07-summary.md；state.json 存环节状态与 interrupt。
"""
from __future__ import annotations

import json
import os
import re
import secrets
import time

STAGE_ORDER = ["context", "clarify", "brainstorm", "merge",
               "converge", "rank", "summary"]
# 会话 id 形状契约（YYYYMMDD-HHMMSS-xxxx）：生成与校验共用这一份，禁止各写一份
SESSION_ID_RE = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{4}$")
_STAGE_FILE = {st: f"{i + 1:02d}-{st}.md" for i, st in enumerate(STAGE_ORDER)}


class Session:
    def __init__(self, dirpath: str):
        self.dir = dirpath
        self.id = os.path.basename(dirpath)  # 简报接口声明 id，逐字代码缺此行，补齐
        os.makedirs(dirpath, exist_ok=True)
        state_path = os.path.join(dirpath, "state.json")
        if os.path.exists(state_path):
            with open(state_path, encoding="utf-8") as f:
                self.state = json.load(f)
        else:
            self.state = {"stages": {}, "interrupt": False}
            self._flush()

    @classmethod
    def open_session(cls, root: str, session_id: str | None = None,
                     max_retain: int = 0) -> "Session":
        if session_id is None:
            session_id = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)
        sess = cls(os.path.join(root, "sessions", session_id))
        if max_retain > 0:
            sess.prune_old(max_retain)  # 调用方显式启用池化时，滚动清理最旧会话
        return sess

    def prune_old(self, max_retain: int) -> list[str]:
        """会话池化：sessions/ 保留最近 max_retain 个会话，删最旧（含本会话在内计数）。

        session id 形如 YYYYMMDD-HHMMSS-xxxx，字典序 = 时间序；非目录忽略。
        max_retain<=0 不修剪。返回被删除的 session id 列表。
        """
        if max_retain <= 0:
            return []
        sessions_dir = os.path.dirname(self.dir)
        if not os.path.isdir(sessions_dir):
            return []
        ids = sorted(d for d in os.listdir(sessions_dir)
                     if os.path.isdir(os.path.join(sessions_dir, d)))
        removed = ids[:-max_retain] if len(ids) > max_retain else []
        import shutil
        for sid in removed:
            shutil.rmtree(os.path.join(sessions_dir, sid), ignore_errors=True)
        return removed

    # ---- input ----
    def save_input(self, topic: str, goal: str, constraints: list,
                   criteria: str | None) -> None:
        import yaml
        data = {"topic": topic, "goal": goal, "constraints": constraints,
                "criteria": criteria}
        with open(os.path.join(self.dir, "input.yaml"), "w", encoding="utf-8") as f:
            yaml.safe_dump(data, f, allow_unicode=True)

    def read_input(self) -> dict:
        import yaml
        with open(os.path.join(self.dir, "input.yaml"), encoding="utf-8") as f:
            return yaml.safe_load(f)

    # ---- stages ----
    def stage_path(self, stage: str) -> str:
        return os.path.join(self.dir, _STAGE_FILE[stage])

    def read_stage(self, stage: str) -> str:
        path = self.stage_path(stage)
        if not os.path.exists(path):
            return ""
        with open(path, encoding="utf-8") as f:
            return f.read()

    def save_stage(self, stage: str, text: str) -> str:
        path = self.stage_path(stage)
        rerun = os.path.exists(path)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        self.mark_stage(stage, "done")
        if rerun:
            self._invalidate_downstream(stage)
        return path

    def mark_stage(self, stage: str, status: str) -> None:
        self.state["stages"].setdefault(stage, {})
        self.state["stages"][stage]["status"] = status
        self.state["stages"][stage]["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        self._flush()

    def _invalidate_downstream(self, stage: str) -> None:
        idx = STAGE_ORDER.index(stage)
        for st in STAGE_ORDER[idx + 1:]:
            if self.state["stages"].get(st, {}).get("status") in ("done",):
                self.state["stages"][st]["status"] = "invalidated"
        self._flush()

    def pending_stages(self) -> list[str]:
        return [st for st in STAGE_ORDER
                if self.state["stages"].get(st, {}).get("status") != "done"]

    # ---- interrupt ----
    def request_interrupt(self) -> None:
        self.state["interrupt"] = True
        self._flush()

    def clear_interrupt(self) -> None:
        self.state["interrupt"] = False
        self._flush()

    # ---- 共享资料池（升级项 1） ----
    def materials_pool(self):
        """会话级共享资料池（惰性单例）：同会话复用同一池实例，去重一致。"""
        if getattr(self, "_materials_pool", None) is None:
            from .materials import MaterialsPool
            self._materials_pool = MaterialsPool(self.dir)
        return self._materials_pool

    def _flush(self) -> None:
        with open(os.path.join(self.dir, "state.json"), "w", encoding="utf-8") as f:
            json.dump(self.state, f, ensure_ascii=False, indent=2)
