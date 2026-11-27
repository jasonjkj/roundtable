import json
import os

import httpx
import pytest
from rt import retrieval as R


def test_parse_retrieve():
    text = "我先查一下。\n[RETRIEVE] asyncio gather 并发\n继续说。"
    assert R.parse_retrieve(text) == ["asyncio gather 并发"]
    assert R.parse_retrieve("没有标记") == []


def test_parse_retrieve_multiple_in_line():
    """一行多个 [RETRIEVE] 连写：逐个拆出；段内不残留其他协议标记。"""
    assert R.parse_retrieve("[RETRIEVE] a [RETRIEVE] b") == ["a", "b"]
    assert R.parse_retrieve(
        "[RETRIEVE] PEP 703 experimental [RETRIEVE] asyncio benchmark。") == \
        ["PEP 703 experimental", "asyncio benchmark。"]
    assert R.parse_retrieve(
        "[RETRIEVE] PEP 703 [FETCH] https://a.com/x [READFILE] docs/a.md") == \
        ["PEP 703"]
    # 词后跟换行叙述：只取关键词行，不带叙述
    assert R.parse_retrieve("[RETRIEVE] asyncio gather 并发\n继续说。") == \
        ["asyncio gather 并发"]


@pytest.mark.asyncio
async def test_web_fetch_get_only_and_scheme():
    with pytest.raises(R.RetrievalError):
        await R.web_fetch("ftp://example.com/a", {"fetch_timeout_seconds": 1,
                                                  "fetch_max_bytes": 1000,
                                                  "domain_whitelist": []})
    with pytest.raises(R.RetrievalError):
        await R.web_fetch("http://example.com/a", {"fetch_timeout_seconds": 1,
                                                    "fetch_max_bytes": 1000,
                                                    "domain_whitelist": ["allow.com"]})


@pytest.mark.asyncio
async def test_web_fetch_size_cap():
    def handler(request):
        return httpx.Response(200, text="x" * 10000)
    transport = httpx.MockTransport(handler)
    cfg = {"fetch_timeout_seconds": 1, "fetch_max_bytes": 100, "domain_whitelist": []}
    out = await R.web_fetch("https://example.com/big", cfg, _transport=transport)
    assert len(out) <= 100


_HTML_PAGE = ("<!DOCTYPE html><html><head><style>body{color:red}</style></head>"
              "<body><script>var x = 1;</script><h1>标题</h1>"
              "<p>正文内容 <b>加粗</b> &amp; 实体</p></body></html>")


@pytest.mark.asyncio
async def test_web_fetch_strips_html_to_text():
    """逃生口：抓取 HTML 页面净化成可读文本（去 script/style/标签/实体）。"""
    def handler(request):
        return httpx.Response(200, text=_HTML_PAGE)
    transport = httpx.MockTransport(handler)
    cfg = {"fetch_timeout_seconds": 1, "fetch_max_bytes": 100000,
           "domain_whitelist": []}
    out = await R.web_fetch("https://example.com/page", cfg, _transport=transport)
    assert "标题" in out and "正文内容" in out and "加粗" in out and "&" in out
    assert "script" not in out and "var x" not in out and "body{" not in out
    assert "<h1>" not in out and "<style>" not in out


@pytest.mark.asyncio
async def test_web_fetch_keeps_plain_text_unchanged():
    """非 HTML 内容（JSON/纯文本）不净化、原样返回。"""
    def handler(request):
        return httpx.Response(200, text='{"a": 1 < 2}')
    transport = httpx.MockTransport(handler)
    cfg = {"fetch_timeout_seconds": 1, "fetch_max_bytes": 1000,
           "domain_whitelist": []}
    out = await R.web_fetch("https://example.com/api", cfg, _transport=transport)
    assert out == '{"a": 1 < 2}'


@pytest.mark.asyncio
async def test_run_retrievals_annotation_and_truncation():
    async def fake_search(query, cfg, _transport=None):
        return [{"title": f"结果-{query}", "url": "https://e.com/1",
                 "snippet": "甲" * 600}]
    orig = R.SEARCH_ADAPTERS["baidu"]
    R.SEARCH_ADAPTERS["baidu"] = fake_search
    try:
        cfg = {"search_engine": "baidu", "search_engine_fallback": "google",
               "fetch_timeout_seconds": 1, "fetch_max_bytes": 100,
               "domain_whitelist": []}
        block = await R.run_retrievals(["测试词"], cfg)
        assert "仅作参考" in block
        # 单条 snippet 截到 ≤300 字：对 snippet 行长度直接断言（非整块宽松上界）
        snippet_lines = [ln for ln in block.split("\n")
                         if ln.startswith("  ") and not ln.startswith("  http")]
        assert snippet_lines, "回贴块应包含 snippet 行"
        assert all(len(ln) - 2 <= 300 for ln in snippet_lines)
        assert "甲" * 300 in block      # 截断保留前 300 字
        assert "甲" * 301 not in block  # 600 字原文绝不可见
    finally:
        R.SEARCH_ADAPTERS["baidu"] = orig


