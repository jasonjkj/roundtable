"""rt/llm.py — OpenAI 兼容异步客户端（httpx，零 SDK 依赖）。

重试策略：非 2xx / 网络/超时错误 → 重试 max_retries 次，全失败抛 LLMError。
兼容两种响应形态：整体 JSON（标准 OpenAI 非流式）与 SSE 流式（部分上游
平台强制流式、无视 stream=false，需自行解析 data: 行并拼接 delta.content）。
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import os
import time

import httpx


class LLMError(Exception):
    pass


# 重试判定点的观测钩子：由编排层按会话绑定，chat 只负责回调；
# 用 ContextVar 而非函数参数，避免改动 chat 的公开签名与调用方。
_RETRY_HOOK: contextvars.ContextVar = contextvars.ContextVar(
    "rt_llm_retry_hook", default=None)


def set_retry_hook(hook):
    """绑定重试钩子，返回 token（与 reset_retry_hook 配对）。"""
    return _RETRY_HOOK.set(hook)


def reset_retry_hook(token) -> None:
    _RETRY_HOOK.reset(token)


def make_llm_call():
    """按 RT_FAKE_LLM 选择真假实现。

    假实现（rt/fakes.py）只供离线冒烟；真实现把重试留给 chat 自身。
    返回的 call 签名统一为 (ref, messages, temperature=0.7, seed=None)。
    """
    if os.environ.get("RT_FAKE_LLM") == "1":
        from .fakes import fake_chat
        return fake_chat

    async def call(ref, messages, temperature=0.7, seed=None):
        return await chat(ref, messages, temperature=temperature, seed=seed)
    return call


def _parse_sse(text: str) -> str:
    """解析 OpenAI SSE 流式响应，拼接 delta.content（不含 reasoning_content）。"""
    parts: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        payload = line[len("data:"):].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            obj = json.loads(payload)
        except json.JSONDecodeError:
            continue
        choices = obj.get("choices") or []
        if not choices:
            continue
        delta = choices[0].get("delta") or {}
        content = delta.get("content")
        if content:
            parts.append(content)
    return "".join(parts)


async def chat(ref: dict, messages: list[dict], temperature: float = 0.7,
               seed: int | None = None, timeout: float = 180.0,
               max_retries: int = 2, _transport=None, _retry_delay: float = 1.0) -> str:
    url = ref["base_url"].rstrip("/") + "/chat/completions"
    payload: dict = {"model": ref["model"], "messages": messages, "temperature": temperature}
    if seed is not None:
        payload["seed"] = seed
    headers = {"Authorization": f"Bearer {ref['api_key']}"}
    last_err: Exception | None = None
    for attempt in range(max_retries + 1):
        t0 = time.monotonic()
        status: int | None = None
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=_transport) as client:
                resp = await client.post(url, json=payload, headers=headers)
            status = resp.status_code
            if resp.status_code == 200:
                text = resp.text
                try:
                    data = json.loads(text)
                    return data["choices"][0]["message"]["content"]
                except json.JSONDecodeError:
                    content = _parse_sse(text)
                    if not content:
                        raise ValueError("SSE 流中无可用内容")
                    return content
            last_err = LLMError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        except httpx.HTTPError as e:
            last_err = e
        except (KeyError, IndexError, ValueError) as e:
            last_err = LLMError(f"响应体畸形: {e!r} (body: {resp.text[:200]})")
        hook = _RETRY_HOOK.get()
        if hook is not None:
            # 审计只收「发生了什么」：状态码 / 异常类名 / 耗时，响应体与提示词不进日志
            hook({"attempt": attempt + 1, "total": max_retries + 1,
                  "status": status, "error_type": type(last_err).__name__,
                  "elapsed": round(time.monotonic() - t0, 1)})
        if attempt < max_retries and _retry_delay:
            await asyncio.sleep(_retry_delay)
    raise LLMError(str(last_err))
