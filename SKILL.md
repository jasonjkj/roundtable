---
name: roundtable
description: "圆桌会议、开圆桌、圆桌评审、多 agent 评审、对抗性评审、方案质证、多方案取舍、帮我评审一下方案/选型/架构、拿不定主意需要第二意见时使用；遇到多方案取舍、架构选型、不可逆改动等复杂分叉决策即使用户没提，也主动邀请一句「要不要开圆桌评审」（发起权在用户，不擅自开）。多名 AI 成员对抗评审议题（澄清→方案风暴→归并→收敛→排序→纪要），产出经质证的推荐结论，纯文本进/出、只讨论不执行。不适用于：简单问答、事实查询、直接编码实现、已定方案的执行任务。"
---

# Roundtable —— 多 agent 对抗性评审

## 触发场景

**该触发**：用户说"开圆桌 / 圆桌评审一下 / 让几个 agent 评审 / 圆桌会议讨论 X"；或议题本身是高价值分叉决策——多方案取舍、架构/选型/迁移/采购、标准冲突、不可逆改动（此时即使没明说，也**建议主动问一句**要不要开圆桌，不要擅自开）。

**不该触发**：简单问答与事实查询（直接答）；单一方案的执行请求（直接干）；用户已拍板只问怎么落地（照办）；写代码/改配置本身（圆桌只评审不执行）。

Superpowers 工作流的扩展：brainstorming 给你单 agent 的对话式设计，圆桌给需要**多方对抗**的决策补上第二个意见席。典型接点：brainstorming 提出 2-3 方案后、呈现设计前，把方案分歧交给圆桌质证。

<EXTREMELY-IMPORTANT>
圆桌是**子程序调用，不是流程替代**：质证完必须回到 brainstorming 原 Checklist 断点继续（呈现设计 → 用户批准 → 写 spec → writing-plans）。brainstorming 的 HARD-GATE、用户批准门、终态（invoke writing-plans）一概不因圆桌而改变；圆桌结论只是设计的输入，**不能替代用户批准，不触发任何实现动作**。
</EXTREMELY-IMPORTANT>

**双形态**：整仓克隆进 `skills/roundtable/` 即用（或 `pip install` + `roundtable-bff`）。

```bash
git clone https://github.com/jasonjkj/roundtable.git skills/roundtable
python3 skills/roundtable/scripts/enter.py start --topic ... --goal ... --info-pack ...
# 等价：python3 skills/roundtable/bff.py <子命令>
```

入口：`scripts/enter.py` 或根目录 `bff.py`（子命令：start / answer / talk / rerun / status / interrupt / delete；Windows 用 `python`）

<HARD-GATE>
引擎只思考、不搜集。开会前你必须先收集材料（见 Checklist 第 1 步）并喂 `--info-pack`。
跳过收集直接开会 = 让多名成员在信息真空中空辩，产物质证的是幻觉。
</HARD-GATE>

## Checklist

按顺序执行，每项完成再进下一项：

1. **收集材料（你的工作，用你宿主的工具）**——联网搜索取事实与证据（官方文档、数据、规格）；读本地相关文件取现状；从你的记忆里取历史决策与已排除方案。整理成一个文本文件，格式 `## 材料N：<来源>` + 原文摘录，标明出处。
2. **选档（effort）**——`low`（快速给结论、检索关）：目标清晰、事实在握、可逆试错；`high`（深度对抗、按需检索）：目标模糊、多方案强权衡、决策不可逆。**不确定时默认 `high`**。
3. **开会**——`bff.py start --topic <议题> --goal <目标> [--criteria <判据>] --info-pack <文件>`。实时读进度输出。
4. **答澄清**——start 可能返回问题清单（`await_input`）；逐问作答 `bff.py answer`。这是你补充信息的通道，答得越具体结论越准。
5. **取纪要**——读产出的 `07-summary.md`；结论**带回原流程断点**（brainstorming 场景 = 继续呈现设计、走用户批准；无原流程 = 呈给主人定夺），不因纪要"看起来已定"而跳过任何批准门。

## 分工边界（外层找、引擎想）

| 时机 | 谁负责 | 手段 |
|---|---|---|
| 会前 | **你（调用方 agent）** | 宿主自带的搜索/读文件/grep，产出 `--info-pack` |
| 会中 | 引擎（逃生口） | 成员 `[RETRIEVE]`/`[FETCH]`/`[READFILE]` 只读按需检索（`high` 档开） |
| 会后 | 你 | 纪要结论落地；对结论存疑可换 criteria 再开一轮 |

判断标准：**你在场时，搜集永远是你的事**；只有无人值守的会议中，引擎才允许自己伸手。

## 平台适配

任何能跑 `python3` + 读文本的 agent 宿主均可用（macOS / Linux / Windows 全平台；Windows 上命令名是 `python`）。技能自动发现依赖宿主的技能机制（Claude Code 的 Skill 工具、AGENTS.md/规则注入、`skills.external_dirs` 挂载等）；宿主无技能机制时，把本文件路径写进宿主的项目指令即可。

配置根：`enter.py` 默认 `RT_HOME`=本技能目录；pip 安装时用 `RT_HOME` 指数据目录（`.env` / `config.yaml` / `sessions/`）。

配置：复制 `.env.example` → `.env` 填 `RT_BASE_URL` / `RT_API_KEY` / `RT_MODEL` 即可跑；分槽模型再复制 `config.example.yaml` → `config.yaml`。本地差异用 `config.override.yaml`（深合并，gitignore）。详见 `README.md`。
