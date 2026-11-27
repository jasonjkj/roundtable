from rt.anonymous import anonymize


def test_anonymize_strips_and_shuffles():
    proposals = [{"author": f"成员{i}", "perspective": f"视角{i}", "text": f"方案{i}"}
                 for i in range(1, 9)]
    out = anonymize(proposals, seed=42)
    assert all("author" not in p and "perspective" not in p for p in out)
    assert sorted(p["text"] for p in out) == sorted(f"方案{i}" for i in range(1, 9))
    assert [p["text"] for p in out] != [f"方案{i}" for i in range(1, 9)]  # 顺序被打乱


def test_anonymize_deterministic_with_seed():
    proposals = [{"author": "a", "perspective": "p", "text": f"t{i}"} for i in range(6)]
    assert anonymize(proposals, seed=7) == anonymize(proposals, seed=7)


def test_anonymize_index_maps_back_and_keys_whitelisted():
    proposals = [{"author": f"成员{i}", "perspective": f"视角{i}", "text": f"方案{i}"}
                 for i in range(4)]
    out = anonymize(proposals, seed=3)
    for p in out:
        # 白名单式输出：只含 index/text，未来新增身份字段也会被天然剥掉
        assert set(p.keys()) == {"index", "text"}
        # index 保留原位置，可对回署名版（Task 9 map-back 依赖此语义）
        assert proposals[p["index"]]["text"] == p["text"]