BING_HTML = """<html><body>
<li class="b_algo"><h2><a href="https://docs.python.org/3/library/asyncio.html">asyncio — Asynchronous I/O</a></h2>
<div class="b_caption"><p>Source code: Lib/asyncio/</p></div></li>
<li class="b_algo"><h2><a href="https://www.runoob.com/python3/python-asyncio.html">Python asyncio 模块</a></h2>
<div class="b_caption"><p>教程内容摘要</p></div></li>
</body></html>"""


@pytest.mark.asyncio
async def test_bing_search_parses_b_algo_and_ua():
    """升级项2：bing 适配器解析 b_algo（标题/URL/摘要），请求带真实 UA。"""
    async def handler(request):
        # 统一请求头断言：Chrome UA + Accept-Language zh-CN
        assert "Chrome" in request.headers.get("user-agent", "")
        assert "zh-CN" in request.headers.get("accept-language", "")
        return httpx.Response(200, text=BING_HTML)
    transport = httpx.MockTransport(handler)
    cfg = {"fetch_timeout_seconds": 1, "domain_whitelist": []}
    results = await R._bing_search("python asyncio", cfg, _transport=transport)
    assert len(results) == 2
    assert results[0]["title"] == "asyncio — Asynchronous I/O"
    assert results[0]["url"] == "https://docs.python.org/3/library/asyncio.html"
    assert "Source code" in results[0]["snippet"]
    assert results[1]["title"] == "Python asyncio 模块"


@pytest.mark.asyncio
async def test_bing_registered_and_retrievals_use_it():
    """升级项2：bing 注册进 SEARCH_ADAPTERS，run_retrievals 默认可用。"""
    assert "bing" in R.SEARCH_ADAPTERS
    async def handler(request):
        return httpx.Response(200, text=BING_HTML)
    transport = httpx.MockTransport(handler)
    cfg = {"search_engine": "bing", "fetch_timeout_seconds": 1,
           "fetch_max_bytes": 100, "domain_whitelist": []}
    block = await R.run_retrievals(["python asyncio"], cfg, _transport=transport)
    assert "仅作参考" in block
    assert "docs.python.org" in block
    assert "asyncio — Asynchronous I/O" in block


@pytest.mark.asyncio
async def test_run_retrievals_empty_result_explicit():
    """升级项2：无结果显式回贴（无结果），不抛异常、不静默。"""
    async def handler(request):
        return httpx.Response(200, text="<html>no results</html>")
    transport = httpx.MockTransport(handler)
    cfg = {"search_engine": "bing", "fetch_timeout_seconds": 1,
           "domain_whitelist": []}
    block = await R.run_retrievals(["绝对不存在的词"], cfg, _transport=transport)
    assert "（无结果）" in block


@pytest.mark.asyncio
async def test_run_retrievals_logs_fallback_audit(tmp_path, monkeypatch):
    """检索降级判定留痕：主引擎异常 → 备引擎接管，原因记为「引擎异常降级」。"""
    from rt import audit
    from rt.materials import MaterialsPool

    pool = MaterialsPool(str(tmp_path))
    called = []

    async def fake_search(query, engine, cfg, _transport=None):
        called.append(engine)
        if engine == "baidu":
            raise R.RetrievalError("net down")
        return [{"title": f"{query} 结果", "url": "https://e.com/1", "snippet": "S"}]

    monkeypatch.setattr(R, "web_search", fake_search)
    block = await R.run_retrievals(
        ["秘密检索词"], {"search_engine": "baidu",
                        "search_engine_fallback": "google"}, pool=pool)
    assert called == ["baidu", "google"]      # 主引擎失败后走备用
    assert "https://e.com/1" in block

    with open(os.path.join(str(tmp_path), audit.FILE_NAME), encoding="utf-8") as f:
        lines = [ln for ln in f if ln.strip()]
    assert len(lines) == 1
    assert "retrieval.fallback" in lines[0] and "engine=baidu" in lines[0]
    assert "cause=error" in lines[0] and "引擎异常降级" in lines[0]
    assert "kw_len=5" in lines[0]             # 只留长度
    assert "秘密检索词" not in lines[0]        # 不落检索词本体


