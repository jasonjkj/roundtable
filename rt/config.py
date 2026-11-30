"""rt/config.py — 圆桌配置：解析、校验、三槽模型分发。

三个语义槽位 discuss（讨论）/ review（审核）/ write（写作）由使用者自己填模型，
槽位不绑定模型强弱；槽内可放 1~4 个模型组成池，成员序号 ↔ 成员槽池按序取、
不足循环。槽位 env 未设时继承 RT_BASE_URL / RT_API_KEY，单模型用户无需重复填。
key 只走 env（RT_ 前缀），绝不写入配置文件。
"""
from __future__ import annotations

import os

import yaml

from .session import STAGE_ORDER


class ConfigError(Exception):
    pass


_REQUIRED_TIERS = ("discuss", "write", "review")
# 环节名单唯一真源是 session.STAGE_ORDER；summary 走确定性纪要、不调 LLM，免配档
_REQUIRED_STAGES = tuple(s for s in STAGE_ORDER if s != "summary")
_MEMBER_POOL_MAX = 4  # 成员槽池上限（members.member_tier 指向的槽）

# 思考强度预设（升级项 6，2026-10-02 改两档）：effort = 面向用户的低/高，
# 覆盖收敛轮数 + 检索档位；medium 已移除（与 high 无差异）
_EFFORT_PRESETS = {
    "low": {"max_rounds_per_member": 1, "policy": "off"},     # 快速给结论
    "high": {"max_rounds_per_member": 3, "policy": "ondemand"},  # 深度讨论 + 存疑逃生口
}
RETRIEVAL_POLICIES = ("off", "ondemand", "aggressive")

# 检索结果站点白名单默认值：只收技术信源（代码托管/官方文档/技术社区/百科）。
# 空列表 = 不过滤；命中规则为「精确域名或子域」，readthedocs.io 这类后缀域可覆盖全部子站。
DEFAULT_SEARCH_DOMAINS = (
    "github.com", "githubusercontent.com", "gitee.com",
    "docs.python.org", "pypi.org", "developer.mozilla.org", "npmjs.com",
    "readthedocs.io", "stackoverflow.com", "go.dev", "pkg.go.dev",
    "cnblogs.com", "juejin.cn", "segmentfault.com", "oschina.net",
    "wikipedia.org", "baike.baidu.com",
    "postgresql.org", "redis.io", "kubernetes.io", "docs.docker.com",
)


def _default_config_from_env() -> dict:
    """零配置简单模式：无 config.yaml 时，用 3 个环境变量合成默认配置。

    只需 RT_BASE_URL / RT_API_KEY / RT_MODEL，三个槽位共用同一模型；
    其余旋钮（成员数/视角/收敛轮数/检索）全部取内置默认值。
    想按槽位分模型时再复制 config.example.yaml 为 config.yaml（文件存在即优先）。
    """
    base_url = os.environ.get("RT_BASE_URL", "")
    api_key = os.environ.get("RT_API_KEY", "")
    model = os.environ.get("RT_MODEL", "")
    if not (base_url and api_key and model):
        raise ConfigError(
            "未找到 config.yaml，且简单模式环境变量不完整"
            "（需 RT_BASE_URL / RT_API_KEY / RT_MODEL；"
            "或复制 config.example.yaml 为 config.yaml 走分槽配置）")
    entry = {"model": model, "base_url_env": "RT_BASE_URL",
             "api_key_env": "RT_API_KEY"}
    return {
        "effort": os.environ.get("RT_EFFORT", "high"),
        "tiers": {t: {"models": [dict(entry)]} for t in _REQUIRED_TIERS},
        "stages": {"context": "write", "clarify": "discuss", "brainstorm": "discuss",
                   "merge": "write", "converge": "review", "rank": "review"},
        "members": {"count": 3, "member_tier": "discuss", "proposals_min": 2,
                    "proposals_max": 3, "final_candidates": 3,
                    "perspectives": ["类比迁移", "逆向倒推", "辩证综合"]},
        "convergence": {"max_rounds_per_member": 3, "stop_marker": "【已收敛】"},
        "clarify": {"max_questions": 3},
        "retrieval": {"policy": "ondemand", "search_engine": "bing",
                      "search_engine_fallback": "baidu",
                      "search_domains": list(DEFAULT_SEARCH_DOMAINS),
                      "search_domains_file": "sites.txt",
                      "fetch_timeout_seconds": 10, "fetch_max_bytes": 100000,
                      "domain_whitelist": [], "file_roots": [],
                      "file_max_bytes": 100000, "fetch_reply_max_chars": 3000,
                      "fetch_summarize_min_chars": 3000,
                      "materials_pool_max_entries": 20},
        "sessions": {"max_retain": 10},
    }


