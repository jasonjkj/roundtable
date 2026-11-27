import json

import httpx
import pytest
from rt import llm


@pytest.mark.asyncio
async def test_chat_returns_content():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "回复内容"}}]})
    transport = httpx.MockTransport(handler)
    ref = {"model": "m", "base_url": "https://fake/v1", "api_key": "k"}
    out = await llm.chat(ref, [{"role": "user", "content": "hi"}],
                         temperature=0.5, seed=1, _transport=transport)
    assert out == "回复内容"


@pytest.mark.asyncio
async def test_chat_retries_then_raises():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(500, text="boom")

    transport = httpx.MockTransport(handler)
    ref = {"model": "m", "base_url": "https://fake/v1", "api_key": "k"}
    with pytest.raises(llm.LLMError):
        await llm.chat(ref, [{"role": "user", "content": "hi"}],
                       max_retries=1, _transport=transport, _retry_delay=0)
    assert calls["n"] == 2  # 首次 + 重试一次


@pytest.mark.asyncio
async def test_chat_malformed_200_body_raises_llm_error():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(200, text="<html>Bad Gateway</html>")

    transport = httpx.MockTransport(handler)
    ref = {"model": "m", "base_url": "https://fake/v1", "api_key": "k"}
    with pytest.raises(llm.LLMError):
        await llm.chat(ref, [{"role": "user", "content": "hi"}],
                       max_retries=1, _transport=transport, _retry_delay=0)
    assert calls["n"] == 2  # 畸形 200 同样走重试，全失败才抛


@pytest.mark.asyncio
async def test_chat_parses_sse_stream():
    """上游强制流式（平台行为，无视 stream=false）时，解析 SSE 并拼接 delta.content。"""
    chunks = [
        'data: {"id":"x","object":"chat.completion.chunk","choices":[{"index":0,'
        '"delta":{"role":"assistant","content":""},"finish_reason":null}]}',
        # 思考过程块：只有 reasoning_content、无 content —— 不应拼入正文
        'data: {"id":"x","object":"chat.completion.chunk","choices":[{"index":0,'
        '"delta":{"reasoning_content":"思考中"},"finish_reason":null}]}',
        'data: {"id":"x","object":"chat.completion.chunk","choices":[{"index":0,'
        '"delta":{"content":"你好"},"finish_reason":null}]}',
        'data: {"id":"x","object":"chat.completion.chunk","choices":[{"index":0,'
        '"delta":{"content":"世界"},"finish_reason":"stop"}]}',
        "data: [DONE]",
    ]
    body = "\n\n".join(chunks)

    def handler(request):
        return httpx.Response(200, text=body,
                              headers={"content-type": "text/event-stream"})

    transport = httpx.MockTransport(handler)
    ref = {"model": "m", "base_url": "https://fake/v1", "api_key": "k"}
    out = await llm.chat(ref, [{"role": "user", "content": "hi"}],
                         _transport=transport, max_retries=0)
    assert out == "你好世界"


@pytest.mark.asyncio
async def test_chat_request_fidelity():
    """锁定请求保真度：URL 拼接、payload 字段、Authorization 头、seed 注入。"""
    captured = {}

    def handler(request):
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["json"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    transport = httpx.MockTransport(handler)
    ref = {"model": "m", "base_url": "https://fake/v1", "api_key": "k"}
    await llm.chat(ref, [{"role": "user", "content": "hi"}], temperature=0.5, seed=42,
                   _transport=transport, max_retries=0)
    assert captured["url"] == "https://fake/v1/chat/completions"
    assert captured["json"]["model"] == "m"
    assert captured["json"]["messages"] == [{"role": "user", "content": "hi"}]
    assert captured["json"]["temperature"] == 0.5
    assert captured["json"]["seed"] == 42
    assert captured["headers"]["authorization"] == "Bearer k"


@pytest.mark.asyncio
async def test_chat_seed_omitted_when_none():
    captured = {}

    def handler(request):
        captured["json"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    transport = httpx.MockTransport(handler)
    ref = {"model": "m", "base_url": "https://fake/v1", "api_key": "k"}
    await llm.chat(ref, [{"role": "user", "content": "hi"}],
                   _transport=transport, max_retries=0)
    assert "seed" not in captured["json"]


def test_make_llm_call_uses_fake_when_env_on(monkeypatch):
    """RT_FAKE_LLM=1：离线冒烟走 rt/fakes，不联网。"""
    from rt.fakes import fake_chat
    monkeypatch.setenv("RT_FAKE_LLM", "1")
    assert llm.make_llm_call() is fake_chat


def test_make_llm_call_uses_real_chat_when_env_off(monkeypatch):
    """未开假 LLM：返回走 chat 的包装（签名统一），不是 fake_chat。"""
    from rt.fakes import fake_chat
    monkeypatch.delenv("RT_FAKE_LLM", raising=False)
    call = llm.make_llm_call()
    assert call is not fake_chat
    assert call.__qualname__.endswith("make_llm_call.<locals>.call")
    assert call.__code__.co_argcount == 4  # (ref, messages, temperature, seed)
