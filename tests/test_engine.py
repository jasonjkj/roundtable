import pytest
from rt.engine import Message, Member, Termination, MiniGroupChat, Interrupted


def make_member(name, replies):
    """按脚本回话的假成员；没台词了就复读最后一句。"""
    state = {"i": 0}

    async def speak(transcript):
        i = state["i"]
        state["i"] += 1
        return replies[i] if i < len(replies) else replies[-1]

    return Member(name=name, speak=speak)


@pytest.mark.asyncio
async def test_round_robin_and_shared_transcript():
    a = make_member("甲", ["甲观点", "甲补充"])
    b = make_member("乙", ["乙观点【已收敛】"])
    chat = MiniGroupChat([a, b], termination=Termination(max_rounds_per_member=1))
    transcript = await chat.run("开场")
    speakers = [m.speaker for m in transcript]
    assert speakers == ["主持人", "甲", "乙"]        # 轮流发言
    # 成员能看到彼此发言（共享线程）：乙的发言脚本收到的 transcript 含甲观点
    assert any("甲观点" in m.content for m in transcript)


@pytest.mark.asyncio
async def test_stop_marker_stops():
    a = make_member("甲", ["停【已收敛】"])
    chat = MiniGroupChat([a])
    transcript = await chat.run("开场")
    assert len(transcript) == 2  # 开场 + 甲一条即停


@pytest.mark.asyncio
async def test_hard_cap():
    a = make_member("甲", ["说个没完"])
    chat = MiniGroupChat([a], termination=Termination(max_rounds_per_member=3))
    transcript = await chat.run("开场")
    assert len(transcript) == 1 + 3  # 硬上限兜底


@pytest.mark.asyncio
async def test_interrupt_checked_per_turn():
    a = make_member("甲", ["1", "2", "3"])
    flags = [False, True]  # 第二轮调度前置 True
    it = iter(flags)

    def check():
        try:
            return next(it)
        except StopIteration:
            return True

    chat = MiniGroupChat([a], termination=Termination(max_rounds_per_member=5),
                         interrupt_check=check)
    with pytest.raises(Interrupted):
        await chat.run("开场")


@pytest.mark.asyncio
async def test_shared_transcript():
    """真实比对 speak 收到的传入参数：后发言成员的线程里含先发言成员的发言。"""
    seen = {}  # name -> 每次调用时收到的 (speaker, content) 快照

    def make_spy(name, reply):
        async def speak(transcript):
            seen.setdefault(name, []).append([(m.speaker, m.content) for m in transcript])
            return reply

        return Member(name=name, speak=speak)

    chat = MiniGroupChat(
        [make_spy("甲", "甲观点"), make_spy("乙", "乙观点"), make_spy("丙", "丙观点")],
        termination=Termination(max_rounds_per_member=1),
    )
    await chat.run("开场")

    # 每个成员调用时刻看到的线程 = 开场 + 此前所有成员发言（逐条全等，非 any 兜底）
    assert seen["甲"][0] == [("主持人", "开场")]
    assert seen["乙"][0] == [("主持人", "开场"), ("甲", "甲观点")]
    assert seen["丙"][0] == [("主持人", "开场"), ("甲", "甲观点"), ("乙", "乙观点")]


@pytest.mark.asyncio
async def test_on_message_callback():
    """on_message 逐条回调（含主持人开场），speaker/content 正确。"""
    a = make_member("甲", ["甲观点"])
    b = make_member("乙", ["乙观点【已收敛】"])
    got = []

    def on_message(m):
        got.append((m.speaker, m.content))

    chat = MiniGroupChat([a, b], termination=Termination(max_rounds_per_member=1),
                         on_message=on_message)
    await chat.run("开场")

    assert got == [("主持人", "开场"), ("甲", "甲观点"), ("乙", "乙观点【已收敛】")]


def test_empty_members_raises():
    with pytest.raises(ValueError):
        MiniGroupChat([])
