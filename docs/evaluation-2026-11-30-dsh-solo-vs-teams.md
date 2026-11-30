# 2026-11-30 对照实测：DSH solo vs Agent Teams

> 目的：在可并行迷你工程题上，看 Teams 相对单 DSH（检索+读写）有没有增益。  
> 设计：`（设计稿见开发仓 docs/superpowers）`  
> 计划：`（计划稿见开发仓 docs/superpowers）`  
> **可复现脚手架（已入库）：** `eval/dsh-solo-vs-teams/`（`adapter.py` + cases + runtime 配置；见该目录 README）。

## 决定

**硬门槛未过，不跟进 Teams 产品化。** 单 DSH 够用。圆桌「作产品无独立价值」结论不变。  
本次题偏简单（两边均一次验收过），主要测到的是成本；难且真并行的题未覆盖，但不改变「当前不跟进」的决定。

**与业内通识：** 结论方向一致。业界常见口径是——单 agent 已够强、任务偏简单或偏串行时，加多 agent 往往无质量增益、却明显更贵（数倍时间/token）；多 agent 更适合真并行、超单上下文、多源异构信息。本次迷你工程题两边一次验收过、Teams 墙钟约 4～14×，属于「简单任务上协作税」的印证，不是反例。难且真并行场景是否翻盘，本次未测。

## 环境

- dsh：`0.2.2-rc.5`（npm + npmmirror；需 **Node ≥26**，本机 23 会静默不跑 CLI）
- model：`ark-code-latest`
- Teams：headless 下用 overlay `agent-team.config.defaultEnabled: true`（`team-mode.patch.yml`）
- 题：自造 T01 双模块 / T02 共享 config 双键 / T03 读本地 spec 实现 slugify

## 结果

| 题 | mode | 验收 | 墙钟(s) | 成本档 | 返工 | 备注 |
|---|---|---|---:|---|---:|---|
| T01 | solo | pass | 20 | 低 | 0 | |
| T01 | teams | pass | 76 | 中 | 0 | 有分工；墙钟 > solo×2 |
| T02 | solo | pass | 12 | 低 | 0 | |
| T02 | teams | pass | 164 | 高 | 0 | 有分工；墙钟 > solo×2 |
| T03 | solo | pass | 37 | 低 | 0 | |
| T03 | teams | pass | 239 | 高 | 0 | 有分工；墙钟 > solo×2 |

## Verdict

- teams_wins: **0**
- hard_gate_met: **no**（需 ≥2/3 题优于 solo：验收过且返工更少或墙钟 ≤ solo×2）
- conclusion: Teams 能做完且有协作信号，但更慢、返工未更少，**无性价比收益**。
