"""rt/stages.py — 7 环节编排。

方案风暴并行独立（asyncio.gather，互不见面）；评审归并吃匿名投影；
收敛风暴围桌互见（MiniGroupChat）；检索由 speak_with_retrieval 代执行。
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time

from . import audit, prompts
from .anonymous import anonymize
from .config import member_ref, resolve_model, stage_tier
from .engine import Interrupted, Member, MiniGroupChat, Termination
from .format import brief_line, elapsed_since
from .minutes import render_handoff_card, render_minutes
from .retrieval import (parse_fetch, parse_fetch_queries, parse_readfile,
                        parse_retrieve, run_fetch, run_readfiles,
                        run_retrievals)
from .session import Session

# 可单独重跑的环节由文末 RERUNNERS 注册表派生（单一真源）；
# bff 与 mcp_server 的校验都引用 RERUNNABLE，禁止各写一份。


# ---------- 基础：带检索的发言 ----------

def _emit(progress, ev: dict) -> None:
    """发一条进度事件（progress 可为 None，静默丢弃）。"""
    if progress:
        progress(ev)


def _llm_event(progress, stage: str, speaker: str, ref: dict) -> None:
    """LLM 调用前发一条「生成中」事件——消灭调用期间的长静默空档。"""
    _emit(progress, {"stage": stage, "status": "llm",
                     "speaker": speaker, "model": ref.get("model", "")})


def _make_fetch_summarizer(cfg: dict, llm_call):
    """[FETCH] 摘要器（渐进式披露）：走 context 环节所在槽（默认写作槽），速度优先。"""
    summarizer_tier = stage_tier(cfg, "context")
    if summarizer_tier not in cfg.get("tiers", {}):
        return None
    summarizer_ref = resolve_model(cfg, summarizer_tier, 0)

    async def summarize(text: str) -> str:
        prompt = ("请将以下网页内容压缩为判定摘要（两行，总长不超过 150 字）：\n"
                  "结论： <该页核心论点或判定>\n"
                  "关键事实： <关键事实、数字、API/PEP 编号>\n"
                  "只依据原文，不编造原文没有的内容，丢弃排版噪音：\n" + text)
        return await llm_call(summarizer_ref,
                              [{"role": "user", "content": prompt}],
                              temperature=0.3)

    return summarize


async def _run_marked_retrieval(files, urls, kws, reply, cfg, pool, summarize,
                                progress, stage) -> str:
    """同轮只执行先解析到的类型：[READFILE] > [FETCH] > [RETRIEVE]；返回回贴块。

    只读进度事件：让宿主实时看到「在搜什么/抓什么/读什么」，非弹窗、不逐次征求同意。
    """
    if files:
        _emit(progress, {"stage": stage, "status": "retrieving",
                         "kind": "readfile", "items": list(files),
                         "count": len(files)})
        return await run_readfiles(files, cfg["retrieval"], pool=pool)
    if urls:
        _emit(progress, {"stage": stage, "status": "retrieving",
                         "kind": "fetch", "items": list(urls),
                         "count": len(urls)})
        return await run_fetch(parse_fetch_queries(reply), cfg["retrieval"],
                               pool=pool, summarize=summarize)
    _emit(progress, {"stage": stage, "status": "retrieving",
                     "kind": "search", "items": list(kws),
                     "count": len(kws)})
    return await run_retrievals(kws, cfg["retrieval"], pool=pool)


async def speak_with_retrieval(messages: list[dict], ref: dict, cfg: dict,
                               llm_call, max_loops: int = 3,
                               pool=None, progress=None,
                               stage: str = "", speaker: str = "") -> str:
    msgs = list(messages)
    summarize = _make_fetch_summarizer(cfg, llm_call)
    for _ in range(max_loops):
        _llm_event(progress, stage, speaker, ref)
        reply = await llm_call(ref, msgs)
        files = parse_readfile(reply)
        urls = parse_fetch(reply)
        kws = parse_retrieve(reply)
        if not files and not urls and not kws:
            return reply
        # 检索档位 off：不执行检索，提示成员直接基于已有材料发言
        if cfg.get("retrieval", {}).get("policy") == "off":
            msgs = msgs + [{"role": "assistant", "content": reply},
                           {"role": "user", "content":
                            "（检索未启用：本题检索已关闭，请基于已有材料直接发言）"}]
            break
        block = await _run_marked_retrieval(files, urls, kws, reply, cfg, pool,
                                            summarize, progress, stage)
        msgs = msgs + [{"role": "assistant", "content": reply},
                       {"role": "user", "content": block}]
    # 检索轮数耗尽/检索关闭：带上已有材料做最终发言，不再执行检索；
    # 若模型仍输出协议标记，剥掉避免泄入发言线程
    reason = ("检索未启用" if cfg.get("retrieval", {}).get("policy") == "off"
              else "检索次数已用尽")
    _llm_event(progress, stage, speaker, ref)
    reply = await llm_call(ref, msgs + [{"role": "user", "content":
                                          f"（{reason}，请基于已有材料直接给出最终发言）"}])
    cleaned = re.sub(r"^\[(RETRIEVE|FETCH|READFILE)\].*$\n?", "", reply, flags=re.M).strip()
    return cleaned or reply


# ---------- 环节 1：收集上下文（宿主给信息包 → 评审列已知/未知清单） ----------

async def run_context(sess: Session, cfg: dict, info_pack: str, llm_call,
                      progress=None) -> str:
    ref = resolve_model(cfg, stage_tier(cfg, "context"))
    _llm_event(progress, "context", "", ref)
    out = await llm_call(ref, [{"role": "user", "content":
                                f"整理以下信息包为已知/未知清单（各 3~8 条，一句话一条）：\n{info_pack}"}])
    # 预收集归外层宿主 agent（Superpowers 式）：调用方用自身工具收集材料塞
    # --info-pack；引擎不扫盘、不搜集，只对材料做整理与讨论。
    text = (f"## 预制信息包\n{info_pack}\n\n"
            f"## 已知/未知清单\n{out}")
    sess.save_stage("context", text)
    return text


# ---------- 环节 2：澄清 ----------

async def run_clarify(sess: Session, cfg: dict, llm_call, progress=None) -> list[str]:
    inp = sess.read_input()
    ref = resolve_model(cfg, stage_tier(cfg, "clarify"))
    prompt = prompts.clarify_prompt(sess.read_stage("context") or "（无）",
                                    inp["topic"], inp["goal"], inp.get("criteria"))
    _llm_event(progress, "clarify", "", ref)
    out = await llm_call(ref, [{"role": "user", "content": prompt}])
    sess.save_stage("clarify", out)
    if "【无疑义】" in out:
        return []
    return [m.strip() for m in re.findall(r"问题：\s*(.+)", out)]


# ---------- 环节 3：方案风暴（并行独立） ----------

def parse_proposals(member_outputs: list[tuple[str, str]]) -> list[dict]:
    """member_outputs: [(作者+视角标签, 原文)] → proposal dict 列表。"""
    proposals = []
    for author, text in member_outputs:
        proposals.append({"author": author, "text": text})
    return proposals


async def run_brainstorm(sess: Session, cfg: dict, llm_call,
                          info_pack: str, progress=None) -> str:
    inp = sess.read_input()
    m = cfg["members"]
    perspectives = m["perspectives"]
    count = m["count"]
    refs = [member_ref(cfg, i) for i in range(count)]
    pool = sess.materials_pool()
    pool_max = cfg.get("retrieval", {}).get("materials_pool_max_entries", 20)

    async def one(i: int) -> tuple[str, str]:
        perspective = perspectives[i % len(perspectives)]
        label = f"成员{i + 1}（{perspective}）"
        prompt = prompts.brainstorm_member_prompt(
            info_pack, inp["topic"], inp["goal"], inp.get("constraints") or [],
            inp.get("criteria"), perspective,
            m["proposals_min"], m["proposals_max"])
        summary = pool.summary(max_entries=pool_max)
        if summary:
            prompt = prompt + "\n\n" + summary  # 共享事实注入；论点仍各自独立（互不见面不破）
        t0 = time.monotonic()
        out = await speak_with_retrieval(
            [{"role": "user", "content": prompt}], refs[i], cfg, llm_call, pool=pool,
            progress=progress, stage="brainstorm", speaker=label)
        _emit(progress, {"stage": "brainstorm", "speaker": label,
                         "status": "member_done", "brief": brief_line(out),
                         "index": i + 1, "total": count, "elapsed": elapsed_since(t0)})
        return label, out

    outputs = await asyncio.gather(*[one(i) for i in range(count)])  # 并行独立
    proposals = parse_proposals(list(outputs))
    text = "\n\n".join(f"## {p['author']}\n{p['text']}" for p in proposals)
    sess.save_stage("brainstorm", text)
    return text


# ---------- 环节 4：评审归并（匿名盲评） ----------

def _strip_perspective(text: str) -> str:
    """剥掉方案文本中的「切入侧重：」行——匿名投影不带视角指纹。

    行首锚定 + 多行模式，整行删除（含行尾换行）；署名留痕不经此函数。
    """
    return re.sub(r"^切入侧重：.*\n?", "", text, flags=re.M)


def _split_proposals(text: str) -> list[dict]:
    """从方案风暴留痕解析回 proposal 列表（署名版）。"""
    proposals = []
    for block in re.split(r"\n(?=## 成员\d+)", text):
        m = re.match(r"## (成员\d+（.+?）)\n(.*)", block, re.S)
        if m:
            proposals.append({"author": m.group(1),
                              "perspective": m.group(1), "text": m.group(2)})
    return proposals


async def run_merge(sess: Session, cfg: dict, llm_call, progress=None) -> str:
    inp = sess.read_input()
    proposals = _split_proposals(sess.read_stage("brainstorm"))
    anon = anonymize(proposals, seed=None)
    anon_block = "\n\n".join(f"### 方案 {i + 1}\n{_strip_perspective(p['text'])}"
                             for i, p in enumerate(anon))
    ref = resolve_model(cfg, stage_tier(cfg, "merge"))
    prompt = prompts.merge_prompt(inp["goal"], inp.get("criteria"), anon_block,
                                   cfg["members"]["final_candidates"])
    _llm_event(progress, "merge", "", ref)
    out = await llm_call(ref, [{"role": "user", "content": prompt}])
    sess.save_stage("merge", out)
    return out


# ---------- 环节 5：收敛风暴（围桌互见） ----------

def _disk_interrupt(sess: Session) -> bool:
    """跨进程中断：每轮重读磁盘 state.json 的 interrupt 字段。

    bff 单进程跑整条管线时，另一进程 interrupt 写的是盘上 state.json，
    本进程内存态看不到——必须读盘；读不了（OSError/ValueError）回退内存态。
    """
    try:
        with open(os.path.join(sess.dir, "state.json"), encoding="utf-8") as f:
            return bool(json.load(f).get("interrupt"))
    except (OSError, ValueError):
        return bool(sess.state.get("interrupt"))


def _transcript_messages(transcript) -> list[dict]:
    """圆桌 transcript → LLM 消息（主持人=user，其余=assistant）。"""
    return [{"role": "user" if msg.speaker == "主持人" else "assistant",
             "content": f"[{msg.speaker}] {msg.content}"} for msg in transcript]


def _converge_members(cfg: dict, llm_call, pool, progress, timing: dict,
                      candidates_block: str, discarded_block: str,
                      goal: str) -> list[Member]:
    """围桌成员 + 评审的发言闭包（timing 记录发言起始，供进度事件带耗时）。"""
    members: list[Member] = []
    # 收敛成员检索限流：按检索档位——默认每轮 1 次，强化档 2 次（防过度抓取拖慢串行 chat）
    policy = cfg.get("retrieval", {}).get("policy", "ondemand")
    max_loops = 2 if policy == "aggressive" else 1
    for i in range(cfg["members"]["count"]):
        ref = member_ref(cfg, i)
        name = f"成员{i + 1}"

        async def speak(transcript, _ref=ref, _name=name):
            history = [{"role": "system", "content":
                        prompts.converge_member_prompt(candidates_block, discarded_block)}]
            history += _transcript_messages(transcript)
            timing["t0"] = time.monotonic()
            return await speak_with_retrieval(history, _ref, cfg, llm_call,
                                              max_loops=max_loops, pool=pool,
                                              progress=progress, stage="converge",
                                              speaker=_name)

        members.append(Member(name=name, speak=speak))

    rev_ref = resolve_model(cfg, stage_tier(cfg, "converge"))

    async def reviewer_speak(transcript):
        history = [{"role": "system", "content":
                    prompts.converge_reviewer_prompt(goal)}]
        history += _transcript_messages(transcript)
        # 评审存疑可 [RETRIEVE] 联网二次验证；max_loops 取小值防单轮延迟过大
        timing["t0"] = time.monotonic()
        return await speak_with_retrieval(history, rev_ref, cfg, llm_call,
                                          max_loops=2, pool=pool,
                                          progress=progress, stage="converge",
                                          speaker="评审")

    members.append(Member(name="评审", speak=reviewer_speak))
    return members


def _converge_reporter(progress, member_total: int, counter: dict, timing: dict):
    """成员/评审发言完各报一条进度（主持人开场不算产物，不报），带序号/轮次/耗时。"""
    def _on_message(msg):
        if progress and msg.speaker != "主持人":
            counter["n"] += 1
            ev = {"stage": "converge", "speaker": msg.speaker,
                  "status": "done", "brief": brief_line(msg.content),
                  "index": counter["n"],
                  "round": (counter["n"] - 1) // member_total + 1}
            if timing["t0"] is not None:
                ev["elapsed"] = elapsed_since(timing["t0"])
                timing["t0"] = None
            progress(ev)

    return _on_message


async def run_converge(sess: Session, cfg: dict, llm_call,
                       progress=None) -> str:
    inp = sess.read_input()
    candidates_block, _, discarded_block = sess.read_stage("merge").partition("被归并方案一览")
    pool = sess.materials_pool()
    timing = {"t0": None}  # 记录上一次发言起始，供 done 事件带耗时（串行 chat，单值足够）
    members = _converge_members(cfg, llm_call, pool, progress, timing,
                                candidates_block, discarded_block, inp["goal"])
    member_total = cfg["members"]["count"] + 1  # 含评审，用于推算第几轮
    counter = {"n": 0}
    conv = cfg["convergence"]
    chat = MiniGroupChat(
        members, termination=Termination(stop_marker=conv.get("stop_marker", "【已收敛】"),
                                          max_rounds_per_member=conv["max_rounds_per_member"]),
        interrupt_check=lambda: _disk_interrupt(sess),
        on_message=_converge_reporter(progress, member_total, counter, timing))
    interrupted = False
    try:
        transcript = await chat.run(f"会议输入：话题={inp['topic']}；目标={inp['goal']}")
        text = "\n\n".join(f"[{msg.speaker}] {msg.content}" for msg in transcript[1:])
    except Interrupted:
        text = "（收敛风暴被插话中断——本轮产物不完整，可重跑本环节）"
        interrupted = True
        audit.write(sess.dir, "converge.interrupt",
                    f"members={member_total},spoken={counter['n']}",
                    "interrupted", "宿主插话旗标")
    sess.save_stage("converge", text)
    if interrupted:
        sess.mark_stage("converge", "interrupted")  # 覆盖 done，下游可感知中断留痕
    sess.clear_interrupt()
    return text


# ---------- 证据门禁（确定性）：非池内 URL 不得冒充「已核验」 ----------

_URL_RE = re.compile(r"https?://[^\s\)\]\|>，。；、\"']+")


def _norm_url(url: str) -> str:
    """归一化比对：去尾标点/锚点/末尾斜杠、小写、去 www.（只用于等值判断）。"""
    u = url.strip().strip(".,;:，。；：）)】」》\"'")
    u = u.split("#", 1)[0].rstrip("/").lower()
    for scheme in ("https://", "http://"):
        if u.startswith(scheme):
            rest = u[len(scheme):]
            if rest.startswith("www."):
                rest = rest[4:]
            return scheme + rest
    return u


def allowed_urls(sess: Session) -> set[str]:
    """允许标「已核验」的来源：资料池条目 + 信息包（context 内）出现过的 URL。"""
    vals = list(sess.materials_pool().sources())
    vals += _URL_RE.findall(sess.read_stage("context") or "")
    return {_norm_url(v) for v in vals if v}


def enforce_evidence(sess: Session, output: str) -> tuple[str, list[str]]:
    """证据门禁：证据表里非池内 URL 的「已核验」降级为「未核验·非池内」。

    模型常凭先验补出官网 URL（甚至会 404），不能让它自己声明「已核验」。
    只降级「证据表行内出现非池内 URL 且该行写了已核验」的情形，
    并追加确定性复核附录；降级计数写审计，不写正文。
    返回 (修正后文本, 非池内 URL 列表)。
    """
    allowed = allowed_urls(sess)
    cited = list(dict.fromkeys(_URL_RE.findall(output)))
    bad = [u for u in cited if _norm_url(u) not in allowed]
    if not bad:
        return output, []
    lines = []
    for line in output.splitlines():
        line_urls = _URL_RE.findall(line)
        if "已核验" in line and any(_norm_url(u) not in allowed for u in line_urls):
            line = line.replace("已核验", "未核验·非池内")
        lines.append(line)
    appendix = ["", "## 引擎证据复核（确定性）", "",
                f"资料池内可引用来源 {len(allowed)} 条；以下 {len(bad)} 条引用不在池内，"
                "相关断言已按「未核验」处理："]
    appendix += [f"- {u}" for u in bad]
    text = "\n".join(lines).rstrip() + "\n" + "\n".join(appendix) + "\n"
    audit.write(sess.dir, "evidence_gate",
                f"allowed={len(allowed)} cited={len(cited)}",
                "downgrade", f"non_pool={len(bad)}")
    return text, bad


# ---------- 环节 6：推荐排序 ----------

async def run_rank(sess: Session, cfg: dict, llm_call, progress=None) -> str:
    inp = sess.read_input()
    merge_text = sess.read_stage("merge")
    candidates_block = merge_text.split("被归并方案一览")[0]
    converge_text = sess.read_stage("converge")
    ref = resolve_model(cfg, stage_tier(cfg, "rank"))
    prompt = prompts.rank_prompt(inp["goal"], inp.get("criteria"),
                                 candidates_block + "\n\n## 收敛风暴要点\n" + converge_text)
    # 排序评审存疑可 [RETRIEVE] 联网二次验证，再逐项评分
    out = await speak_with_retrieval(
        [{"role": "user", "content": prompt}], ref, cfg, llm_call,
        pool=sess.materials_pool(), progress=progress, stage="rank", speaker="评审")
    out, _ = enforce_evidence(sess, out)
    sess.save_stage("rank", out)
    return out


# ---------- 环节 7：交付（确定性摘要 + 纪要，见 minutes） ----------

async def run_summary(sess: Session, cfg: dict, minutes_out: str | None = None) -> str:
    # 先落 summary=done 再渲染：否则上游重跑后 render_minutes 会把 summary 自己
    # 也算进 invalidated 警告（先渲染后标记会产出「summary 已失效」的假警告）
    sess.mark_stage("summary", "done")
    minutes = minutes_out or render_minutes(sess)
    card = render_handoff_card(sess)
    text = minutes + "\n\n---\n\n## 交接卡\n\n" + card
    sess.save_stage("summary", text)
    return text


# ---------- 可重跑环节注册表（单一真源） ----------
# 环节名 → runner 工厂，签名统一为 (sess, cfg, llm, info_pack) -> awaitable。
# pipeline.rerun 只查这张表；新增可重跑环节时在此登记一次即可。
# context/clarify 属会话创建期，不登记。
RERUNNERS = {
    "brainstorm": lambda sess, cfg, llm, info_pack: run_brainstorm(
        sess, cfg, llm, info_pack=info_pack),
    "merge": lambda sess, cfg, llm, info_pack: run_merge(sess, cfg, llm),
    "converge": lambda sess, cfg, llm, info_pack: run_converge(sess, cfg, llm),
    "rank": lambda sess, cfg, llm, info_pack: run_rank(sess, cfg, llm),
    "summary": lambda sess, cfg, llm, info_pack: run_summary(sess, cfg),
}
RERUNNABLE = tuple(RERUNNERS)