def test_pick_engines_english_goes_bing():
    """英文 query 在百度配置下改走必应；中文保持配置引擎。"""
    assert R.pick_engines("structlog stdlib logging", "baidu", "google") == ["bing", "baidu"]
    assert R.pick_engines("词向量 相似度", "baidu", "google") == ["baidu", "google"]
    assert R.pick_engines("structlog", "bing", "baidu") == ["bing", "baidu"]


@pytest.mark.asyncio
async def test_run_retrievals_english_query_prefers_bing(tmp_path, monkeypatch):
    """回归：英文技术词不再首发百度，且路由切换写审计。"""
    from rt import audit
    from rt.materials import MaterialsPool

    pool = MaterialsPool(str(tmp_path))
    called = []

    async def fake_search(query, engine, cfg, _transport=None):
        called.append(engine)
        return [{"title": "structlog stdlib docs", "url": "https://e.com/1", "snippet": "S"}]

    monkeypatch.setattr(R, "web_search", fake_search)
    block = await R.run_retrievals(
        ["structlog stdlib"], {"search_engine": "baidu",
                              "search_engine_fallback": "google"}, pool=pool)
    assert called == ["bing"]
    assert "https://e.com/1" in block
    with open(os.path.join(str(tmp_path), audit.FILE_NAME), encoding="utf-8") as f:
        log = f.read()
    assert "retrieval.route" in log and "engine=bing" in log


def test_is_relevant_drops_hot_list_junk():
    """无关热榜结果（必应/百度在本机网络会返回）不进池。"""
    assert not R.is_relevant("structlog stdlib logging",
                             {"title": "bilibili.com", "url": "https://www.bilibili.com/",
                              "snippet": "视频弹幕网站"})
    assert R.is_relevant("structlog stdlib logging",
                         {"title": "Standard library integration - structlog",
                          "url": "https://www.structlog.org/en/stable/stdlib.html",
                          "snippet": "logging integration"})


@pytest.mark.asyncio
async def test_run_retrievals_drops_irrelevant_and_audits(tmp_path, monkeypatch):
    """结果全不相关 → 按无结果处理，并留 retrieval.relevance 审计。"""
    from rt import audit
    from rt.materials import MaterialsPool

    pool = MaterialsPool(str(tmp_path))

    async def fake_search(query, engine, cfg, _transport=None):
        return [{"title": "南京人事考试网", "url": "https://www.njrsks.net/",
                 "snippet": "人事考试"}]

    monkeypatch.setattr(R, "web_search", fake_search)
    block = await R.run_retrievals(
        ["structlog stdlib"], {"search_engine": "bing",
                              "search_engine_fallback": "baidu"}, pool=pool)
    assert "（无结果）" in block
    assert "njrsks" not in block
    with open(os.path.join(str(tmp_path), audit.FILE_NAME), encoding="utf-8") as f:
        log = f.read()
    assert "retrieval.relevance" in log


def test_pick_engines_prefers_tavily_when_available():
    """Tavily 有 key 时排最前，免费站兜底。"""
    assert R.pick_engines("词向量", "baidu", "google", tavily=True) == [
        "tavily", "baidu", "google"]
    assert R.pick_engines("structlog", "baidu", "google", tavily=True) == [
        "tavily", "bing", "baidu"]
    assert R.pick_engines("词向量", "baidu", "google", tavily=False)[0] == "baidu"


def test_is_relevant_ignores_site_operator():
    """site: 是引擎语法，不参与重合判断（定向搜索不被误杀）。"""
    assert R.is_relevant("site:github.com asyncio taskgroup",
                         {"title": "asyncio TaskGroup", "url": "https://github.com/python/cpython",
                          "snippet": "task group"})
    assert R.is_relevant("site:github.com python",
                         {"title": "CPython", "url": "https://github.com/python/cpython",
                          "snippet": "python"})


@pytest.mark.asyncio
async def test_tavily_used_first_when_key_present(tmp_path, monkeypatch):
    from rt.materials import MaterialsPool

    monkeypatch.setenv("TAVILY_API_KEY", "tvly-fake")
    pool = MaterialsPool(str(tmp_path))
    called = []

    async def fake_search(query, engine, cfg, _transport=None):
        called.append(engine)
        return [{"title": "qwen3 最新", "url": "https://e.com/q", "snippet": "s"}]

    monkeypatch.setattr(R, "web_search", fake_search)
    await R.run_retrievals(["qwen3 最新"], {"search_engine": "bing"}, pool=pool)
    assert called == ["tavily"]
    with open(os.path.join(str(tmp_path), "00-audit.log"), encoding="utf-8") as f:
        assert "Tavily 已配置" in f.read()


