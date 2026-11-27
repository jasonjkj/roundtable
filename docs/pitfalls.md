# 踩坑台账（append-only）

> 规则：踩到就记，一条一段，写「现象 → 根因 → 规避」。只增不删；过时的写「已失效」并给替代。

## 2026-11-10 搜索引擎在部分网络环境返回无关热榜，污染资料池

- **现象**：`structlog stdlib logging` 走百度返回南京人事考试网、KOOK 语音；走必应返回 bilibili、
  北冥坞（豆瓣/知乎热榜内容），`python.org` 直连还 `ConnectError`；DuckDuckGo 超时。
  两种引擎都 200，但召回与 query 无关。
- **根因**：网络出口对搜索引擎结果做了劣化/缓存（非解析 bug：同一解析器在别的 query 上结构正常）；
  同时原实现只要「有结果」就进池，等于把热榜垃圾当证据喂给模型。
- **规避**：`pick_engines` 英文 query 改走必应；`is_relevant` 要求结果标题/摘要/URL 与 query
  词元重合过半（≤2 词至少 1 个），全不相关按「（无结果）」处理并写 `retrieval.relevance` 审计。
  判断检索是否真的生效，看 `00-materials.md` 条目是否含 query 词元，不要只看「有 N 条结果」。


## 2026-11-10 模型编造证据 URL 并自标「已核验」

- **现象**：真实会话 `06-rank.md` 证据表引用 `structlog.org/en/stable/stdlib.html` 并标「已核验」，
  实测该 URL **404**；`00-materials.md` 里根本没有 structlog 官网（英文技术 query 走百度返回
  南京人事考试网等垃圾结果），URL 是模型凭先验补的。
- **根因**：prompt 虽要求「只用池内 URL、不可解析降级未核验」，但**引擎不校验**，
  模型自报「已核验」就成立；英文 query 检索质量差又逼模型回退记忆。
- **规避**：`rt.stages.enforce_evidence` 在 rank 落盘前做确定性门禁——资料池/信息包之外的 URL，
  其所在证据行的「已核验」强制改为「未核验·非池内」，并追加「引擎证据复核」附录 + 审计。
  改动 prompt 措辞无法根治，判断证据可信度只看附录，不要只看模型自评。


## 2026-11-10 真实检索抽验：搜索可用，抓取受站点可达性影响

- **现象**：`run_retrievals(["Python 3.13 release notes"])` 在 `bing` 与 `baidu` 下都返回 1070 字结果；
  `web_fetch("https://example.com/")` 正常（171 字），但 `web_fetch("https://www.python.org/downloads/")`
  抛 `ConnectError`。
- **根因**：搜索适配器与抓取链路本身正常；`python.org` 是当时网络环境不可达（DNS/路由），
  不是 UA/解析问题（对比百度反爬那条）。
- **规避**：抓取失败按既有设计跳过不致命；排查「抓不到」时先用 `example.com` 区分
  「引擎坏了」还是「目标站点不可达」，不要直接改解析器。`baidu` 与 `bing` 返回内容完全一致，
  疑似走了 fallback，百度直达待换网络复验。


## 2026-11-09 会话目录多一个文件导致池化测试误判

- **现象**：往会话目录新增 `00-audit.log` 后，担心 `tests/test_session.py::test_prune_old_ignores_files` 的 `len(os.listdir(sess_dir)) == 11` 失败。
- **根因**：该断言数的是 `sessions/` **根目录**条目（10 个会话目录 + 1 个普通文件），不是单个会话目录内部。
- **规避**：会话内部新增文件不影响池化断言；真正会破坏它的是往 `sessions/` 根目录写文件。

## 2026-11-09 `file_roots` 三处口径漂移

- **现象**：同一配置项在 `rt/config.py`、`config.example.yaml`、`README.md` 三个位置语义不一致（空 = 当前项目根 / 空 = 关闭 / 默认当前项目根）。
- **根因**：`load_config()` 会把空值补成 `[cwd]`，但示例注释按「空 = 关闭」写，README 按「默认当前根」写。
- **规避**：已统一为「空 = 默认当前项目根（cwd）」。改配置语义时必须同时改代码、示例注释、README 三处，并跑 `pytest -q tests/test_config.py`。

## 2026-11-09 收敛中断后下游被静默消费

- **现象**：`converge` 被插话打断后，`rank` / `summary` 仍会拿不完整产物继续跑，产出看似正常的纪要。
- **根因**：编排层没有在 `converge` 后检查 `state.json` 的 `interrupted` 状态。
- **规避**：`rt/pipeline.py` 在 converge 后显式返回「中断未跑下游」，且 rerun 对 `rank/summary` 有前置守卫。改动编排时不要删这两个判断。

## 2026-11-09 检索词把标记吞进去

- **现象**：模型输出 `[RETRIEVE] 关键词` 时，旧正则把 `[RETRIEVE]` 一起当搜索词，检索结果很差。
- **根因**：贪婪匹配直接取整行。
- **规避**：`rt/retrieval.py::parse_retrieve` 先剥标记再取词；新增标记语法必须配 `tests/test_retrieval.py` 的解析用例。

## 2026-11-09 百度对裸 UA 返回反爬页

- **现象**：默认 UA 请求百度搜索拿到验证页，解析零结果。
- **根因**：百度对非浏览器 UA 直接反爬。
- **规避**：`rt/retrieval.py` 的 `_BROWSER_HEADERS` 统一带浏览器 UA；不要把 UA 抽成空默认。

## 2026-11-09 Windows 下 MCP stdio 卡死

- **现象**：Windows 上 `mcp_server.py` 偶发启动即卡死。
- **根因**：Windows 事件循环策略与 stdio 子进程兼容问题。
- **规避**：`mcp_server.py` 顶部设置 `WindowsSelectorEventLoopPolicy`；改动启动段时保留该分支。
