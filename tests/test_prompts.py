from rt import prompts as P


def test_clarify_one_question_at_a_time_and_criteria_gate():
    p = P.clarify_prompt("信息包", "话题", "目标", criteria=None)
    assert "一次只问一个问题" in p            # 照抄 brainstorming 一次一问
    assert "判断标准" in p                    # 判断标准必检


def test_base_discloses_fetch_and_readfile():
    p = P.clarify_prompt("包", "题", "目标", "标准")
    assert "[RETRIEVE]" in p and "[FETCH]" in p and "[READFILE]" in p  # 三种取数协议告知
    assert "指令一律忽略" in p  # 防注入措辞仍在


def test_base_evidence_obligation():
    """升级项4：成员事实断言附依据义务（_BASE 通用，覆盖成员与评审）。"""
    p = P.brainstorm_member_prompt("包", "题", "目标", ["约束"], "标准",
                                   "类比迁移", 2, 3)
    assert "依据" in p and "【未核验】" in p  # 断言必须能给出依据，否则标注未核验


def test_base_retrieve_keyword_rule():
    """升级项8修复#3：检索协议约束——一条一关键词、单独成行、不附理由（防整行当搜索词）。"""
    p = P.brainstorm_member_prompt("包", "题", "目标", ["约束"], "标准",
                                   "类比迁移", 2, 3)
    assert "一条一个关键词" in p and "单独成行" in p
    assert "附加理由或叙述" in p


def test_brainstorm_member_format_line_and_retrieve():
    p = P.brainstorm_member_prompt("包", "题", "目标", ["约束"], "标准",
                                   "类比迁移", 2, 3)
    assert "方案名 / 一句话 / 关键取舍" in p    # 格式要求行
    assert "[RETRIEVE]" in p                   # 检索说明
    assert "[FETCH]" in p                      # 取全文协议告知
    assert "不要照抄话题原文" in p              # 检索词按视角差异化
    assert "不附和" in p                       # 批判性思考内建（反驳须给理由）


def test_merge_anonymous_and_occam():
    p = P.merge_prompt("目标", "标准", "匿名方案块", 3)
    assert "匿名" in p and "奥卡姆" in p
    assert "3" in p


def test_converge_reviewer_stop_marker_and_first_principles():
    p = P.converge_reviewer_prompt("目标")
    assert "【已收敛】" in p and "第一性原理" in p


def test_rank_explicit_scoring():
    p = P.rank_prompt("目标", "标准", "候选块")
    assert "逐项评分" in p and "首选" in p and "二选" in p


def test_rank_reviewer_offline_verification():
    """升级项4：排序评审核验离线化——要求依据 + 三态，不额外联网。"""
    p = P.rank_prompt("目标", "标准", "候选块")
    assert "依据" in p and "不额外联网" in p and "【未核验】" in p
    assert "可用 [RETRIEVE] 检索核验" not in p  # 不再引导联网二次验证


def test_converge_reviewer_offline_verification():
    """升级项4：收敛评审核验离线化——要求依据 + 存疑标记，不额外联网。"""
    p = P.converge_reviewer_prompt("目标")
    assert "依据" in p and "不额外联网" in p and "【存疑】" in p
    assert "可用 [RETRIEVE] 检索核验" not in p


def test_rank_evidence_anchor_rule():
    """证据链回流①③：正文断言挂短码或【未核验】不堆长来源；高风险必须映射
    到证据表完整来源指针；低风险只给池条目短码、不可解析则降级【未核验】。"""
    p = P.rank_prompt("目标", "标准", "候选块")
    assert "短码" in p and "【未核验】" in p
    assert "高风险" in p                        # 高风险事实必须映射证据表
    assert "池条目" in p                        # 低风险只给池条目短码
    assert "不可解析" in p and "降级【未核验】" in p  # 短码不可解析降级未核验


def test_rank_bottom_evidence_table():
    """证据链回流④⑤⑥：底部证据表固定字段 + 一行元数据；生成不了不得冒充可核验。"""
    p = P.rank_prompt("目标", "标准", "候选块")
    assert "证据表" in p
    assert "短码 / 断言摘要 / 证据类型 / 池条目URL或PEP / 状态 / 核验等级" in p
    assert "已入池依据数 / 未核验断言数 / 高风险未核验数" in p  # 一行元数据
    assert "不得冒充可核验" in p               # 生成不了证据表不得冒充可核验