def load_sites_file(path: str) -> list[str]:
    """读站点白名单文件：一行一个域名，# 注释；容忍带协议/路径的写法。

    返回归一化后的 host 列表（去重保序）；文件不存在返回 []。
    """
    if not path or not os.path.exists(path):
        return []
    sites: list[str] = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            s = s.split("#", 1)[0].strip().lower()
            s = s.split("//", 1)[-1].split("/", 1)[0].split(":", 1)[0]
            if s and s not in sites:
                sites.append(s)
    return sites


def deep_merge(base: dict, overlay: dict) -> dict:
    """dict 深合并；list / 标量由 overlay 整段替换。"""
    out = dict(base or {})
    for key, val in (overlay or {}).items():
        if key in out and isinstance(out[key], dict) and isinstance(val, dict):
            out[key] = deep_merge(out[key], val)
        else:
            out[key] = val
    return out


def _read_yaml(path: str) -> dict:
    if not path or not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _overlay_paths(config_path: str) -> list[str]:
    """与主配置同目录的 local / override（example 含空 model 占位，不当运行时基座）。"""
    base = os.path.dirname(os.path.abspath(config_path))
    return [
        os.path.join(base, "config.local.yaml"),
        os.path.join(base, "config.local.yml"),
        os.path.join(base, "config.override.yaml"),
        os.path.join(base, "config.override.yml"),
    ]


def load_config(path: str) -> dict:
    """加载主配置并叠 local/override。

    path 存在 → 读文件；否则 → .env 简单模式。
    同目录 config.local.yaml / config.override.yaml 深合并盖上（只写差异即可）。
    config.example.yaml **不**自动加载（内含空 model 占位，复制后用）。
    """
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
        if not isinstance(cfg, dict):
            cfg = {}
        for overlay in _overlay_paths(path):
            cfg = deep_merge(cfg, _read_yaml(overlay))
    else:
        cfg = _default_config_from_env()
        # 无主文件时仍允许 RT_HOME 下的 override 盖简单模式
        for overlay in _overlay_paths(path):
            cfg = deep_merge(cfg, _read_yaml(overlay))
    ret = cfg.setdefault("retrieval", {})
    ret.setdefault("search_domains_file", "sites.txt")
    fname = ret.get("search_domains_file") or ""
    if fname:  # 站点名单优先读外部文件（RT_HOME/sites.txt），便于扩展
        base = os.path.dirname(os.path.abspath(path))
        sites = load_sites_file(fname if os.path.isabs(fname)
                                else os.path.join(base, fname))
        if sites:
            ret["search_domains"] = sites
    tiers = cfg.get("tiers")
    if not isinstance(tiers, dict) or any(t not in tiers for t in _REQUIRED_TIERS):
        raise ConfigError("tiers 缺失或不完整（需 discuss/write/review）")
    for t in _REQUIRED_TIERS:
        models = tiers[t].get("models") or []
        if not models or not all(m.get("model") for m in models):
            raise ConfigError(f"{t} 槽 models 为空或 model 名缺失")
        for m in models:
            if not m.get("base_url_env") or not m.get("api_key_env"):
                raise ConfigError(
                    f"{t} 槽 models 条目缺少 base_url_env/api_key_env 指针"
                    "（只写环境变量名，key 不入配置）")
    stages = cfg.get("stages")
    if not isinstance(stages, dict) or any(s not in stages for s in _REQUIRED_STAGES):
        raise ConfigError(f"stages 缺失或不完整（需 {','.join(_REQUIRED_STAGES)}）")
    for s in _REQUIRED_STAGES:
        if stages[s] not in _REQUIRED_TIERS:
            raise ConfigError(f"stages.{s} 不是合法槽位（{','.join(_REQUIRED_TIERS)}）")
    members = cfg.get("members") or {}
    if members.get("count", 0) < 1:
        raise ConfigError("members.count 必须 ≥ 1")
    perspectives = members.get("perspectives")
    if not isinstance(perspectives, list) or not perspectives:
        raise ConfigError("members.perspectives 必须为非空列表（成员视角分配依赖它取模）")
    member_tier = members.get("member_tier")
    if member_tier not in _REQUIRED_TIERS:
        raise ConfigError(f"members.member_tier 不是合法槽位（{','.join(_REQUIRED_TIERS)}）")
    if len(tiers[member_tier]["models"]) > _MEMBER_POOL_MAX:
        raise ConfigError(f"{member_tier} 池上限 {_MEMBER_POOL_MAX}（members.member_tier 指向的槽）")
    apply_effort(cfg)  # 思考强度预设覆盖（未设 effort = 原始旋钮不动）
    # 本地文件读取开箱即用：默认只读授权 = 当前项目根（cwd——圆桌在哪个项目里
    # 跑就搜哪个项目，禁止全盘找；密钥类路径 .env/.git/密钥等已由 retrieval
    # 黑名单拦截）；未显式配置 = 无需任何配置即可 [READFILE]，
    # 高阶用户仍可在 config.retrieval.file_roots 覆盖收窄。
    if not cfg.setdefault("retrieval", {}).get("file_roots"):
        cfg["retrieval"]["file_roots"] = [os.getcwd()]
    return cfg