@pytest.mark.asyncio
async def test_empty_result_not_pooled(tmp_path, monkeypatch):
    """无结果不入池：避免下次同词命中「池中已有」的空块。"""
    from rt.materials import MaterialsPool

    pool = MaterialsPool(str(tmp_path))

    async def fake_search(query, engine, cfg, _transport=None):
        return []

    monkeypatch.setattr(R, "web_search", fake_search)
    await R.run_retrievals(["检索词"], {"search_engine": "bing",
                                      "search_engine_fallback": "baidu"}, pool=pool)
    assert not pool.has("retrieve:检索词")


def test_domain_allowed_exact_and_subdomain():
    pats = ["github.com", "readthedocs.io", "cnblogs.com"]
    assert R.domain_allowed("https://github.com/python/cpython", pats)
    assert R.domain_allowed("https://docs.python.org/3/", ["docs.python.org"])
    assert R.domain_allowed("https://structlog.readthedocs.io/en/stable/", pats)
    assert R.domain_allowed("https://www.cnblogs.com/x/p/1.html", pats)
    assert not R.domain_allowed("https://www.njrsks.net/", pats)
    assert not R.domain_allowed("https://github.com.evil.com/x", pats)
    assert R.domain_allowed("https://anything.example/", [])


@pytest.mark.asyncio
async def test_run_retrievals_drops_off_whitelist(tmp_path, monkeypatch):
    """指定站点后：白名单外结果丢弃并审计，白名单内保留。"""
    from rt import audit
    from rt.materials import MaterialsPool

    pool = MaterialsPool(str(tmp_path))

    async def fake_search(query, engine, cfg, _transport=None):
        return [{"title": "structlog stdlib", "url": "https://structlog.readthedocs.io/x",
                 "snippet": "structlog stdlib"},
                {"title": "structlog stdlib 热榜", "url": "https://www.bilibili.com/v/1",
                 "snippet": "structlog stdlib"}]

    monkeypatch.setattr(R, "web_search", fake_search)
    block = await R.run_retrievals(
        ["structlog stdlib"], {"search_engine": "bing",
                              "search_domains": ["readthedocs.io"]}, pool=pool)
    assert "readthedocs.io" in block
    assert "bilibili" not in block
    with open(os.path.join(str(tmp_path), audit.FILE_NAME), encoding="utf-8") as f:
        assert "retrieval.whitelist" in f.read()


@pytest.mark.asyncio
async def test_web_search_unknown_engine_fail_closed_with_hint():
    """未知引擎 fail-closed，且报错给出可用引擎清单（可执行提示）。"""
    with pytest.raises(R.RetrievalError) as ei:
        await R.web_search("q", "no-such-engine", {})
    msg = str(ei.value)
    assert "no-such-engine" in msg
    for name in R.SEARCH_ADAPTERS:
        assert name in msg


def test_search_adapters_share_one_contract():
    """插拔契约：每个适配器都是 async(query, cfg, _transport=None)。"""
    import inspect
    for name, fn in R.SEARCH_ADAPTERS.items():
        assert inspect.iscoroutinefunction(fn), name
        params = inspect.signature(fn).parameters
        assert {"query", "cfg", "_transport"} <= set(params), name
        assert params["_transport"].default is None, name


@pytest.mark.asyncio
async def test_run_retrievals_empty_result_fallback_audited(tmp_path, monkeypatch):
    """空结果换引擎也是降级：reason 必须区别于「引擎异常降级」。"""
    from rt import audit
    from rt.materials import MaterialsPool

    pool = MaterialsPool(str(tmp_path))

    async def fake_search(query, engine, cfg, _transport=None):
        if engine == "baidu":
            return []
        return [{"title": f"{query} 结果", "url": "https://e.com/1", "snippet": "S"}]

    monkeypatch.setattr(R, "web_search", fake_search)
    block = await R.run_retrievals(
        ["检索词"], {"search_engine": "baidu", "search_engine_fallback": "google"},
        pool=pool)
    assert "https://e.com/1" in block

    with open(os.path.join(str(tmp_path), audit.FILE_NAME), encoding="utf-8") as f:
        lines = [ln for ln in f if ln.strip()]
    assert len(lines) == 1
    assert "cause=empty" in lines[0] and "空结果换引擎" in lines[0]
    assert "引擎异常降级" not in lines[0]      # 两类原因不得混写


@pytest.mark.asyncio
async def test_baidu_adapter_sends_real_ua():
    """升级项2：百度适配器也换真实 UA（防反爬基础卫生）。"""
    async def handler(request):
        assert "Chrome" in request.headers.get("user-agent", "")
        return httpx.Response(200, text="<h3>结果</h3>")
    transport = httpx.MockTransport(handler)
    cfg = {"fetch_timeout_seconds": 1, "domain_whitelist": []}
    await R._baidu_search("python", cfg, _transport=transport)


