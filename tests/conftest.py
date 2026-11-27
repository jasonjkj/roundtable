import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest


@pytest.fixture
def cfg(tmp_path):
    """离线测试配置：模型/env 名齐全但 key 为假。"""
    return {
        "tiers": {
            "discuss": {"models": [
                {"model": "dis-1", "base_url_env": "RT_BASE_URL_DISCUSS_1",
                 "api_key_env": "RT_API_KEY_DISCUSS_1"},
                {"model": "dis-2", "base_url_env": "RT_BASE_URL_DISCUSS_2",
                 "api_key_env": "RT_API_KEY_DISCUSS_2"}]},
            "write": {"models": [{"model": "write-model", "base_url_env": "RT_BASE_URL_WRITE",
                                  "api_key_env": "RT_API_KEY_WRITE"}]},
            "review": {"models": [{"model": "review-model", "base_url_env": "RT_BASE_URL_REVIEW",
                                    "api_key_env": "RT_API_KEY_REVIEW"}]},
        },
        "stages": {"context": "write", "clarify": "discuss", "brainstorm": "discuss",
                   "merge": "write", "converge": "review", "rank": "review"},
        "members": {"count": 3, "member_tier": "discuss", "proposals_min": 2,
                     "proposals_max": 3, "final_candidates": 3,
                     "perspectives": ["类比迁移", "逆向倒推", "辩证综合"]},
        "convergence": {"max_rounds_per_member": 3, "stop_marker": "【已收敛】"},
        "clarify": {"max_questions": 3},
        "retrieval": {"search_engine": "baidu", "search_engine_fallback": "google",
                      "fetch_timeout_seconds": 10, "fetch_max_bytes": 100000,
                      "domain_whitelist": []},
    }


@pytest.fixture(autouse=True)
def fake_env(monkeypatch):
    """注入假 env，测试不读真实 key；清掉 Tavily key 保证引擎顺序确定。"""
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    for name in ("RT_BASE_URL_DISCUSS", "RT_API_KEY_DISCUSS",
                 "RT_BASE_URL_DISCUSS_1", "RT_API_KEY_DISCUSS_1",
                 "RT_BASE_URL_DISCUSS_2", "RT_API_KEY_DISCUSS_2",
                 "RT_BASE_URL_WRITE", "RT_API_KEY_WRITE",
                 "RT_BASE_URL_REVIEW", "RT_API_KEY_REVIEW"):
        monkeypatch.setenv(name, "fake-" + name.lower())
