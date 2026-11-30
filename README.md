# Roundtable —— 多 agent 对抗性 review 引擎

把一个纠结的决策题交给多名 AI 成员，经「上下文整理 → 澄清 → 方案风暴 → 评审归并 → 收敛风暴 → 推荐排序 → 纪要」七环节对抗打磨，产出经过充分质证的结论与纪要。**只讨论、只评审，不执行**——全部产出都是文本，零副作用。

> 本 README 是自包含参考：新接手的 AI / 人**只读本文件 + 跑一遍「八、测试」**即可完成
> 「用法 / 接入宿主 / 同步发版」三类工作，无需先读源码。包里另有面向 agent 宿主的
> `SKILL.md`（触发判据），本文件是权威的技术参考。

### 实验结论（请先读）

**本仓是实验项目。** 两轮对照实测后的产品结论：

1. **圆桌七环节 vs 单次直答**（2026-11，闭卷 + 三槽同一模型）：胜率 **0/10**，调用/耗时约十余倍 → **作产品无独立价值**（工程保留）。详见 `docs/evaluation-2026-11.md`。
2. **DSH 单 agent vs Agent Teams**（2026-11-30，迷你工程题）：Teams 能做完且有分工，但墙钟约 **4～14×**、返工未更少，硬门槛 **0/3** → **不跟进 Teams 产品化；单 agent 够用**。详见 `docs/evaluation-2026-11-30-dsh-solo-vs-teams.md`。继续实验：`eval/dsh-solo-vs-teams/`（`adapter.py`）。

与业内通识一致：单 agent 已够强、任务偏简单/串行时，加多角色往往只加成本。难且真并行、异构信息场景未覆盖，不在本结论内。

**继续跑 DSH 对照（安装三步）：** 完整说明见 `eval/dsh-solo-vs-teams/README.md`。

```bash
cd eval/dsh-solo-vs-teams/runtime
npm install --registry=https://registry.npmmirror.com   # 官方源可能缺依赖；需 Node ≥26（adapter 默认 npx node@26）
export QF_GENERATOR_KEY=...                             # 或 ARK_AGENTPLAN_API_KEY；勿写入 yaml
cd ../../..                                             # 回到仓库根
python3 eval/dsh-solo-vs-teams/scripts/run_case.py T01 solo   # 或 T01 teams
```

---

## 一、定位

### 它解决什么

**没有唯一正确答案的决策题**，单模型容易「顺着说」。圆桌让多名成员**先各自独立**提方案、
再**匿名盲评**归并、再**围桌对抗**收敛、最后**显式评分**排序——把分歧摆到台面上质证，
而不是被一次生成悄悄抹平。适合：

- 多方案强权衡（选型 / 架构 / 策略 / 迁移 / 采购）；
- 判断标准互相冲突、目标模糊需要澄清；
- 不可逆或影响面大的改动。

不适合：目标清晰的简单选择、只要快速结论、已有权威定论的事实问答。

### 在宿主里的角色

圆桌是宿主 agent 的**子程序**（一个 BFF：Backend-For-Frontend 适配层），不是流程替代。

- **只讨论、不执行**：引擎没有任何执行工具，不跑代码、不改外部系统状态，输入文本、输出文本。
- **发起权在用户**：宿主 agent 判定「此题该开圆桌」时可**建议**一句，但不擅自开。
- **结论是输入不是批准**：圆桌产出的纪要只是决策输入，**不能替代用户批准门**，
  也不触发任何实现动作（`SKILL.md` 里的 HARD-GATE 语义）。