@pytest.mark.asyncio
async def test_web_fetch_size_cap_multibyte_bytes():
    """fetch_max_bytes 按字节计：多字节 UTF-8 内容编码回 UTF-8 后不得超限。"""
    def handler(request):
        return httpx.Response(200, text="甲" * 1000)  # 1000 字符 = 3000 字节
    transport = httpx.MockTransport(handler)
    cfg = {"fetch_timeout_seconds": 1, "fetch_max_bytes": 100, "domain_whitelist": []}
    out = await R.web_fetch("https://example.com/cn", cfg, _transport=transport)
    assert len(out.encode("utf-8")) <= 100


@pytest.mark.asyncio
async def test_web_fetch_redirect_off_whitelist_rejected():
    """M4：白名单内站点 302 到白名单外域名——逐跳校验，必须拒绝。"""
    def handler(request):
        return httpx.Response(302, headers={"location": "https://evil.com/x"})
    transport = httpx.MockTransport(handler)
    cfg = {"fetch_timeout_seconds": 1, "fetch_max_bytes": 100,
           "domain_whitelist": ["example.com"]}
    with pytest.raises(R.RetrievalError):
        await R.web_fetch("https://example.com/a", cfg, _transport=transport)


@pytest.mark.asyncio
async def test_web_fetch_redirect_on_whitelist_followed():
    """白名单内合法跳转仍可用：example.com → docs.example.com 全在白名单。"""
    def handler(request):
        if request.url.host == "example.com":
            return httpx.Response(302, headers={"location": "https://docs.example.com/x"})
        return httpx.Response(200, text="ok")
    transport = httpx.MockTransport(handler)
    cfg = {"fetch_timeout_seconds": 1, "fetch_max_bytes": 100,
           "domain_whitelist": ["example.com", "docs.example.com"]}
    out = await R.web_fetch("https://example.com/a", cfg, _transport=transport)
    assert out == "ok"


@pytest.mark.asyncio
async def test_web_fetch_streaming_stops_early():
    """M4：流式边读边截——输出不超限，且未读完整响应（提前终止）。"""
    consumed = {"n": 0}

    async def gen():
        for _ in range(20):
            consumed["n"] += 1
            yield b"x" * 1000

    def handler(request):
        return httpx.Response(200, content=gen())

    transport = httpx.MockTransport(handler)
    cfg = {"fetch_timeout_seconds": 1, "fetch_max_bytes": 100, "domain_whitelist": []}
    out = await R.web_fetch("https://example.com/big", cfg, _transport=transport)
    assert len(out.encode("utf-8")) <= 100
    assert consumed["n"] < 20  # 只消费到截断点，未读完整个响应


def test_parse_fetch():
    text = "先[FETCH] https://docs.python.org/3/library/asyncio.html 再说"
    assert R.parse_fetch(text) == ["https://docs.python.org/3/library/asyncio.html"]
    assert R.parse_fetch("没有标记") == []
    assert R.parse_fetch("[FETCH]  ") == []  # 无 URL 不解析


def test_parse_fetch_queries_with_focus():
    """升级项5：渐进式披露——[FETCH] <URL> <关注词> 解析出 (url, focus)。"""
    assert R.parse_fetch_queries("[FETCH] https://a.com/x 线程安全") == \
        [("https://a.com/x", "线程安全")]
    assert R.parse_fetch_queries("[FETCH] https://a.com/x") == \
        [("https://a.com/x", "")]
    assert R.parse_fetch_queries("无标记") == []


@pytest.mark.asyncio
async def test_run_fetch_full_content_and_failure_nonfatal(monkeypatch):
    """[FETCH] 回贴全文（非二次摘要）；失败 URL 回贴失败行、不致命。"""
    async def fake_web_fetch(url, cfg, _transport=None):
        if "good" in url:
            return "全文内容" * 10
        raise R.RetrievalError("域名不在白名单: evil.com")

    monkeypatch.setattr(R, "web_fetch", fake_web_fetch)
    cfg = {"fetch_timeout_seconds": 1, "fetch_max_bytes": 1000,
           "domain_whitelist": []}
    block = await R.run_fetch(["https://good.com/a", "https://evil.com/b"], cfg)
    assert "仅作参考" in block
    assert "全文内容" in block                  # 全文回贴
    assert "抓取失败" in block and "evil.com" in block  # 失败不致命


def test_parse_readfile():
    text = "看下配置。\n[READFILE] docs/design.md\n继续说。"
    assert R.parse_readfile(text) == ["docs/design.md"]
    assert R.parse_readfile("没有标记") == []
    assert R.parse_readfile("[READFILE]  ") == []  # 无路径不解析


