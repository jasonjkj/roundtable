import pytest
from rt import config as C


def test_load_config_ok(cfg, tmp_path):
    p = tmp_path / "config.yaml"
    import yaml
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    loaded = C.load_config(str(p))
    assert loaded["members"]["count"] == 3


def test_load_config_file_roots_defaults_to_cwd(cfg, tmp_path, monkeypatch):
    """file_roots 未配置/为空 = 当前项目根（与 README、config.example.yaml 同语义）。"""
    import os
    import yaml
    work = tmp_path / "proj"
    work.mkdir()
    monkeypatch.chdir(work)
    cfg["retrieval"]["file_roots"] = []
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    assert C.load_config(str(p))["retrieval"]["file_roots"] == [os.getcwd()]


def test_load_config_keeps_explicit_file_roots(cfg, tmp_path):
    import yaml
    cfg["retrieval"]["file_roots"] = ["/srv/data"]
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    assert C.load_config(str(p))["retrieval"]["file_roots"] == ["/srv/data"]


def test_example_config_search_default_bing():
    """升级项2：示例配置默认引擎必应、fallback 百度（国内可达、稳定）。"""
    import yaml
    with open("config.example.yaml", encoding="utf-8") as f:
        ex = yaml.safe_load(f)
    assert ex["retrieval"]["search_engine"] == "bing"
    assert ex["retrieval"]["search_engine_fallback"] == "baidu"


def test_sites_file_loaded_and_normalized(cfg, tmp_path):
    """站点名单外置：容忍协议/路径/端口/大小写/重复，# 注释与空行忽略。"""
    import yaml
    (tmp_path / "sites.txt").write_text(
        "# 注释\n\nhttps://csdn.net/\ngitHub.com\ngithub.com\ncsdn.net:443\n",
        encoding="utf-8")
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    assert C.load_config(str(p))["retrieval"]["search_domains"] == [
        "csdn.net", "github.com"]


def test_sites_file_takes_precedence_over_inline(cfg, tmp_path):
    import yaml
    cfg["retrieval"]["search_domains"] = ["example.com"]
    (tmp_path / "sites.txt").write_text("cnblogs.com\n", encoding="utf-8")
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    assert C.load_config(str(p))["retrieval"]["search_domains"] == ["cnblogs.com"]


def test_missing_sites_file_falls_back_to_inline(cfg, tmp_path):
    import yaml
    cfg["retrieval"]["search_domains"] = ["example.com"]
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    assert C.load_config(str(p))["retrieval"]["search_domains"] == ["example.com"]


def test_empty_sites_file_key_disables_file(cfg, tmp_path):
    import yaml
    cfg["retrieval"]["search_domains"] = []
    cfg["retrieval"]["search_domains_file"] = ""
    (tmp_path / "sites.txt").write_text("csdn.net\n", encoding="utf-8")
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    assert C.load_config(str(p))["retrieval"]["search_domains"] == []


def test_load_config_missing_tier_raises(cfg, tmp_path):
    import yaml
    bad = {k: v for k, v in cfg.items() if k != "tiers"}
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(bad), encoding="utf-8")
    with pytest.raises(C.ConfigError):
        C.load_config(str(p))


def test_member_pool_capped_at_4(cfg, tmp_path):
    import yaml
    cfg["tiers"]["discuss"]["models"] = cfg["tiers"]["discuss"]["models"] * 3  # 6 个
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    with pytest.raises(C.ConfigError):
        C.load_config(str(p))


def test_load_config_empty_perspectives_raises(cfg, tmp_path):
    """perspectives 为空会在成员分配处除零（i % 0），必须在加载期拦截。"""
    import yaml
    cfg["members"]["perspectives"] = []
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    with pytest.raises(C.ConfigError):
        C.load_config(str(p))


