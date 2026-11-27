"""rt/engine.py — 迷你 GroupChat 循环。

核心语义抄自 AG2 GroupChat（MIT）：轮流发言 + 共享消息线程 + 条件收敛
（termination message + max turns）。自含 ~70 行，不依赖任何框架。
每轮调度前检查中断标志 —— 插话轮级生效。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Awaitable, Callable


@dataclass
class Message:
    speaker: str
    content: str


@dataclass
class Member:
    name: str
    speak: Callable[[list["Message"]], Awaitable[str]]


@dataclass
class Termination:
    stop_marker: str = "【已收敛】"
    max_rounds_per_member: int = 3


class Interrupted(Exception):
    """宿主插话中断（轮级生效）。"""


class MiniGroupChat:
    def __init__(self, members: list[Member], termination: Termination | None = None,
                 interrupt_check: Callable[[], bool] | None = None,
                 on_message: Callable[[Message], None] | None = None):
        if not members:
            raise ValueError("members 不能为空")
        self.members = members
        self.termination = termination or Termination()
        self.interrupt_check = interrupt_check or (lambda: False)
        self.on_message = on_message or (lambda m: None)
        self.transcript: list[Message] = []

    async def run(self, opening: str) -> list[Message]:
        self.transcript.append(Message(speaker="主持人", content=opening))
        self.on_message(self.transcript[-1])
        max_turns = self.termination.max_rounds_per_member * len(self.members)
        for turn in range(max_turns):
            if self.interrupt_check():           # 每轮调度前检查（轮级）
                raise Interrupted(f"interrupted at turn {turn}")
            member = self.members[turn % len(self.members)]
            reply = await member.speak(self.transcript)
            self.transcript.append(Message(speaker=member.name, content=reply))
            self.on_message(self.transcript[-1])
            if self.termination.stop_marker in reply:
                break
        return self.transcript
