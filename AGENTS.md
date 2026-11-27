# AGENTS.md — roundtable（多 agent 对抗性 review 引擎）

> 面向在本仓工作的 AI / 人：**提交前先自测，冒烟全绿再提交。**
> 本文件是开发与提交约定；功能、用法与 API 见 `README.md`。

## 为什么要（自测责任自负）

本包通常被下游宿主以 **git tag 锁版本**消费（入口 `roundtable-bff`，或把本目录当技能目录挂载）。
下游**不跑本仓的单测与链路冒烟**——它只按 tag 拉包、跑入口。因此本仓的质量门只能自己把关：

- 改动只有在本仓自测通过、并（若涉及契约）bump 版本打新 tag 后，下游才会真正拿到新版；
- 下游拿不到失败信号：本仓冒烟不绿就提交 = 把问题直接塞给下游。

**结论：本仓自测责任自负，任何提交前必须跑完下面「黑盒冒烟」全绿。**

## 入口清单

| 入口 | 命令 | 作用 | 关键 env |
|---|---|---|---|
| console script | `roundtable-bff <子命令>` | pip 安装后的正式入口（`pyproject.toml` → `roundtable-bff = bff:main`） | `RT_HOME`（数据根） |
| 仓库直跑 | `python3 bff.py <子命令>` | 未安装成包时等价入口（零配置，配置/状态落在脚本目录） | `RT_HOME` |
| MCP server | `python3 mcp_server.py` | stdio MCP 服务（暴露 7 个工具，与子命令一一对应） | `RT_HOME`、`RT_MCP_DEBUG_LOG` |
| MCP 冒烟 | `python3 scripts/mcp_smoke.py` | MCP 全链路冒烟（假 LLM，不烧 token） | `RT_HOME` |

子命令：`start` / `answer` / `talk` / `rerun` / `status` / `interrupt` / `delete`。
统一输出 JSON 契约 `{"ok": bool, "send": ..., "next": str, "meta": {...}}`，
长任务（`start`/`answer`）先出若干 NDJSON 进度行，**末行才是结果 JSON**。

**关键 env（数据根）**：
- 数据/状态根：`RT_HOME`（承载 `.env` / `config.yaml` / `sessions/`）。**缺省回退脚本所在目录**——
  仓库直跑时零配置即可用；作 pip 包或整目录当 skill 挂载时用 `RT_HOME` 指向数据目录。
- 简单模式：`RT_BASE_URL` / `RT_API_KEY` / `RT_MODEL`（无 `config.yaml` 时三个槽位共用同一模型）。
- 离线冒烟：`RT_FAKE_LLM=1`（内置假 LLM 走通全链路，**不联网、不烧 token**）。
- 选档：`RT_EFFORT=low|high`（默认 `high`）。

## 仓库版图与单域声明

本仓做**单域声明**（不按域拆包）：`rt/` 就是一个域，内部按能力分模块；
域表与依赖边登记在 `docs/DEPENDENCIES.md`。

- 允许的 import 方向：`bff → rt.pipeline → rt.stages → {prompts, engine, retrieval, session, config, llm, audit, format}`；
  `rt/*` 禁止 import `bff` 或 `mcp_server`（反向依赖 = 循环）。
- 新增模块必须一句话说清职责，并同步 `docs/DEPENDENCIES.md` 的域表与依赖边。
- 展示层只放 `rt/format.py`；入口只放 `bff.py`；业务编排不得回流 BFF。

### 配置形态：按环节选档（有意为之）

常见做法是 `provider:` + `providers:` 注册表 + `${ENV}` 插值；本仓实际是
`tiers.<档>.models[]` 别名池 + `base_url_env` / `api_key_env` 指针。理由：
本仓的模型选择是「按环节选档、档内多模型兜底」，不是按 provider 插拔；
密钥指针形式避免把 key 写进 YAML。改回注册表前先改本节。

## 黑盒冒烟（逐条可跑，全绿才允许提交）

> 命令用 `python3`（macOS / Linux）；Windows 换成 `python`。
> 依赖：`pip install -r requirements.txt -r requirements-dev.txt`；
> 跑 MCP 冒烟再补 `pip install -r requirements-mcp.txt`。
> **绝不**用真实数据目录——一律用 `/tmp` 临时目录作 `RT_HOME`。
> 一条命令版：`bash scripts/ops/smoke.sh`（等价于 文档路径自检 + ①–④ + MCP 冒烟，非零即红）；
> 提交前钩子见 `hooks/pre-commit`（按文件内注释安装一次即可）。

### ① 单测全绿

```bash
python3 -m pytest -q            # 期望：以本条命令实测为准（退出码 0、无 failed/error）
```

### ② 入口存活（import + 版本 + `--help`）