@pytest.mark.asyncio
async def test_read_file_within_root(tmp_path):
    f = tmp_path / "note.md"
    f.write_text("文件内容", encoding="utf-8")
    cfg = {"file_roots": [str(tmp_path)], "file_max_bytes": 1000}
    out = await R.read_file(str(f), cfg)
    assert out == "文件内容"


@pytest.mark.asyncio
async def test_read_file_outside_root_rejected(tmp_path):
    root = tmp_path / "sub"
    root.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("s", encoding="utf-8")
    cfg = {"file_roots": [str(root)], "file_max_bytes": 1000}
    with pytest.raises(R.RetrievalError):
        await R.read_file(str(outside), cfg)


@pytest.mark.asyncio
async def test_read_file_disabled_when_no_roots(tmp_path):
    cfg = {"file_roots": [], "file_max_bytes": 1000}
    with pytest.raises(R.RetrievalError):
        await R.read_file(str(tmp_path / "a.md"), cfg)


@pytest.mark.asyncio
async def test_read_file_secret_blocked(tmp_path):
    f = tmp_path / ".env"
    f.write_text("SECRET=1", encoding="utf-8")
    cfg = {"file_roots": [str(tmp_path)], "file_max_bytes": 1000}
    with pytest.raises(R.RetrievalError):
        await R.read_file(str(f), cfg)


@pytest.mark.asyncio
async def test_run_readfiles_failure_nonfatal(tmp_path):
    good = tmp_path / "good.md"
    good.write_text("好内容", encoding="utf-8")
    cfg = {"file_roots": [str(tmp_path)], "file_max_bytes": 1000}
    block = await R.run_readfiles([str(good), str(tmp_path / "missing.md")], cfg)
    assert "好内容" in block
    assert "读取失败" in block  # 失败路径不致命，回贴失败行


@pytest.mark.asyncio
async def test_run_fetch_pool_dedup_and_reply_cap(tmp_path, monkeypatch):
    """走池：同 URL 二次请求不重抓；回贴受 fetch_reply_max_chars 上限。"""
    from rt.materials import MaterialsPool
    fetched = {"n": 0}

    async def fake_web_fetch(url, cfg, _transport=None):
        fetched["n"] += 1
        return "X" * 100

    monkeypatch.setattr(R, "web_fetch", fake_web_fetch)
    pool = MaterialsPool(str(tmp_path))
    cfg = {"fetch_timeout_seconds": 1, "fetch_max_bytes": 1000,
           "domain_whitelist": [], "fetch_reply_max_chars": 20}
    b1 = await R.run_fetch(["https://a.com/x"], cfg, pool=pool)
    b2 = await R.run_fetch(["https://a.com/x"], cfg, pool=pool)
    assert fetched["n"] == 1                    # 同 URL 只抓一次（去重）
    assert "池中已有" in b2                      # 二次复用池
    assert "X" * 20 in b1 and "X" * 21 not in b1  # 回贴瘦身到 fetch_reply_max_chars
    assert pool.has("fetch:https://a.com/x")


@pytest.mark.asyncio
async def test_run_fetch_summarize_large_content(tmp_path, monkeypatch):
    """升级项5：超阈值抓取内容先用 LLM 压缩成要点再回贴；池存全文+摘要。"""
    from rt.materials import MaterialsPool
    summarized = {"n": 0}

    async def fake_web_fetch(url, cfg, _transport=None):
        return "内容" * 3000  # 6000 字符 > 阈值

    async def fake_summarize(text):
        summarized["n"] += 1
        return "（要点）核心事实 ABC"

    monkeypatch.setattr(R, "web_fetch", fake_web_fetch)
    pool = MaterialsPool(str(tmp_path))
    cfg = {"fetch_timeout_seconds": 1, "fetch_max_bytes": 100000,
           "domain_whitelist": [], "fetch_reply_max_chars": 3000,
           "fetch_summarize_min_chars": 3000}
    block = await R.run_fetch(["https://a.com/x"], cfg, pool=pool,
                              summarize=fake_summarize)
    assert summarized["n"] == 1
    assert "（要点）核心事实 ABC" in block
    assert "来源： https://a.com/x" in block  # 判定三行：结论/事实 + 来源（引擎补）
    assert "再次 [FETCH]" not in block  # 回贴不再怂恿继续抓取（防过度检索）
    assert pool.get_summary("fetch:https://a.com/x") == "（要点）核心事实 ABC"


