"""DSH 试验适配器：管寿命 + 输入输出，供继续做 solo / teams 对照。

不接入圆桌产品链路（bff/rt）；只服务 `eval/dsh-solo-vs-teams/`。

依赖：
- Node ≥ 26（本机 23 会静默不跑 dsh CLI；默认用 `npx -y node@26.0.0`）
- `runtime/` 下已 `npm install`（见 README）
- 环境变量里有 API key（默认读 `QF_GENERATOR_KEY`，与 dsh.patch.yml 一致）

返回信封对齐圆桌 BFF：`{ok, send, next, meta}`。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_RUNTIME = _HERE / "runtime"
_BIN = _RUNTIME / "node_modules" / "@deepseek-ai" / "dsh" / "lib" / "bin.js"
_PATCH = _RUNTIME / "dsh.patch.yml"
_TEAM_PATCH = _RUNTIME / "team-mode.patch.yml"


def runtime_ready() -> tuple[bool, str]:
    if not _BIN.is_file():
        return False, f"missing dsh bin: {_BIN} (cd runtime && npm install --registry=https://registry.npmmirror.com)"
    if not _PATCH.is_file():
        return False, f"missing patch: {_PATCH}"
    return True, "ok"


def _node26_prefix() -> list[str]:
    # System Node 23: import.meta.main undefined → silent no-op. Force Node 26.
    return ["npx", "-y", "node@26.0.0"]


def run_prompt(
    *,
    prompt: str,
    cwd: Path | str,
    mode: str = "solo",
    dsh_home: Path | str | None = None,
    timeout_s: float = 600,
    permission_mode: str = "danger-full-access",
) -> dict:
    """跑一轮 headless DSH，返回 {ok, send, next, meta}。"""
    ok, reason = runtime_ready()
    if not ok:
        return {"ok": False, "send": reason, "next": "error", "meta": {"error": reason}}

    cwd = Path(cwd).resolve()
    cwd.mkdir(parents=True, exist_ok=True)
    mode = mode.lower().strip()
    if mode not in ("solo", "teams"):
        return {
            "ok": False,
            "send": f"unknown mode: {mode}",
            "next": "error",
            "meta": {"error": "bad_mode"},
        }

    home = Path(dsh_home) if dsh_home else (_RUNTIME / f".dsh-{mode}-{uuid.uuid4().hex[:8]}")
    home.mkdir(parents=True, exist_ok=True)

    cmd = _node26_prefix() + [
        str(_BIN),
        "--profile",
        "headless",
        "--patch",
        str(_PATCH),
    ]
    if mode == "teams":
        cmd += ["--patch", str(_TEAM_PATCH)]
    cmd += ["--permission-mode", permission_mode, prompt]

    env = dict(os.environ)
    env["DSH_HOME"] = str(home)
    # Common fallbacks used in this workspace
    if not env.get("QF_GENERATOR_KEY") and env.get("ARK_AGENTPLAN_API_KEY"):
        env["QF_GENERATOR_KEY"] = env["ARK_AGENTPLAN_API_KEY"]

    t0 = time.time()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired as e:
        return {
            "ok": False,
            "send": f"timeout after {timeout_s}s",
            "next": "error",
            "meta": {
                "mode": mode,
                "cwd": str(cwd),
                "dsh_home": str(home),
                "wall_s": round(time.time() - t0, 1),
                "error": "timeout",
                "stderr_tail": ((e.stderr or "") if isinstance(e.stderr, str) else "")[-500:],
            },
        }

    wall = round(time.time() - t0, 1)
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if proc.returncode != 0 or not out:
        return {
            "ok": False,
            "send": out or err[-500:] or f"dsh exit {proc.returncode}",
            "next": "error",
            "meta": {
                "mode": mode,
                "cwd": str(cwd),
                "dsh_home": str(home),
                "wall_s": wall,
                "exit": proc.returncode,
                "stderr_tail": err[-500:],
            },
        }
    return {
        "ok": True,
        "send": out,
        "next": "done",
        "meta": {
            "mode": mode,
            "cwd": str(cwd),
            "dsh_home": str(home),
            "wall_s": wall,
            "exit": 0,
        },
    }


def prepare_case_workspace(case_id: str, dest: Path | str) -> Path:
    """把 cases/<id>/workspace 复制到 dest（覆盖）。"""
    src = _HERE / "cases" / case_id / "workspace"
    if not src.is_dir():
        raise FileNotFoundError(src)
    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest)
    prompt = _HERE / "cases" / case_id / "PROMPT.md"
    if prompt.is_file():
        shutil.copy2(prompt, dest / "PROMPT.md")
    return dest


def verify_case(case_id: str, workspace: Path | str) -> dict:
    """跑 cases/<id>/verify.sh <workspace>。"""
    script = _HERE / "cases" / case_id / "verify.sh"
    workspace = Path(workspace).resolve()
    proc = subprocess.run(
        ["bash", str(script), str(workspace)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return {
        "ok": proc.returncode == 0,
        "exit": proc.returncode,
        "stdout": (proc.stdout or "").strip(),
        "stderr": (proc.stderr or "").strip(),
    }


__all__ = [
    "runtime_ready",
    "run_prompt",
    "prepare_case_workspace",
    "verify_case",
]