```bash
python3 -c "import bff, rt; print('import OK')"                                        # 期望：import OK
python3 -c "import re,pathlib; print(re.search(r'^version = \"([^\"]+)\"', \
  pathlib.Path('pyproject.toml').read_text(), re.M).group(1))"                          # 期望：版本号（当前 0.3.5）
RT_HOME=/tmp/rt_smoke python3 bff.py --help                                            # 期望：usage 列出 7 个子命令，退出码 0
```

### ③ E2E 冒烟（独立跑，用 `/tmp` 临时目录）

```bash
rm -rf /tmp/rt_smoke && mkdir -p /tmp/rt_smoke
export RT_FAKE_LLM=1 RT_HOME=/tmp/rt_smoke \
       RT_BASE_URL=http://fake RT_API_KEY=fake RT_MODEL=fake

python3 bff.py start --topic "冒烟议题：选 A 还是 B" --goal "验证链路" --criteria "跑通即可"
#   期望：末行结果 JSON {"ok": true, "next": "done", "meta": {"session_id": "..."}}，退出码 0

SID=$(ls /tmp/rt_smoke/sessions | head -1)     # 会话落在 RT_HOME 下
python3 bff.py status --session "$SID"          # 期望：ok=true，send 七环节多为 done
python3 bff.py talk --session "$SID" --text "补一句"        # 期望：ok=true, next=await_input
python3 bff.py interrupt --session "$SID"       # 期望：ok=true，中断标志已置
python3 bff.py rerun --session "$SID" --stage brainstorm    # 期望：ok=true，已重跑 brainstorm
python3 bff.py delete --session "$SID"          # 期望：ok=true，已删除会话记录

RT_HOME=/tmp/rt_smoke python3 scripts/mcp_smoke.py           # 期望：末行 "MCP SMOKE OK"
```

## 验收标准

- **单测**：`python3 -m pytest -q` 退出码 0，**无 failed / error**（passing 数可随测试增删变化）。
- **入口存活**：`import bff, rt` 无异常；版本号可读；`bff.py --help` 退出码 0 且列出 7 个子命令。
- **E2E**：每条子命令退出码 0，结果 JSON `"ok": true`；`start` 末行 `next` 为 `done` 且含 `meta.session_id`；
  `status` 的 `send` 为七环节状态表；`delete` 后会话目录消失。
- **MCP 冒烟**：末行输出 `MCP SMOKE OK`，且已列出 7 个工具（`roundtable_start … delete`）。
- 任一不满足 = **冒烟未全绿，禁止提交**。

## 不能真 E2E 的项（降级口径）

以下需真实模型 / 网络，离线冒烟**不覆盖**，按降级口径处理：

| 项 | 为什么不能离线 E2E | 降级口径 |
|---|---|---|
| 真实模型调用、多槽路由（`config.yaml`） | 需真 `RT_API_KEY` 与 OpenAI 兼容端点 | 用假 LLM 只验链路（`RT_FAKE_LLM=1`）；槽位映射逻辑由 `tests/` 单测覆盖 |
| 联网检索 / 抓网页（`rt/retrieval.py`） | 假 LLM 下不触网、检索走 `off`/假实现 | 用 `tests/test_retrieval.py` 单测覆盖；真检索留人工抽验 |
| `answer` 的 `await_input` 澄清分支 | 假 LLM 恒返回「无疑义」，不触发追问 | 本冒烟只验 `answer` 子命令可跑；追问分支由 `tests/test_bff.py` 覆盖 |

## 已知缺口

- **本次冒烟全绿**：以 `python3 -m pytest -q` 实测为准；`import` / 版本 / `--help` 正常；
  `start` + `status`/`talk`/`interrupt`/`rerun`/`delete` 全部 `ok=true`、退出码 0；`scripts/mcp_smoke.py` 末行 `MCP SMOKE OK`。
- 环境说明（非缺陷）：console script `roundtable-bff` **未在本机 PATH**（本机未 `pip install` 成包；
  `pyproject.toml` 中入口点已注册）。因此本机入口存活用 `python3 bff.py` 替代，装成包后由 pip 提供 `roundtable-bff`。
- 上表「不能真 E2E 的项」为已知离线盲区，非本次失败。

## 提交纪律（硬门槛）

1. **冒烟未全绿不许提交**：跑完上面① ② ③ 全部通过，才允许 `git commit`。
2. **改入口 / 契约 / 数据结构必须 bump version + 打新 tag**：
   下游按 tag 锁版本，**不 bump = 下游静默拿旧版**。凡触及
   console script / 子命令集合 / JSON 契约（`{"ok","send","next","meta"}`）/ 环节文件或 `state.json` 结构，
   必须改 `pyproject.toml` 的 `version` 并打对应新 tag（如 `v0.1.1`），与旧 `v0.1.0` 保持版本号一致可追溯。
3. **运行态与密钥不入库**：`.env`、`config.yaml`、`sessions/` 等运行态已被 `.gitignore` 覆盖；
   任何情况下不得把 API key / token / 私钥提交进仓库。
4. 提交前 `git status --short` 核对，只 `git add` 本次自己的文件。
