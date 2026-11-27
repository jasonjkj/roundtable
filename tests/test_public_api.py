"""test_public_api.py — 锁定 README「API / 模块参考」声明的公开面。

README 把 `rt` 包与 `bff` 的公开模块/函数/类连同签名写成了参考文档；
本文件把「文档写的签名」与「源码真实签名」钉在一起：签名漂移 = 测试失败，
文档与代码不允许各说各话（一图一测试纪律：文档面也要有可执行回归）。

只做静态内省（inspect），不联网、不写盘、确定可重复。
"""
import importlib
import inspect

import pytest

# (模块, 属性路径, 期望签名) —— 与 README「API / 模块参考」逐字对齐
SIGNATURES = [
    # ---- bff 编排层 ----
    ("bff", "_home", "() -> 'str'"),
    ("bff", "merged_info_pack", "(sess) -> 'str'"),
    ("bff", "format_progress", "(ev: 'dict') -> 'str'"),
    ("bff", "main", "() -> 'None'"),
    ("bff", "cmd_start", "(args) -> 'None'"),
    ("bff", "cmd_rerun", "(args) -> 'None'"),
    ("bff", "cmd_delete", "(args) -> 'None'"),
    # ---- rt.config ----
    ("rt.config", "load_config", "(path: 'str') -> 'dict'"),
    ("rt.config", "apply_effort", "(cfg: 'dict') -> 'None'"),
    ("rt.config", "load_env_file", "(path: 'str') -> 'None'"),
    ("rt.config", "resolve_model", "(cfg: 'dict', tier: 'str', index: 'int' = 0) -> 'dict'"),
    ("rt.config", "stage_tier", "(cfg: 'dict', stage: 'str') -> 'str'"),
    ("rt.config", "member_ref", "(cfg: 'dict', member_index: 'int') -> 'dict'"),
    # ---- rt.session ----
    ("rt.session", "Session.open_session",
     "(root: 'str', session_id: 'str | None' = None, max_retain: 'int' = 0) -> \"'Session'\""),
    ("rt.session", "Session.save_input",
     "(self, topic: 'str', goal: 'str', constraints: 'list', criteria: 'str | None') -> 'None'"),
    ("rt.session", "Session.stage_path", "(self, stage: 'str') -> 'str'"),
    ("rt.session", "Session.read_stage", "(self, stage: 'str') -> 'str'"),
    ("rt.session", "Session.save_stage", "(self, stage: 'str', text: 'str') -> 'str'"),
    ("rt.session", "Session.mark_stage", "(self, stage: 'str', status: 'str') -> 'None'"),
    ("rt.session", "Session.prune_old", "(self, max_retain: 'int') -> 'list[str]'"),
    # ---- rt.engine ----
    ("rt.engine", "MiniGroupChat.__init__",
     "(self, members: 'list[Member]', termination: 'Termination | None' = None, "
     "interrupt_check: 'Callable[[], bool] | None' = None, "
     "on_message: 'Callable[[Message], None] | None' = None)"),
    ("rt.engine", "MiniGroupChat.run", "(self, opening: 'str') -> 'list[Message]'"),
    ("rt.engine", "Termination",
     "(stop_marker: 'str' = '【已收敛】', max_rounds_per_member: 'int' = 3) -> None"),
    # ---- rt.llm ----
    ("rt.llm", "chat",
     "(ref: 'dict', messages: 'list[dict]', temperature: 'float' = 0.7, "
     "seed: 'int | None' = None, timeout: 'float' = 180.0, max_retries: 'int' = 2, "
     "_transport=None, _retry_delay: 'float' = 1.0) -> 'str'"),
    # ---- rt.materials ----
    ("rt.materials", "MaterialsPool.add",
     "(self, key: 'str', kind: 'str', source: 'str', content: 'str', "
     "summary: 'str | None' = None, preview_chars: 'int' = 200) -> 'None'"),
    ("rt.materials", "MaterialsPool.summary",
     "(self, max_entries: 'int' = 20, preview_chars: 'int' = 150) -> 'str'"),
    ("rt.materials", "MaterialsPool.find_section",
     "(self, key: 'str', query: 'str', limit: 'int' = 3000) -> 'str'"),
    # ---- rt.minutes / rt.anonymous ----
    ("rt.minutes", "render_minutes", "(sess: 'Session') -> 'str'"),
    ("rt.minutes", "render_handoff_card", "(sess: 'Session') -> 'str'"),
    ("rt.anonymous", "anonymize", "(proposals: 'list[dict]', seed: 'int | None' = None) -> 'list[dict]'"),
    # ---- rt.retrieval ----
    ("rt.retrieval", "web_search", "(query: 'str', engine: 'str', cfg: 'dict', _transport=None) -> 'list[dict]'"),
    ("rt.retrieval", "web_fetch", "(url: 'str', cfg: 'dict', _transport=None) -> 'str'"),
    ("rt.retrieval", "run_retrievals", "(keywords: 'list[str]', cfg: 'dict', _transport=None, pool=None) -> 'str'"),
    ("rt.retrieval", "run_fetch", "(urls: 'list', cfg: 'dict', _transport=None, pool=None, summarize=None) -> 'str'"),
    ("rt.retrieval", "run_readfiles", "(paths: 'list[str]', cfg: 'dict', pool=None) -> 'str'"),
    ("rt.retrieval", "read_file", "(path: 'str', cfg: 'dict') -> 'str'"),
    ("rt.retrieval", "parse_retrieve", "(text: 'str') -> 'list[str]'"),
    ("rt.retrieval", "parse_fetch_queries", "(text: 'str') -> 'list[tuple[str, str]]'"),
    # ---- rt.stages ----
    ("rt.stages", "speak_with_retrieval",
     "(messages: 'list[dict]', ref: 'dict', cfg: 'dict', llm_call, max_loops: 'int' = 3, "
     "pool=None, progress=None, stage: 'str' = '', speaker: 'str' = '') -> 'str'"),
    ("rt.stages", "run_context", "(sess: 'Session', cfg: 'dict', info_pack: 'str', llm_call, progress=None) -> 'str'"),
    ("rt.stages", "run_clarify", "(sess: 'Session', cfg: 'dict', llm_call, progress=None) -> 'list[str]'"),
    ("rt.stages", "run_brainstorm", "(sess: 'Session', cfg: 'dict', llm_call, info_pack: 'str', progress=None) -> 'str'"),
    ("rt.stages", "run_summary", "(sess: 'Session', cfg: 'dict', minutes_out: 'str | None' = None) -> 'str'"),
    # ---- rt.prompts ----
    ("rt.prompts", "clarify_prompt", "(info_pack: 'str', topic: 'str', goal: 'str', criteria: 'str | None') -> 'str'"),
    ("rt.prompts", "merge_prompt", "(goal, criteria, anonymous_block, final_candidates) -> 'str'"),
]