def test_load_config_missing_stage_raises(cfg, tmp_path):
    """stages 缺环节键 → 加载期拦截（否则运行期裸 KeyError）。"""
    import yaml
    del cfg["stages"]["converge"]
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    with pytest.raises(C.ConfigError):
        C.load_config(str(p))


def test_load_config_invalid_stage_tier_raises(cfg, tmp_path):
    """stages 值不是三个槽位之一 → 拦截。"""
    import yaml
    cfg["stages"]["merge"] = "titan"
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    with pytest.raises(C.ConfigError):
        C.load_config(str(p))


def test_load_config_missing_member_tier_raises(cfg, tmp_path):
    """members.member_tier 缺失或非法 → 拦截（否则 member_ref 裸 KeyError）。"""
    import yaml
    del cfg["members"]["member_tier"]
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    with pytest.raises(C.ConfigError):
        C.load_config(str(p))


def test_required_stages_derived_from_stage_order():
    """环节名单只能有一个真源：配置校验从 session.STAGE_ORDER 派生（summary 不调 LLM，免配档）。"""
    from rt.session import STAGE_ORDER
    assert C._REQUIRED_STAGES == tuple(s for s in STAGE_ORDER if s != "summary")


def test_load_config_rejects_model_entry_missing_env_pointer(cfg, tmp_path):
    """models 条目缺 base_url_env/api_key_env 指针 → 加载期拦截，不留到运行期裸 KeyError。"""
    import yaml
    cfg["tiers"]["review"]["models"][0].pop("base_url_env")
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    with pytest.raises(C.ConfigError, match="base_url_env"):
        C.load_config(str(p))


