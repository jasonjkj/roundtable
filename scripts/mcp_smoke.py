"""MCP stdio 冒烟：连 mcp_server.py → 列工具 → 调 roundtable_start（假 LLM）→ 删会话。"""
import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


async def main() -> None:
    env = dict(os.environ, RT_FAKE_LLM="1",
               # 假 LLM 不联网，但零配置简单模式要求这三个变量存在
               RT_BASE_URL="http://fake", RT_API_KEY="fake", RT_MODEL="fake")
    params = StdioServerParameters(
        command=sys.executable,
        args=[os.path.join(HERE, "mcp_server.py")],
        cwd=HERE,
        env=env,
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = [t.name for t in tools.tools]
            print("TOOLS:", ", ".join(names))
            assert "roundtable_start" in names

            s0 = await session.call_tool("roundtable_status",
                                         {"session": "20990101-000000-0000"})
            print("STATUS(nonexist):", s0.content[0].text[:120])

            r = await session.call_tool(
                "roundtable_start",
                {"topic": "冒烟议题：选 A 还是 B", "goal": "验证 MCP 链路",
                 "criteria": "跑通即可"},
            )
            text = r.content[0].text
            print("START RESULT (head):", text[:200].replace("\n", " | "))
            assert "会话 ID" in text, text
            sid = text.split("会话 ID：")[1].split("\n")[0].strip()

            s = await session.call_tool("roundtable_status", {"session": sid})
            print("STATUS:", s.content[0].text[:200].replace("\n", " | "))

            d = await session.call_tool("roundtable_delete", {"session": sid})
            print("DELETE:", d.content[0].text[:100])
    print("MCP SMOKE OK")


if __name__ == "__main__":
    asyncio.run(main())
