"""tests/test_mcp_server.py — MCP 入口的平台适配（docs/pitfalls.md 条目回归）。"""
import pytest

M = pytest.importorskip("mcp_server")


def test_windows_uses_selector_event_loop_policy(monkeypatch):
    """Windows 上必须设 Selector 事件循环（Proactor 与 stdio 传输不兼容）。"""
    class _Policy:
        pass

    called = []
    monkeypatch.setattr(M.sys, "platform", "win32")
    monkeypatch.setattr(M.asyncio, "WindowsSelectorEventLoopPolicy", _Policy,
                        raising=False)
    monkeypatch.setattr(M.asyncio, "set_event_loop_policy",
                        lambda policy: called.append(policy))
    M._apply_platform_event_loop_policy()
    assert len(called) == 1 and isinstance(called[0], _Policy)


def test_non_windows_keeps_default_event_loop(monkeypatch):
    called = []
    monkeypatch.setattr(M.sys, "platform", "darwin")
    monkeypatch.setattr(M.asyncio, "set_event_loop_policy",
                        lambda policy: called.append(policy))
    M._apply_platform_event_loop_policy()
    assert called == []
