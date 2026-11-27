# DEPENDENCIES.md — 域 → 真源 → 依赖边

> 作用：改任何能力前，先在本表定位「真源在哪、谁在用、改完要回归谁」。
> 新增跨模块 import 必须同步本表，否则视为无主依赖。

## 域与真源

| 域 | 真源文件 | 职责 | 对外入口 |
|---|---|---|---|
| 配置 | `rt/config.py` | `config.yaml` / 简单模式 env 解析、槽位与成员引用、检索策略白名单、模型指针装配期校验 | `load_config` / `resolve_model` / `stage_tier` / `member_ref` |
| 会话 | `rt/session.py` | 会话目录、环节文件、`state.json`、中断旗标、池化修剪、会话 id 规则 | `Session` / `STAGE_ORDER` / `SESSION_ID_RE` |
| 模型 | `rt/llm.py` | OpenAI 兼容调用、SSE 解析、重试与 `LLMError` | `chat` / `make_llm_call` |
| 离线替身 | `rt/fakes.py` | `RT_FAKE_LLM=1` 的假 LLM（离线冒烟，不联网不烧 token） | `fake_chat` |
| 检索 | `rt/retrieval.py` | 搜索引擎适配器、网页抓取白名单、本地文件读取白名单、资料池写入 | `SEARCH_ADAPTERS` / `web_search` / `web_fetch` / `read_file` / `run_*` |
| 资料池 | `rt/materials.py` | `00-materials.md` 追加、去重、摘要、按段落检索 | `MaterialsPool` |
| 引擎 | `rt/engine.py` | 圆桌轮询、终止条件、中断异常、消息模型 | `MiniGroupChat` / `Member` / `Termination` |
| 提示词 | `rt/prompts.py` | 七个环节的提示词模板（唯一来源） | `*_prompt` |
| 匿名 | `rt/anonymous.py` | 方案风暴结果匿名投影（评审前去署名） | `anonymize` |
| 环节 | `rt/stages.py` | context/clarify/brainstorm/merge/converge/rank/summary 七环节实现 | `run_*` / `RERUNNABLE` / `RERUNNERS` |
| 纪要 | `rt/minutes.py` | 确定性纪要 + 交接卡（不调 LLM） | `render_minutes` / `render_handoff_card` |
| 编排 | `rt/pipeline.py` | 会议流程编排、BFF 结果结构、环节重跑分发（查 `RERUNNERS`） | `Result` / `start` / `answer` / `talk` / `rerun` / `merged_info_pack` |
| 展示 | `rt/format.py` | 进度事件 → 人类可读一行；产物首行摘要与耗时格式化 | `format_progress` / `format_progress_compact` / `brief_line` / `elapsed_since` |
| 审计 | `rt/audit.py` | 判定点一行四字段留痕（不记正文） | `write` |
| 入口 | `bff.py` | argparse → 调 pipeline → 输出 JSON / NDJSON | `main` |

## 依赖边（单向，禁止反向）

```
bff.py ──> rt.pipeline ──> rt.stages ──> rt.prompts
  │            │              ├────────> rt.engine
  │            │              ├────────> rt.retrieval ──> rt.audit
  │            │              ├────────> rt.session ──> rt.materials
  │            │              ├────────> rt.config ──> rt.session
  │            │              ├────────> rt.format
  │            │              ├────────> rt.minutes
  │            │              └────────> rt.llm
  │            ├──> rt.format
  │            ├──> rt.config
  │            ├──> rt.session
  │            └──> rt.audit
  ├──> rt.format
  ├──> rt.session
  └──> rt.config

mcp_server.py ──(子进程)──> bff.py
  ├──> rt.format（顶层 import，进度人读化）
  └──> rt.stages（函数内延迟 import，校验可重跑环节）
```

约束：

1. `rt/*` 不得 import `bff` 或 `mcp_server`（反向依赖 = 循环）。
2. `rt/stages.py` → `rt/minutes.py` 为顶层单向导入；`rt/minutes.py` 只依赖 `rt/session.py`，不存在环。
3. `rt/llm.py` 不 import 任何业务模块；假 LLM 在 `rt/fakes.py`，由 `make_llm_call` 按 env 选择。
4. 新增 adapter 只改 `rt/retrieval.py` 的 `SEARCH_ADAPTERS`，不得改调用方分支。

## 外部依赖与消费方

| 依赖 | pin | 说明 |
|---|---|---|
| `httpx` | 见 `requirements.txt` | 唯一网络客户端；不引入 SDK |
| `pyyaml` | 见 `requirements.txt` | 读写 `config.yaml` / `input.yaml` / `state.json` 外的 YAML |
| `mcp` | 见 `requirements-mcp.txt` | 仅 MCP server 需要，核心链路不依赖 |
| 下游宿主 | 以 `git+https://…/roundtable@vX.Y.Z` pin 消费 | 接入点在宿主侧；本仓改契约必须 bump tag |