def apply_effort(cfg: dict) -> None:
    """effort 预设（低/高）覆盖收敛轮数 + 检索档位；未设 = 高阶用户直控原始旋钮。"""
    effort = cfg.get("effort")
    if effort is None:
        return
    preset = _EFFORT_PRESETS.get(effort)
    if preset is None:
        raise ConfigError(f"effort 不是合法预设（{','.join(_EFFORT_PRESETS)}）")
    cfg.setdefault("convergence", {})["max_rounds_per_member"] = preset["max_rounds_per_member"]
    cfg.setdefault("retrieval", {})["policy"] = preset["policy"]


def load_env_file(path: str) -> None:
    """加载 .env 到 os.environ（已存在的不覆盖）。格式：KEY=VALUE 每行一条。"""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip())


def resolve_model(cfg: dict, tier: str, index: int = 0) -> dict:
    pool = cfg["tiers"][tier]["models"]
    entry = pool[index % len(pool)]
    base_env = entry.get("base_url_env")
    key_env = entry.get("api_key_env")
    if not base_env or not key_env:
        raise ConfigError(f"{tier} 槽 {entry['model']} 缺少 base_url_env/api_key_env 指针")
    base_url = os.environ.get(base_env, "") or os.environ.get("RT_BASE_URL", "")
    if not base_url:
        raise ConfigError(f"环境变量 {base_env} 未设置（{tier} 槽 {entry['model']} 的 base_url；"
                          "也可用 RT_BASE_URL 统一兜底，请在 .env 或进程环境配置）")
    api_key = os.environ.get(key_env, "") or os.environ.get("RT_API_KEY", "")
    if not api_key:
        raise ConfigError(f"环境变量 {key_env} 未设置（{tier} 槽 {entry['model']} 的 api key；"
                          "也可用 RT_API_KEY 统一兜底，请在 .env 或进程环境配置）")
    return {"model": entry["model"], "base_url": base_url, "api_key": api_key}


def stage_tier(cfg: dict, stage: str) -> str:
    return cfg["stages"][stage]


def member_ref(cfg: dict, member_index: int) -> dict:
    tier = cfg["members"]["member_tier"]
    return resolve_model(cfg, tier, member_index)
