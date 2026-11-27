"""test_fakes.py — 离线假 LLM（rt/fakes.py）按环节标记回模板话。"""
import pytest

from rt.fakes import fake_chat


@pytest.mark.asyncio
@pytest.mark.parametrize("marker,expected", [
    ("环节 2：澄清", "【无疑义】"),
    ("环节 3：方案风暴", "方案名："),
    ("环节 4：评审归并", "被归并方案一览"),
    ("环节 5：收敛风暴", "【已收敛】"),
    ("环节 6：推荐排序", "首选："),
    ("整理以下信息包为已知/未知清单", "已知："),
])
async def test_fake_chat_routes_by_stage_marker(marker, expected):
    out = await fake_chat({}, [{"role": "user", "content": marker}])
    assert expected in out


@pytest.mark.asyncio
async def test_fake_chat_scans_system_messages_and_falls_back():
    """标记可能在 system 消息里；无标记时回默认话。"""
    out = await fake_chat({}, [
        {"role": "system", "content": "任务（环节 5：收敛风暴）"},
        {"role": "user", "content": "开始"},
    ])
    assert "【已收敛】" in out
    assert await fake_chat({}, [{"role": "user", "content": "无标记"}]) == "假回复"