@pytest.mark.asyncio
async def test_run_fetch_skip_summarize_small(tmp_path, monkeypatch):
    """升级项5：小内容不摘要（省一次调用），直接回贴截断内容。"""
    from rt.materials import MaterialsPool
    summarized = {"n": 0}

    async def fake_web_fetch(url, cfg, _transport=None):
        return "小内容"

    async def fake_summarize(text):
        summarized["n"] += 1
        return "要点"

    monkeypatch.setattr(R, "web_fetch", fake_web_fetch)
    pool = MaterialsPool(str(tmp_path))
    cfg = {"fetch_timeout_seconds": 1, "fetch_max_bytes": 100000,
           "domain_whitelist": [], "fetch_reply_max_chars": 3000,
           "fetch_summarize_min_chars": 3000}
    block = await R.run_fetch(["https://a.com/x"], cfg, pool=pool,
                              summarize=fake_summarize)
    assert summarized["n"] == 0
    assert "小内容" in block


@pytest.mark.asyncio
async def test_run_fetch_pool_hit_serves_summary(tmp_path, monkeypatch):
    """升级项5：池命中复用摘要，不再抓取也不再摘要。"""
    from rt.materials import MaterialsPool
    fetched = {"n": 0}

    async def fake_web_fetch(url, cfg, _transport=None):
        fetched["n"] += 1
        return "内容" * 3000

    async def fake_summarize(text):
        return "（要点）关键结论"

    monkeypatch.setattr(R, "web_fetch", fake_web_fetch)
    pool = MaterialsPool(str(tmp_path))
    cfg = {"fetch_timeout_seconds": 1, "fetch_max_bytes": 100000,
           "domain_whitelist": [], "fetch_reply_max_chars": 3000,
           "fetch_summarize_min_chars": 3000}
    b1 = await R.run_fetch(["https://a.com/x"], cfg, pool=pool,
                           summarize=fake_summarize)
    b2 = await R.run_fetch(["https://a.com/x"], cfg, pool=pool,
                           summarize=fake_summarize)
    assert fetched["n"] == 1
    assert "（要点）关键结论" in b2 and "池中已有" in b2
    assert "来源： https://a.com/x" in b2  # 复用摘要同样带来源行


@pytest.mark.asyncio
async def test_run_fetch_pool_hit_drill_down_by_focus(tmp_path, monkeypatch):
    """升级项5：池命中 + 关注词 → 按关注点定位返回正文段落（渐进式下钻）。"""
    from rt.materials import MaterialsPool
    fetched = {"n": 0}

    async def fake_web_fetch(url, cfg, _transport=None):
        fetched["n"] += 1
        return ("无关段落。\n" * 30 +
                "核心：这里讲线程安全的具体机制（GIL 释放、锁、并发安全）。\n" +
                "无关段落。\n" * 30)

    async def fake_summarize(text):
        return "（要点）摘要"

    monkeypatch.setattr(R, "web_fetch", fake_web_fetch)
    pool = MaterialsPool(str(tmp_path))
    cfg = {"fetch_timeout_seconds": 1, "fetch_max_bytes": 100000,
           "domain_whitelist": [], "fetch_reply_max_chars": 5000,
           "fetch_summarize_min_chars": 3000}
    b1 = await R.run_fetch(["https://a.com/x"], cfg, pool=pool,
                           summarize=fake_summarize)
    b2 = await R.run_fetch([("https://a.com/x", "线程安全")], cfg, pool=pool,
                           summarize=fake_summarize)
    assert fetched["n"] == 1                       # 下钻不重抓
    assert "线程安全" in b2 and "按关注点定位" in b2
    assert "（要点）摘要" not in b2                 # 下钻返回正文段落而非摘要


@pytest.mark.asyncio
async def test_run_fetch_summarize_failure_falls_back(tmp_path, monkeypatch):
    """升级项5：摘要失败（异常）回退为截断回贴，不致命。"""
    from rt.materials import MaterialsPool

    async def fake_web_fetch(url, cfg, _transport=None):
        return "内容" * 3000

    async def bad_summarize(text):
        raise RuntimeError("摘要服务失败")

    monkeypatch.setattr(R, "web_fetch", fake_web_fetch)
    pool = MaterialsPool(str(tmp_path))
    cfg = {"fetch_timeout_seconds": 1, "fetch_max_bytes": 100000,
           "domain_whitelist": [], "fetch_reply_max_chars": 100,
           "fetch_summarize_min_chars": 3000}
    block = await R.run_fetch(["https://a.com/x"], cfg, pool=pool,
                              summarize=bad_summarize)
    assert "内容" in block  # 回退为截断回贴