def test_resolve_model_missing_env_raises_with_actionable_hint(cfg, monkeypatch):
    """指针在、env 值为空且无兜底 → 明确报缺哪个变量，不静默下发空 base_url/key。"""
    for name in ("RT_BASE_URL", "RT_API_KEY", "RT_BASE_URL_DISCUSS_1"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(C.ConfigError, match="RT_BASE_URL_DISCUSS_1"):
        C.resolve_model(cfg, "discuss", 0)
    monkeypatch.setenv("RT_BASE_URL_DISCUSS_1", "https://fake/v1")
    monkeypatch.delenv("RT_API_KEY_DISCUSS_1", raising=False)
    with pytest.raises(C.ConfigError, match="RT_API_KEY_DISCUSS_1"):
        C.resolve_model(cfg, "discuss", 0)


def test_slot_env_falls_back_to_shared_credentials(cfg, monkeypatch):
    """单模型用户只填 RT_BASE_URL/RT_API_KEY：各槽 env 未设时自动继承，不必重复填。"""
    for name in ("RT_BASE_URL_DISCUSS_1", "RT_API_KEY_DISCUSS_1",
                 "RT_BASE_URL_WRITE", "RT_API_KEY_WRITE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("RT_BASE_URL", "https://shared.example.com/v1")
    monkeypatch.setenv("RT_API_KEY", "sk-shared")
    r = C.resolve_model(cfg, "discuss", 0)
    assert r["base_url"] == "https://shared.example.com/v1"
    assert r["api_key"] == "sk-shared"


def test_apply_effort_presets():
    """升级项6/8：effort 预设覆盖收敛轮数 + 检索档位；无 effort 不动原始旋钮。
    2026-10-02 两档制：low=快速 / high=深度；medium 已移除。
    """
    c = {"effort": "low", "convergence": {}, "retrieval": {}}
    C.apply_effort(c)
    assert c["convergence"]["max_rounds_per_member"] == 1
    assert c["retrieval"]["policy"] == "off"
    c2 = {"effort": "high", "convergence": {}, "retrieval": {}}
    C.apply_effort(c2)
    assert c2["convergence"]["max_rounds_per_member"] == 3
    assert c2["retrieval"]["policy"] == "ondemand"  # 高=深度讨论 + 存疑逃生口（不再 aggressive）
    c3 = {"convergence": {"max_rounds_per_member": 5},
          "retrieval": {"policy": "ondemand"}}
    C.apply_effort(c3)  # 无 effort = 原始旋钮保留（高阶用户直控）
    assert c3["convergence"]["max_rounds_per_member"] == 5
    assert c3["retrieval"]["policy"] == "ondemand"
    with pytest.raises(C.ConfigError):
        C.apply_effort({"effort": "ultra", "convergence": {}, "retrieval": {}})
    with pytest.raises(C.ConfigError):
        C.apply_effort({"effort": "medium", "convergence": {}, "retrieval": {}})


def test_resolve_model_cycles_pool(cfg):
    r0 = C.resolve_model(cfg, "discuss", 0)
    r1 = C.resolve_model(cfg, "discuss", 1)
    r2 = C.resolve_model(cfg, "discuss", 2)  # 不足循环 → 回 dis-1
    assert r0["model"] == "dis-1"
    assert r1["model"] == "dis-2"
    assert r2["model"] == "dis-1"
    assert r0["base_url"].startswith("http") or r0["base_url"] == "fake-rt_base_url_discuss_1"


def test_stage_tier(cfg):
    assert C.stage_tier(cfg, "merge") == "write"
    assert C.stage_tier(cfg, "converge") == "review"


def test_member_ref_cycles(cfg):
    assert C.member_ref(cfg, 0)["model"] == "dis-1"
    assert C.member_ref(cfg, 1)["model"] == "dis-2"
    assert C.member_ref(cfg, 2)["model"] == "dis-1"


def test_load_env_file_no_override(tmp_path, monkeypatch):
    p = tmp_path / ".env"
    p.write_text("RT_API_KEY_REVIEW=file-value\nNEW_VAR=1\n", encoding="utf-8")
    monkeypatch.setenv("RT_API_KEY_REVIEW", "env-value")
    C.load_env_file(str(p))
    import os
    assert os.environ["RT_API_KEY_REVIEW"] == "env-value"   # 已存在不覆盖
    assert os.environ["NEW_VAR"] == "1"


def test_load_config_env_only_simple_mode(tmp_path, monkeypatch):
    """零配置简单模式：无 config.yaml 时用 RT_BASE_URL/RT_API_KEY/RT_MODEL
    合成默认配置（三个槽位共用同一模型），开箱即用。"""
    monkeypatch.setenv("RT_BASE_URL", "https://api.example.com")
    monkeypatch.setenv("RT_API_KEY", "sk-x")
    monkeypatch.setenv("RT_MODEL", "some-model")
    cfg = C.load_config(str(tmp_path / "nonexistent.yaml"))
    for tier in ("discuss", "write", "review"):
        assert cfg["tiers"][tier]["models"][0]["model"] == "some-model"
    assert cfg["members"]["count"] == 3
    r = C.resolve_model(cfg, "review")
    assert r["base_url"] == "https://api.example.com"
    assert r["api_key"] == "sk-x"


def test_load_config_env_only_incomplete_raises(tmp_path, monkeypatch):
    """简单模式环境变量不全 → 明确报错并给出两条出路。"""
    for v in ("RT_BASE_URL", "RT_API_KEY", "RT_MODEL"):
        monkeypatch.delenv(v, raising=False)
    with pytest.raises(C.ConfigError, match="RT_BASE_URL"):
        C.load_config(str(tmp_path / "nonexistent.yaml"))


def test_override_yaml_deep_merge(cfg, tmp_path):
    """config.override.yaml 只改差异；未写键保留主配置。"""
    import yaml
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    (tmp_path / "config.override.yaml").write_text(
        "effort: low\nmembers:\n  count: 2\n", encoding="utf-8")
    loaded = C.load_config(str(p))
    assert loaded["effort"] == "low"
    assert loaded["members"]["count"] == 2
    assert loaded["members"]["perspectives"]  # 未覆盖键保留
    assert loaded["convergence"]["max_rounds_per_member"] == 1  # effort=low 预设