def _resolve(modpath, attr):
    obj = importlib.import_module(modpath)
    for part in attr.split("."):
        obj = getattr(obj, part)
    return obj


@pytest.mark.parametrize("modpath,attr,expected", SIGNATURES,
                         ids=[f"{m}:{a}" for m, a, _ in SIGNATURES])
def test_documented_signature_matches_source(modpath, attr, expected):
    """README 写死的签名必须与源码逐字一致。"""
    assert str(inspect.signature(_resolve(modpath, attr))) == expected


# 文档声明「公开可用」的名字必须真实存在（含异常类与常量）
PUBLIC_NAMES = {
    "rt.config": ["ConfigError", "RETRIEVAL_POLICIES"],
    "rt.session": ["STAGE_ORDER", "Session"],
    "rt.engine": ["Message", "Member", "Termination", "Interrupted", "MiniGroupChat"],
    "rt.llm": ["LLMError", "chat"],
    "rt.materials": ["MaterialsPool"],
    "rt.minutes": ["render_minutes", "render_handoff_card"],
    "rt.anonymous": ["anonymize"],
    "rt.retrieval": ["RetrievalError", "SEARCH_ADAPTERS", "web_search", "web_fetch",
                     "run_retrievals", "run_fetch", "run_readfiles", "read_file",
                     "parse_retrieve", "parse_fetch", "parse_fetch_queries", "parse_readfile"],
    "rt.stages": ["run_context", "run_clarify", "run_brainstorm", "run_merge",
                  "run_converge", "run_rank", "run_summary", "speak_with_retrieval"],
    "rt.prompts": ["clarify_prompt", "brainstorm_member_prompt", "merge_prompt",
                   "converge_member_prompt", "converge_reviewer_prompt", "rank_prompt"],
    "bff": ["main", "merged_info_pack", "format_progress", "cmd_start", "cmd_answer",
            "cmd_talk", "cmd_rerun", "cmd_status", "cmd_interrupt", "cmd_delete"],
}


@pytest.mark.parametrize("modpath,names", list(PUBLIC_NAMES.items()),
                         ids=list(PUBLIC_NAMES))
def test_documented_public_names_exist(modpath, names):
    mod = importlib.import_module(modpath)
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"{modpath} 缺少文档声明的公开名: {missing}"


def test_bff_does_not_reexport_pipeline_private():
    """入口层只做路由：不得把编排私有件（_cleanup_hint）当公开面转出。"""
    import bff
    assert not hasattr(bff, "_cleanup_hint")


def test_documented_constants_values():
    """文档写死的常量取值：环节顺序、检索档位、搜索引擎、资料池文件名。"""
    from rt import config, retrieval
    from rt.session import STAGE_ORDER
    from rt.materials import MaterialsPool

    assert STAGE_ORDER == ["context", "clarify", "brainstorm", "merge",
                           "converge", "rank", "summary"]
    assert config.RETRIEVAL_POLICIES == ("off", "ondemand", "aggressive")
    assert sorted(retrieval.SEARCH_ADAPTERS) == ["baidu", "bing", "duckduckgo",
                                                 "google", "tavily"]
    assert MaterialsPool.FILE_NAME == "00-materials.md"