@pytest.mark.asyncio
async def test_run_readfiles_pool_dedup(tmp_path):
    """走池：同文件二次请求不重读；回贴瘦身。"""
    from rt.materials import MaterialsPool
    f = tmp_path / "a.md"
    f.write_text("文件内容", encoding="utf-8")
    pool = MaterialsPool(str(tmp_path))
    cfg = {"file_roots": [str(tmp_path)], "file_max_bytes": 1000,
           "fetch_reply_max_chars": 20}
    b1 = await R.run_readfiles([str(f)], cfg, pool=pool)
    b2 = await R.run_readfiles([str(f)], cfg, pool=pool)
    assert "文件内容" in b1
    assert "池中已有" in b2
    assert pool.has("readfile:" + os.path.realpath(str(f)))


@pytest.mark.asyncio
async def test_run_retrievals_pool_dedup(tmp_path):
    """走池：同关键词二次请求不重搜；二次复用池块。"""
    from rt.materials import MaterialsPool
    searched = {"n": 0}

    async def fake_search(query, cfg, _transport=None):
        searched["n"] += 1
        return [{"title": f"t-{query}", "url": "https://e.com/1", "snippet": "s"}]

    orig = R.SEARCH_ADAPTERS["baidu"]
    R.SEARCH_ADAPTERS["baidu"] = fake_search
    try:
        pool = MaterialsPool(str(tmp_path))
        cfg = {"search_engine": "baidu", "fetch_timeout_seconds": 1,
               "fetch_max_bytes": 100, "domain_whitelist": []}
        b1 = await R.run_retrievals(["异步"], cfg, pool=pool)
        b2 = await R.run_retrievals(["异步"], cfg, pool=pool)
        assert searched["n"] == 1
        assert "池中已有" in b2
        assert pool.has("retrieve:异步")
    finally:
        R.SEARCH_ADAPTERS["baidu"] = orig


TAVILY_RESPONSE = {
    "query": "python asyncio",
    "results": [
        {"title": "asyncio — Asynchronous I/O",
         "url": "https://docs.python.org/3/library/asyncio.html",
         "content": "Source code: Lib/asyncio/"},
        {"title": "Python 3.13 asyncio 教程",
         "url": "https://example.com/2",
         "content": "摘要内容"},
    ],
}


@pytest.mark.asyncio
async def test_tavily_search_posts_and_maps(monkeypatch):
    """升级项3：tavily 适配器 POST api.tavily.com，body 含 api_key/query/max_results=5，
    正常响应映射为 title/url/snippet。"""
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")
    seen = {}

    def handler(request):
        seen["method"] = request.method
        seen["url"] = str(request.url)
        seen["json"] = json.loads(request.content)
        return httpx.Response(200, json=TAVILY_RESPONSE)

    transport = httpx.MockTransport(handler)
    cfg = {"fetch_timeout_seconds": 1}
    results = await R._tavily_search("python asyncio", cfg, _transport=transport)
    assert seen["method"] == "POST"
    assert seen["url"] == "https://api.tavily.com/search"
    assert seen["json"]["api_key"] == "test-key"     # key 从 env 注入，不硬编码
    assert seen["json"]["query"] == "python asyncio"
    assert seen["json"]["max_results"] == 5
    assert seen["json"]["search_depth"] == "basic"
    assert results[0]["title"] == "asyncio — Asynchronous I/O"
    assert results[0]["url"] == "https://docs.python.org/3/library/asyncio.html"
    assert results[0]["snippet"] == "Source code: Lib/asyncio/"
    assert results[1]["title"] == "Python 3.13 asyncio 教程"
    assert results[1]["snippet"] == "摘要内容"


@pytest.mark.asyncio
async def test_tavily_search_no_key_raises(monkeypatch):
    """升级项3：配置门控——env 无 TAVILY_API_KEY → RetrievalError（无 key 不启用）。"""
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    with pytest.raises(R.RetrievalError, match="TAVILY_API_KEY"):
        await R._tavily_search("python", {"fetch_timeout_seconds": 1})


@pytest.mark.asyncio
async def test_tavily_search_network_error_propagates(monkeypatch):
    """升级项3：网络异常向上抛（供 run_retrievals 的 try/except 兜底，不吞）。"""
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")

    def handler(request):
        raise httpx.ConnectError("connection refused", request=request)

    transport = httpx.MockTransport(handler)
    cfg = {"fetch_timeout_seconds": 1}
    with pytest.raises(httpx.ConnectError):
        await R._tavily_search("python", cfg, _transport=transport)


def test_tavily_registered_in_adapters():
    """升级项3：tavily 注册进 SEARCH_ADAPTERS（影子评测经 web_search 显式调用），
    但 run_retrievals 默认引擎/fallback 不变。"""
    assert "tavily" in R.SEARCH_ADAPTERS
    assert R.SEARCH_ADAPTERS["tavily"] is R._tavily_search