> 工作流设计参考了 [superpowers](https://github.com/obra/superpowers) 的思路（brainstorming 单 agent 对话式设计）；圆桌为它补上「多方对抗评审」的第二意见席，二者可衔接使用（见 `SKILL.md`）。

---

## 二、安装 / 依赖消费

依赖极少：Python ≥ 3.10 + `httpx` + `pyyaml`，模型用**任意 OpenAI 兼容接口**
（DeepSeek / 通义 / OpenAI / one-api 等）。macOS / Linux / Windows 均支持
（下文命令用 `python3`，Windows 上换成 `python`）。

### 作为依赖安装（生产路径）

下游项目在自己的 `requirements.txt` 里用 **git tag 锁版本**消费本包：

```
roundtable @ git+https://github.com/jasonjkj/roundtable.git@v0.3.5
```

```bash
# 下游 venv 内安装/升级（升级 = 改 pin 的 tag 后重装）
pip install -r requirements.txt
```

安装后提供 console 脚本 `roundtable-bff`（`pyproject.toml` → `roundtable-bff = bff:main`）。

### 本地开发（在克隆目录里跑）

```bash
pip install -r requirements.txt        # 运行时：httpx、pyyaml
pip install -e .                        # 开发模式安装（注册 roundtable-bff 入口）
pip install -r requirements-dev.txt     # 测试：pytest、pytest-asyncio
pip install -r requirements-mcp.txt     # 仅当要跑 MCP server（mcp 1.x）
```

`pip install -e .` 之后 `roundtable-bff` 即在 PATH；仓库内直跑时 `python3 bff.py`
是完全等价的入口（见「三、用法 / CLI」）。

---

## 三、用法 / CLI

### 5 分钟上手

```bash
pip install -r requirements.txt    # 就两个包：httpx、pyyaml

# 填 3 个变量（简单模式：三个槽位共用同一模型，无需 config.yaml）
cp .env.example .env               # RT_BASE_URL / RT_API_KEY / RT_MODEL

# 第 1 步：先收集材料（关键）——引擎只思考、不搜集，开会前把该查的事实备成文本文件
#   格式：## 材料N：<来源> + 原文摘录（完整示例见下方「完整示例」）

# 第 2 步：开会（--criteria / --constraints / --info-pack 均可省略）
python3 bff.py start --topic "要评审的议题" --goal "想得到什么结论" \
  --criteria "判断标准" --info-pack materials.md
```

> `--info-pack` 不是可选项而是质量前提：不喂材料，多名成员只能在信息真空中空辩，产物质证的是幻觉。省略 `--criteria` 时引擎会在澄清环节追问。

**三个模型槽位**（想换模型时才需要，单模型用户不用管）：每个槽填一个模型，不填就继承
`RT_BASE_URL` / `RT_API_KEY` / `RT_MODEL` 那三个变量。

| 槽位 | 负责环节 | 在 `config.example.yaml` 的位置 |
|---|---|---|
| `discuss` | 澄清、方案风暴、成员池 | `tiers.discuss` / `members.member_tier` |
| `review` | 收敛评审、推荐排序 | `tiers.review` |
| `write` | 上下文整理、评审归并、抓取摘要 | `tiers.write` |

`start` 边跑边输出 NDJSON 进度行，**最后一行才是结果 JSON**（含 `next` 状态与 `meta.session_id` 会话 id）。跑完读会议纪要 `sessions/<会话id>/07-summary.md`；有疑义时返回 `await_input` 与问题清单，用 `answer` 答复后续跑：

```bash
python3 bff.py answer --session <会话id> --text "答复1；答复2"
```

**选档**（可选）：`.env` 里加 `RT_EFFORT=low`（快速档，约 5 分钟）或 `high`（深度档，默认，分歧型题 7~9 分钟）。不确定就用默认。

**离线试跑（不烧 token）**：命令前加 `RT_FAKE_LLM=1`（如 `RT_FAKE_LLM=1 python3 bff.py ...`），用内置假 LLM 走通整条链路，适合先验证环境、不看效果。

### 两个入口，一份逻辑

| 入口 | 命令 | 适用 |
|---|---|---|
| console script | `roundtable-bff <子命令>` | pip 安装后的正式入口（宿主 / 部署） |
| 仓库直跑 | `python3 bff.py <子命令>` | 未安装成包时等价入口（零配置，配置/状态落脚本目录） |
| MCP server | `python3 mcp_server.py` | 给任意 MCP 客户端（stdio） |

三者内部是同一套子命令与同一套 JSON 契约。

### 方式一：MCP server（给任意 MCP 客户端用）

```bash
pip install -r requirements.txt -r requirements-mcp.txt   # 追加 mcp 包
```

客户端配置（`mcp.json`）——先取本包安装目录：

```bash
python3 -c "import bff, os; print(os.path.dirname(bff.__file__))"
```

macOS / Linux：

```json
{
  "mcpServers": {
    "roundtable": {
      "command": "python3",
      "args": ["<上一步打印的目录>/mcp_server.py"]
    }
  }
}
```

Windows：把 `"command"` 换成 `"python"`。

暴露 7 个工具：`roundtable_start / answer / talk / rerun / status / interrupt / delete`，与下方子命令一一对应。模型密钥仍走引擎目录（或 `RT_HOME`）的 `.env`，客户端无需关心。

> 注意：`start`/`answer` 是长任务（数分钟），客户端工具调用超时建议放宽到 15 分钟以上。

### 方式二：SKILL（给 agent 宿主用）

把本目录整体作为技能包装进 agent 宿主（Claude Code 的 `~/.claude/skills/`、任何读取 `SKILL.md` 的宿主），agent 即可在「要不要开圆桌评审」时自主触发。触发判据、会前收集材料的硬性要求、选档判据、与 superpowers brainstorming 的衔接规则，全部写在 `SKILL.md` 里——宿主无技能机制时，把 `SKILL.md` 的路径写进项目指令（如 `AGENTS.md`）即可。

### 子命令速查

所有子命令通用 `--config <路径>`（默认 `RT_HOME/config.yaml`；文件不存在则回退到 `.env` 简单模式）。
**`--config` 挂在子命令上，必须写在子命令之后**（`bff.py status --session X --config Y` 合法；
`bff.py --config Y status …` 会被主命令拒绝，退出码 2）。

| 命令 | 必需参数 | 可选参数 | 用途 | `next` |
|---|---|---|---|---|
| `start` | `--topic` `--goal` | `--constraints` `--criteria` `--info-pack` | 新建会话，跑上下文整理与澄清；无疑义直通到底，有疑义停下等答复 | `done` / `await_input` |
| `answer` | `--session` `--text` | | 逐问答复澄清问题（`；`分隔多条），答复随信息包进入后续环节 | `done` / `await_input` |
| `talk` | `--session` `--text` | | 插话：发言落盘留痕，并提示置中断与重跑用法 | `await_input` |
| `rerun` | `--session` `--stage` | | 重跑指定环节；下游标失效但不自动刷新 | `await_input` / `error` |
| `status` | `--session` | | 查看七环节状态（pending / done / invalidated / interrupted） | `done` |
| `interrupt` | `--session` | | 置中断标志，下一轮调度前生效 | `await_input` |
| `delete` | `--session` | | 删除会话记录 | `done` / `error` |

`--stage` 的**解析器 choices** 是七环节全集 `context/clarify/brainstorm/merge/converge/rank/summary`；
但 `context`/`clarify` 属会话创建期，`rerun` 运行时会拒绝它们（返回 `error`，提示新建会话）。

所有子命令统一输出 JSON 契约：`{"ok": bool, "send": str|list|None, "next": str, "meta": {...}}`（`next` = `done` / `await_input` / `error`），方便程序化接入。长任务（`start`/`answer`）会先输出若干 NDJSON 进度行，**末行才是结果 JSON**。

### 完整示例：从议题到纪要

```bash
# 1) 备材料（## 材料N：<来源> + 摘录）
printf '%s\n' '## 材料1：官方文档' '要点摘录……' > materials.md
# 2) 开会：无疑义会直接跑完；有疑义停在 await_input 并给出问题清单
python3 bff.py start --topic "自研 vs 采购 OCR" --goal "给出推荐并说明取舍" \
  --criteria "成本/维护/精度" --info-pack materials.md
# 3) 若上一步 next=await_input，答复后继续跑
python3 bff.py answer --session 20261010-120000-ab12 --text "预算上限 20 万；半年内上线"
# 4) 读纪要（会话 id 也在 start/answer 返回的 meta.session_id 里）
cat sessions/20261010-120000-ab12/07-summary.md
```

---

## 四、API / 模块参考

### 4.1 bff 编排 API（对外唯一入口）

`bff.py` 是宿主接入层：解析子命令 → 组装 `rt` 环节 → 输出统一契约。
可程序化复用的公开函数：

```python
_home() -> str                      # 配置与状态根：RT_HOME 优先，缺省回退脚本所在目录
merged_info_pack(sess) -> str       # context + clarify 合并成信息包（clarify 空则不拼）
format_progress(ev: dict) -> str    # 进度事件 → 一行人类可读中文（展示层）
main() -> None                      # console script 入口（pyproject: bff:main）
cmd_start(args) -> None             # 各子命令处理函数（async，argparse Namespace 入参）
cmd_answer(args) -> None
cmd_talk(args) -> None
cmd_rerun(args) -> None
cmd_status(args) -> None
cmd_interrupt(args) -> None
cmd_delete(args) -> None
```

内部约定：`_out(ok, send, next_, **meta)` 打印结果契约；`_progress(ev)` 打印 NDJSON 进度行；
`RT_FAKE_LLM=1` 时 `_llm_call()` 返回内置假 LLM（离线冒烟用）。

### 4.2 JSON 契约与输出形态

- **结果契约**（末行）：`{"ok": bool, "send": str|list|None, "next": str, "meta": {...}}`。
  - `next`：`done`（跑完）/ `await_input`（等答复或插话）/ `error`（失败）。
  - `meta.session_id`：会话 id（形如 `20261010-120000-ab12`）。
  - `done` 时 `send` 是纪要全文 + 尾部会话清理提示（含 `delete --session <id>`）。
  - `await_input`（澄清）时 `send` 是问题清单（list[str]）。
  - `status` 时 `send` 是 `{环节: 状态}` 七项字典。
- **进度流**（结果行之前）：每行 `{"progress": {...}}`，字段含 `stage` / `status`
  （`start` / `llm` / `retrieving` / `member_done` / `done`）/ `speaker` / `brief` /
  `elapsed` / `index` / `total` / `round` / `kind` / `count`。宿主可实时展示。

### 4.3 会话目录结构

会话根 = `RT_HOME/sessions/<会话id>/`（缺省 `RT_HOME` = 脚本目录）：

| 文件 | 内容 |
|---|---|
| `state.json` | `{"stages": {环节: {"status", "updated_at"}}, "interrupt": bool}` |
| `input.yaml` | `topic` / `goal` / `constraints` / `criteria` / `answers` |
| `00-materials.md` | 共享资料池（检索/抓取/读文件结果，同源去重，可审计） |
| `00-audit.log` | 判定点审计（中断/检索降级/LLM 重试，一行四字段 `闸门 \| 快照 \| 结论 \| 原因`，不记正文） |
| `01-context.md` … `07-summary.md` | 七环节留痕（顺序见 `STAGE_ORDER`） |
| `talk-log.md` | 插话留痕（`talk` 时追加） |

环节状态：`pending` / `done` / `invalidated`（上游重跑后标失效）/ `interrupted`（收敛被插话打断）。

### 4.4 `rt` 包模块参考

`rt/` 是引擎核心包（`pyproject.toml` 的 `packages = ["rt"]`）。以下真实签名与源码逐字一致，
由 `tests/test_public_api.py` 钉住（签名漂移即测试失败）。

**`rt.config` —— 配置解析、校验、三槽模型分发**

```python
class ConfigError(Exception): ...
RETRIEVAL_POLICIES = ("off", "ondemand", "aggressive")

load_config(path: str) -> dict          # 有文件走文件；无文件走 .env 简单模式；缺项抛 ConfigError
apply_effort(cfg: dict) -> None          # effort 预设覆盖收敛轮数 + 检索档位
load_env_file(path: str) -> None         # 载入 .env 到 os.environ（已存在不覆盖）
resolve_model(cfg: dict, tier: str, index: int = 0) -> dict   # 槽位池按序循环取 {model,base_url,api_key}
stage_tier(cfg: dict, stage: str) -> str                       # 环节 → 槽位名
member_ref(cfg: dict, member_index: int) -> dict               # 成员序号 → 模型引用
```

三个槽位 `discuss`（讨论）/ `review`（审核）/ `write`（写作）是**语义别名**（不绑定模型强弱），
模型由使用者自己填；成员槽（`members.member_tier`）池 1~4 个，按序取、不足循环。
key 只走环境变量，绝不写进配置文件。

**`rt.session` —— 会话目录（环节拆文件 / 级联失效 / 中断标志）**

```python
STAGE_ORDER = ["context", "clarify", "brainstorm", "merge", "converge", "rank", "summary"]

class Session:
    open_session(root: str, session_id: str | None = None, max_retain: int = 0) -> "Session"  # classmethod
    prune_old(self, max_retain: int) -> list[str]     # 会话池化，删最旧，返回被删 id
    save_input(self, topic: str, goal: str, constraints: list, criteria: str | None) -> None
    read_input(self) -> dict
    stage_path(self, stage: str) -> str               # 环节文件绝对路径（01-context.md …）
    read_stage(self, stage: str) -> str               # 无文件返回 ""
    save_stage(self, stage: str, text: str) -> str     # 写盘 + 标 done；重跑时级联失效下游
    mark_stage(self, stage: str, status: str) -> None
    pending_stages(self) -> list[str]
    request_interrupt(self) -> None / clear_interrupt(self) -> None
    materials_pool(self)                              # 会话级共享资料池（惰性单例）
```

**`rt.engine` —— 迷你 GroupChat 循环（轮流发言 + 条件收敛 + 轮级中断）**

```python
@dataclass class Message: speaker: str; content: str
@dataclass class Member: name: str; speak: Callable[[list[Message]], Awaitable[str]]
@dataclass class Termination: stop_marker: str = "【已收敛】"; max_rounds_per_member: int = 3
class Interrupted(Exception): ...
class MiniGroupChat:
    __init__(self, members: list[Member], termination: Termination | None = None,
             interrupt_check: Callable[[], bool] | None = None,
             on_message: Callable[[Message], None] | None = None)
    run(self, opening: str) -> list[Message]
```

**`rt.llm` —— OpenAI 兼容异步客户端（httpx，零 SDK）**

```python
class LLMError(Exception): ...
chat(ref: dict, messages: list[dict], temperature: float = 0.7, seed: int | None = None,
     timeout: float = 180.0, max_retries: int = 2, _transport=None,
     _retry_delay: float = 1.0) -> str
```

非 2xx / 网络超时 → 重试 `max_retries` 次，全失败抛 `LLMError`；兼容整体 JSON 与 SSE 流式两种响应。

**`rt.materials` —— 共享资料池（去重 + 落盘审计 + 渐进式下钻）**

```python
class MaterialsPool:
    FILE_NAME = "00-materials.md"
    __init__(self, session_dir: str)
    has(self, key: str) -> bool
    add(self, key: str, kind: str, source: str, content: str,
        summary: str | None = None, preview_chars: int = 200) -> None   # 去重：已存在跳过
    get_preview(self, key: str, limit: int = 200) -> str
    get_content(self, key: str, limit: int | None = None) -> str
    get_summary(self, key: str) -> str
    find_section(self, key: str, query: str, limit: int = 3000) -> str  # 按关注词定位 ± 上下文
    summary(self, max_entries: int = 20, preview_chars: int = 150) -> str
```

内存键 = `f"{kind}:{source}"`，`kind ∈ fetch / retrieve / readfile`。

**`rt.anonymous` —— 匿名投影（去署名 + 去侧重标签 + 顺序随机）**

```python
anonymize(proposals: list[dict], seed: int | None = None) -> list[dict]
```

**`rt.minutes` —— 会议纪要（五段式）+ 交接卡（五要素），确定性装配，不调 LLM**

```python
render_minutes(sess: Session) -> str
render_handoff_card(sess: Session) -> str
```

**`rt.retrieval` —— 只读检索（物理上无写能力）**

```python
class RetrievalError(Exception): ...
SEARCH_ADAPTERS = {"baidu": ..., "bing": ..., "google": ..., "duckduckgo": ..., "tavily": ...}
#               = dict：引擎名 → 适配器协程（键集见 tests/test_public_api.py）

parse_retrieve(text: str) -> list[str]
parse_fetch(text: str) -> list[str]
parse_fetch_queries(text: str) -> list[tuple[str, str]]   # [FETCH] <URL> <关注词> → (url, focus)
parse_readfile(text: str) -> list[str]

web_search(query: str, engine: str, cfg: dict, _transport=None) -> list[dict]
web_fetch(url: str, cfg: dict, _transport=None) -> str     # 逐跳校验重定向 + 白名单 + 字节上限
read_file(path: str, cfg: dict) -> str                     # file_roots 白名单 + 密钥路径拦截
run_retrievals(keywords: list[str], cfg: dict, _transport=None, pool=None) -> str
run_fetch(urls: list, cfg: dict, _transport=None, pool=None, summarize=None) -> str
run_readfiles(paths: list[str], cfg: dict, pool=None) -> str
```

成员用 `[RETRIEVE] 关键词` / `[FETCH] <URL>` / `[READFILE] <路径>` 表达检索意图，引擎代执行后回贴摘要；
`_transport` 仅测试注入（单测桩网络）。

**`rt.stages` —— 7 环节编排**

```python
speak_with_retrieval(messages: list[dict], ref: dict, cfg: dict, llm_call, max_loops: int = 3,
                     pool=None, progress=None, stage: str = "", speaker: str = "") -> str
run_context(sess: Session, cfg: dict, info_pack: str, llm_call, progress=None) -> str
run_clarify(sess: Session, cfg: dict, llm_call, progress=None) -> list[str]   # 无疑义返回 []
run_brainstorm(sess: Session, cfg: dict, llm_call, info_pack: str, progress=None) -> str
run_merge(sess: Session, cfg: dict, llm_call, progress=None) -> str
run_converge(sess: Session, cfg: dict, llm_call, progress=None) -> str
run_rank(sess: Session, cfg: dict, llm_call, progress=None) -> str
run_summary(sess: Session, cfg: dict, minutes_out: str | None = None) -> str
```

方案风暴并行独立（`asyncio.gather`，成员互不可见）；评审归并吃匿名投影；收敛风暴围桌互见（`MiniGroupChat`）。

**`rt.prompts` —— 7 环节 prompt 文案**

```python
clarify_prompt(info_pack: str, topic: str, goal: str, criteria: str | None) -> str
brainstorm_member_prompt(info_pack, topic, goal, constraints, criteria, perspective,
                         proposals_min, proposals_max) -> str
merge_prompt(goal, criteria, anonymous_block, final_candidates) -> str
converge_member_prompt(candidates_block, discarded_block) -> str
converge_reviewer_prompt(goal) -> str
rank_prompt(goal, criteria, candidates_block) -> str
```

### 4.5 扩展：新增搜索引擎适配器

联网检索默认走必应免费站（无需 key）；配置 `TAVILY_API_KEY` 后自动改以 Tavily 优先，免费站只作兜底。
查询为英文而配置引擎是百度时，引擎自动改走必应（百度英文召回差，会把技术词搜成无关中文页），并写一条 `retrieval.route` 审计。
结果还要过相关性过滤：标题/摘要/URL 与 query 词元重合不过半的直接丢弃，全不相关按「（无结果）」处理（`retrieval.relevance` 审计），避免热榜垃圾进池冒充证据。
每条关键词最多回贴 `reply_max_results`（默认 5）条、同 URL 去重，无结果不入池；定向站点直接写引擎语法 `site:github.com xxx`。
默认只收技术信源，名单不在 yaml 里，而在独立文件 `sites.txt`（一行一个域名，# 注释，`config.yaml` 的 `search_domains_file` 指定路径，默认相对于配置文件所在目录）；
加站点就加一行（如 `csdn.net`），删一行即不再采信该站；文件为空或改名 `""` 则不读文件，回落到内联 `search_domains`，两者都没有 = 不限站点。
域名不在名单的结果直接丢弃（`retrieval.whitelist` 审计）。
加新引擎 = 一个适配器函数 + 注册一行，约 20 行：

- 在 `rt/retrieval.py` 写一个 `async def _my_search(query, cfg, _transport=None) -> list[dict]`，返回 `[{"title", "url", "snippet"}, ...]`；key 一律走环境变量，未配置就抛 `RetrievalError`（与 `_tavily_search` 同款门控，无 key 自动禁用、不拖累主流程）。
- 在 `SEARCH_ADAPTERS` 字典加一行 `"myengine": _my_search`。
- `config.yaml` 里 `retrieval.search_engine: myengine` 即可启用，`search_engine_fallback` 指定主引擎失败时的降级。

既有引擎（`bing`/`baidu`/`google`/`duckduckgo`/`tavily`）都按此模式注册，可参照 `_tavily_search`（带 key 门控）或 `_bing_search`（免费无 key）写。

---

## 五、接入宿主（通用）

本包可被任意 agent 宿主接入（MCP 客户端 / 技能目录挂载 / 直接调 CLI 均可）。三处接线：

| 接线点 | 位置 | 内容 |
|---|---|---|
| 依赖 pin | 宿主 `requirements.txt` | `roundtable @ git+https://github.com/jasonjkj/roundtable.git@v0.3.5` |
| 数据根 | 运行环境 | `RT_HOME=<宿主数据目录>`（装载 `.env` / `config.yaml` / `sessions/`） |
| 触发说明 | 宿主技能目录 / 项目指令 | 把本目录当技能挂载，或把 `SKILL.md` 的触发描述抄进宿主项目指令；入口 `RT_HOME=<数据目录> roundtable-bff <子命令>` |

要点：

- 数据目录**只是纯数据**（`.env` / `config.yaml` / `sessions/`），**不含代码**；
  引擎代码随 pip 包装在 venv 的 `site-packages`。
- `RT_HOME` 把配置与状态从脚本目录**重定向**到数据目录（见 `_home()` 与「七、env 与配置」）。
- 触发判据写在 `SKILL.md` 的 `description` 字段；宿主不同则挂载方式不同，判据本身不变。

---

## 六、同步 / 版本

宿主按 **git tag** 锁版本：**不 bump + 打新 tag，宿主静默拿旧版**。

### 何时必须 bump

凡触及以下任一，就必须改 `pyproject.toml` 的 `version` 并打对应新 tag（与旧 tag 版本号一致可追溯）：

- console script / 子命令集合；
- JSON 契约 `{"ok","send","next","meta"}`；
- 环节文件或 `state.json` 结构。

（纯文档 / 纯测试改动**不 bump、不打 tag**。）

### 发版步骤

```bash
# 1) 本仓：改动 + 自测全绿（见「八、测试」），bump 版本
#    编辑 pyproject.toml: version = "X.Y.Z"
git commit -am "release: vX.Y.Z（<主题>）"
git tag vX.Y.Z
# 2) 推送提交与 tag
git push origin main
git push origin vX.Y.Z
```

---

## 七、env 与配置

### 环境变量表

| 变量 | 作用 | 缺省 / 门控 |
|---|---|---|
| `RT_HOME` | 配置与状态根（`.env` / `config.yaml` / `sessions/`） | 缺省 = `bff.py` 所在目录（仓库直跑 / skill 目录零配置） |
| `RT_BASE_URL` | 简单模式 base url（OpenAI 兼容） | 无；简单模式三项缺一即 `ConfigError` |
| `RT_API_KEY` | 简单模式 API key | 无 |
| `RT_MODEL` | 简单模式模型名 | 无 |
| `RT_EFFORT` | 思考强度：`low`（快）/ `high`（深） | `high` |
| `RT_FAKE_LLM` | `=1` 走内置假 LLM（离线冒烟，不联网不烧 token） | 未设 |
| `RT_MCP_DEBUG_LOG` | MCP server 调试日志文件路径 | 未设（不写日志） |
| `RT_BASE_URL_DISCUSS` / `RT_API_KEY_DISCUSS` | 分槽模式 讨论槽（不设继承 `RT_BASE_URL`/`RT_API_KEY`） | 同简单模式 |
| `RT_BASE_URL_WRITE` / `RT_API_KEY_WRITE` | 分槽模式 写作槽（同上） | 同简单模式 |
| `RT_BASE_URL_REVIEW` / `RT_API_KEY_REVIEW` | 分槽模式 审核槽（同上） | 同简单模式 |
| `TAVILY_API_KEY` | tavily 检索适配器门控 | 无 key 自动禁用（不占默认链路） |

### `RT_HOME`：配置/状态目录（可选）

默认从 `bff.py` 所在目录找 `.env` / `config.yaml`、并把 `sessions/` 落在同处
（仓库内直跑或整目录当 skill 用时零配置）。

`pip` 安装成包后 `bff.py` 位于 `site-packages`，此时用 `RT_HOME` 指定配置与状态目录：

```bash
export RT_HOME=~/.roundtable        # 放 .env / config.yaml / sessions/ 的地方
roundtable-bff start --topic "…" --goal "…"
```

### 分槽配置（可选，进阶）

想让不同环节用不同模型（评审/收敛用强模型、杂活用便宜模型）时：

```bash
cp config.example.yaml config.yaml   # 文件存在即优先于简单模式
```

配置分三个槽位（`discuss` 讨论/方案风暴、`review` 收敛评审/排序、`write` 上下文/归并/抓取摘要），
你能给每个槽自己填模型；同一端点/密钥时只需保留简单模式那 3 个变量（槽位 env 未设会自动继承）。
各环节槽位映射、成员数、视角、收敛轮数、检索策略等均见 `config.example.yaml` 内注释。key 永远只走环境变量，
不写进配置文件。`effort` 预设（`low`/`high`）设置时覆盖收敛轮数与检索档位，不设则用原始旋钮。

---

## 八、测试

依赖：`pip install -r requirements-dev.txt`（MCP 冒烟再补 `pip install -r requirements-mcp.txt`）。
**绝不**用真实数据目录——一律用 `/tmp` 临时目录作 `RT_HOME`。
一条命令跑完下面全部门禁：`bash scripts/ops/smoke.sh`（非零即红；`hooks/pre-commit` 调用它）。

```bash
# ① 单测全绿（含公开 API 签名、CLI 契约、接线契约、RT_HOME 解析）
python3 -m pytest -q                    # 期望：以本条命令实测为准（退出码 0、无 failed/error）

# ② 入口存活
python3 -c "import bff, rt; print('import OK')"
RT_HOME=/tmp/rt_smoke python3 bff.py --help      # 期望：usage 列出 7 个子命令，退出码 0

# ③ E2E 冒烟（脱离宿主独立跑，纯离线假 LLM）
rm -rf /tmp/rt_smoke && mkdir -p /tmp/rt_smoke
export RT_FAKE_LLM=1 RT_HOME=/tmp/rt_smoke \
       RT_BASE_URL=http://fake RT_API_KEY=fake RT_MODEL=fake
python3 bff.py start --topic "冒烟议题：选 A 还是 B" --goal "验证链路" --criteria "跑通即可"
#   期望：末行结果 JSON {"ok": true, "next": "done", "meta": {"session_id": "..."}}
SID=$(ls /tmp/rt_smoke/sessions | head -1)
python3 bff.py status --session "$SID"           # 期望：ok=true，send 七环节多为 done
python3 bff.py delete --session "$SID"           # 期望：ok=true

# ④ MCP 链路冒烟
RT_HOME=/tmp/rt_smoke python3 scripts/mcp_smoke.py   # 期望：末行 "MCP SMOKE OK"
```

测试面覆盖（确定、离线、桩网络）：

- **`tests/test_public_api.py`** —— 用 `inspect.signature` 钉住 README「API / 模块参考」
  声明的每个公开签名与常量取值；文档漂移即失败。
- **`tests/test_cli_contract.py`** —— 用 `argparse` 真实行为钉住子命令契约：7 个子命令、
  各自参数、缺必需参退出 2、`--config` 位置、`rerun --stage` choices。
- **`tests/test_wiring_contract.py`** —— 钉住打包与接线：`pyproject.toml` 的 console script
  `roundtable-bff = bff:main`、发布物含 `bff` + `rt`、MCP 7 工具与子命令一一对应。
- **`tests/test_home.py`** —— `RT_HOME` 解析：缺省回退脚本目录 / 跟随 / 展开 `~` / 重定向
  sessions / `RT_HOME/.env` 被载入 / `RT_HOME/config.yaml` 作缺省配置。
- 其余按模块：`test_config` / `test_session` / `test_engine` / `test_llm` / `test_materials` /
  `test_minutes` / `test_anonymous` / `test_prompts` / `test_retrieval` / `test_stages` /
  `test_bff` / `test_e2e` / `test_mcp_progress`。

对照实测见文首「实验结论」与 `docs/evaluation-2026-11.md`、`docs/evaluation-2026-11-30-dsh-solo-vs-teams.md`。

---

## 九、边界 / 已知缺口

### 效果实测与适用边界

本项目是**实验仓**（见文首「实验结论」）。两轮对照都未证明多角色流程相对「问一次 / 单 agent」有性价比收益：

- 2026-11 圆桌 vs 直答：闭卷 + 同源，胜率 0/10，代价约十余倍调用/耗时 → `docs/evaluation-2026-11.md`
- 2026-11-30 DSH solo vs Teams：迷你工程题，Teams 0/3 硬门槛，墙钟约 4～14× → `docs/evaluation-2026-11-30-dsh-solo-vs-teams.md`

与业内通识一致：单 agent 已够强、任务偏简单/串行时，多 agent 常更贵。**默认不建议当生产默认路径**；工程与文档保留供复现。一句话：多名成员指向同一模型、或任务本就可单人轻松过时，直接问一次 / 单 agent 即可。

### 边界

- **零执行工具**：不跑代码、不改外部系统状态
- **只读检索**：联网检索仅限读公开网页；本地文件读取默认只限当前项目根
  （`file_roots` 白名单 + 密钥类路径 `.env`/`.git`/`*.pem` 等强制拦截）
- **纯文本进出**：输入是文本议题（与可选材料），输出是文本纪要

### 已知缺口 / 离线盲区

| 项 | 说明 |
|---|---|
| 真实模型调用、多槽路由 | 离线 E2E 用假 LLM 只验链路；槽位映射逻辑由 `tests/test_config.py` 单测覆盖 |
| 联网检索 / 抓网页 | 假 LLM 下不触网；由 `tests/test_retrieval.py` 单测（桩 `_transport`）覆盖，真检索留人工抽验 |
| `answer` 的 `await_input` 澄清分支 | 假 LLM 恒返回「无疑义」，不触发追问；追问分支由 `tests/test_bff.py` 覆盖 |
| console script 未安装 | 本机未 `pip install` 时 `roundtable-bff` 不在 PATH，用 `python3 bff.py` 替代；装成包后由 pip 提供 |

---

## 附录

### 平台兼容性

macOS / Linux / Windows 全平台支持，代码内已处理的差异（用户无需关心）：

- 子进程一律走 `sys.executable`，不依赖 `python`/`python3` 命令名差异
- 文件读写显式 UTF-8；MCP 模式给子进程注入 `PYTHONIOENCODING=utf-8`，Windows 中文管道不丢字
- Windows 上 MCP stdio 管道句柄继承会让子进程卡死——已在 MCP server 内用 `stdin=DEVNULL` 规避
- 唯一要注意：Windows 命令行里用 `python`（无 `python3`），macOS / Linux 用 `python3`

### 目录结构

| 路径 | 说明 |
|---|---|
| `bff.py` | 统一入口（CLI / 程序化接入） |
| `mcp_server.py` | MCP server（stdio） |
| `rt/` | 引擎核心包（config/session/engine/llm/materials/minutes/anonymous/retrieval/stages/prompts + pipeline/format/fakes/audit） |
| `tests/` | pytest 测试（确定、离线） |
| `scripts/mcp_smoke.py` | MCP 冒烟脚本（假 LLM，不烧 token） |
| `scripts/ops/smoke.sh` | 统一门禁：pytest + 入口存活 + E2E + MCP，一条命令非零即红 |
| `hooks/pre-commit` | 提交前调用 `scripts/ops/smoke.sh`（需手动装到 `.git/hooks/`） |
| `SKILL.md` | 技能包触发说明（方式二） |
| `config.example.yaml` | 分槽配置模板（可选） |
| `.env.example` | 环境变量模板（简单模式在前） |
| `requirements.txt` | 核心依赖（httpx / pyyaml） |
| `requirements-mcp.txt` | MCP 依赖（mcp 1.x） |
| `requirements-dev.txt` | 开发依赖（pytest / pytest-asyncio） |
| `AGENTS.md` | 本仓自测/提交规约（改动前先读） |
| `docs/DEPENDENCIES.md` | 域 → 真源 → 依赖边登记表 |
| `docs/pitfalls.md` | 踩坑记录（append-only） |
| `docs/evaluation-2026-11.md` | 圆桌 vs 单次直答对照实测 |
| `docs/evaluation-2026-11-30-dsh-solo-vs-teams.md` | DSH solo vs Teams 对照实测 |
| `eval/dsh-solo-vs-teams/` | 继续实验：DSH 适配器 + 冻结题 + runtime 配置 |

### 致谢与许可

- 工作流设计参考 [superpowers](https://github.com/obra/superpowers)（obra 的 agent 工作流技能集），致谢。
- MIT License，见 `LICENSE`。

### 版本历史

| 版本 | 一句话 |
|---|---|
| v0.1.0 | 初版：七环节圆桌（上下文→澄清→方案风暴→归并→收敛→排序→纪要）、CLI 与 JSON 契约 |
| v0.2.0 | 判定点审计、会话 id 校验与 `../` 路径穿越封堵、LLM 重试脱敏 |
| v0.2.1 | 架构复验整改：审计四字段、展示归位、配置单一真源 + fail-closed、Windows 事件循环兼容 |
| v0.3.0 | 配置改三语义槽位（讨论 / 审核 / 写作），单模型仍只需 3 个环境变量 |
| v0.3.1 | 证据门禁：非资料池 URL 不得自标「已核验」，产出附确定性复核附录 |
| v0.3.2 | 检索质量：英文 query 改走必应，结果词元相关性过滤，全不相关按无结果处理 |
| v0.3.3 | 检索可用性：`TAVILY_API_KEY` 存在即优先 Tavily，免费引擎兜底；同 URL 去重 |
| v0.3.4 | 指定站点检索：默认只收技术信源，结果域名硬过滤 |
| v0.3.5 | 站点名单外置到 `sites.txt`，`search_domains_file` 指向该文件 |
