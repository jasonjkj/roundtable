"""test_materials.py — 共享资料池（升级项 1）单元测试。"""
import os

from rt.materials import MaterialsPool


def test_pool_add_dedup_and_file(tmp_path):
    """写入/去重/落盘：00-materials.md 追加条目；同源二次 add 跳过。"""
    pool = MaterialsPool(str(tmp_path))
    assert not pool.has("fetch:https://a.com")
    pool.add("fetch:https://a.com", "fetch", "https://a.com", "内容A" * 50)
    pool.add("fetch:https://a.com", "fetch", "https://a.com", "内容A" * 50)  # 去重
    pool.add("retrieve:asyncio", "retrieve", "asyncio", "检索块B")
    assert pool.has("fetch:https://a.com")
    assert pool.has("retrieve:asyncio")
    md = open(os.path.join(tmp_path, "00-materials.md"), encoding="utf-8").read()
    assert "## 资料 1（fetch）" in md
    assert "## 资料 2（retrieve）" in md
    assert "内容A" in md and "检索块B" in md
    # 同源只落盘一次（.md 来源行存原始 URL，不带 kind 前缀）
    assert md.count("https://a.com") == 1
    assert md.count("asyncio") == 1


def test_pool_reload_from_file(tmp_path):
    """rerun 后池不丢：从既有 00-materials.md 预载去重键。"""
    pool1 = MaterialsPool(str(tmp_path))
    pool1.add("fetch:https://a.com", "fetch", "https://a.com", "内容A")
    pool2 = MaterialsPool(str(tmp_path))  # 模拟新进程重开会话
    assert pool2.has("fetch:https://a.com")
    assert not pool2.has("fetch:https://b.com")


def test_pool_summary_format_and_limit(tmp_path):
    """池摘要：条目清单 + 预览，不含正文；条数受上限约束。"""
    pool = MaterialsPool(str(tmp_path))
    for i in range(3):
        pool.add(f"fetch:https://s{i}.com", "fetch", f"https://s{i}.com",
                 f"正文{i}" * 100)
    summary = pool.summary(max_entries=2, preview_chars=20)
    assert "共享资料" in summary
    assert "仅作参考" in summary
    assert "https://s1.com" in summary and "https://s2.com" in summary
    assert "https://s0.com" not in summary      # 只留最近 2 条
    assert "正文" in summary                     # 预览存在
    assert "正文1" * 100 not in summary          # 不注入全文


def test_pool_empty_summary(tmp_path):
    pool = MaterialsPool(str(tmp_path))
    assert pool.summary() == ""


def test_pool_preview_truncates_newlines(tmp_path):
    pool = MaterialsPool(str(tmp_path))
    pool.add("fetch:https://a.com", "fetch", "https://a.com", "第一行\n第二行\n第三行")
    md = open(os.path.join(tmp_path, "00-materials.md"), encoding="utf-8").read()
    assert "第一行 第二行 第三行" in md  # 预览换行拍平


def test_pool_stores_and_reloads_summary(tmp_path):
    """升级项5：池条目可带 LLM 摘要，落盘可审计、重开可复用。"""
    pool = MaterialsPool(str(tmp_path))
    pool.add("fetch:https://a.com", "fetch", "https://a.com", "X" * 100,
             summary="（要点）核心事实 ABC")
    md = open(os.path.join(tmp_path, "00-materials.md"), encoding="utf-8").read()
    assert "- 摘要：（要点）核心事实 ABC" in md
    assert pool.get_summary("fetch:https://a.com") == "（要点）核心事实 ABC"
    pool2 = MaterialsPool(str(tmp_path))  # 重开
    assert pool2.get_summary("fetch:https://a.com") == "（要点）核心事实 ABC"


def test_pool_find_section_by_focus(tmp_path):
    """升级项5：按关注词在池内全文定位段落（渐进式下钻）。"""
    pool = MaterialsPool(str(tmp_path))
    content = ("头部无关。\n" * 20 +
               "核心：线程安全与并发控制的具体机制说明。\n" +
               "尾部无关。\n" * 20)
    pool.add("fetch:https://a.com", "fetch", "https://a.com", content,
             summary="（要点）摘要")
    section = pool.find_section("fetch:https://a.com", "线程安全")
    assert "线程安全" in section
    assert "核心" in section
    # 无命中回退正文头部
    fallback = pool.find_section("fetch:https://a.com", "完全不存在的词xyz")
    assert "头部无关" in fallback
