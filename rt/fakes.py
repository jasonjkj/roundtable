"""rt/fakes.py — 离线假 LLM（RT_FAKE_LLM=1）。

只按提示词里的环节标记回模板话，不联网、不烧 token；供 CLI 冒烟与
MCP 冒烟走通全链路。放在 rt/ 而不是 bff.py，是为了让入口只做路由；
真正的测试替身仍可由 tests/ 自行注入。
"""
from __future__ import annotations


async def fake_chat(ref, messages, temperature=0.7, seed=None):
    """按环节标记回模板话（扫全部消息——标记可能在 system 消息里）。"""
    blob = "".join(m.get("content", "") for m in messages)
    if "环节 2：澄清" in blob:
        return "【无疑义】信息齐全"
    if "环节 3：方案风暴" in blob:
        return ("方案名： 假方案\n一句话： 假概括\n关键取舍： 假取舍\n"
                "切入侧重： 假侧重")
    if "环节 4：评审归并" in blob:
        return ("名称： 假候选\n定义： 假定义\n为何入选： 假理由\n\n"
                "被归并方案一览：\n假方案 —— 假概括")
    if "环节 5：收敛风暴" in blob:
        return "观点： 假观点【已收敛】"
    if "环节 6：推荐排序" in blob:
        return ("首选： 假候选 —— 理由 假理由\n二选： 假方案 —— 假理由\n"
                "三选： 假方案 —— 假理由\n评分表： 假表")
    if "整理" in blob and "已知/未知清单" in blob:
        return "已知： 假信息齐全 / 未知： 无"
    return "假回复"
