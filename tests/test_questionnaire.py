"""风险问卷模块测试：配置完整性、逐题计分、分组、冲突检测与一致性提示。"""
import pytest

from src.client import questionnaire_config as cfg
from src.client.profile import parse_client
from src.client.questionnaire import (
    QuestionnaireError,
    band_for_score,
    get_question,
    score_question,
    score_questionnaire,
    validate_answers,
)

SCORE_TO_LABEL = {1: "A", 2: "B", 3: "C", 4: "D"}
ALL_A = {q.id: "A" for q in cfg.QUESTIONS}
ALL_B = {q.id: "B" for q in cfg.QUESTIONS}
ALL_C = {q.id: "C" for q in cfg.QUESTIONS}
ALL_D = {q.id: "D" for q in cfg.QUESTIONS}

# 构造指定档位所需的分值组合（约束侧 Q6 故意不取 A，避免误触硬规则 R1）
W_SCORES = {1: [1, 1, 1, 1], 2: [2, 2, 2, 2], 3: [3, 2, 2, 2], 4: [3, 3, 3, 3], 5: [4, 4, 4, 4]}
C_SCORES = {1: [2, 1, 1, 1], 2: [2, 1, 2, 2], 3: [3, 2, 2, 2], 4: [3, 3, 3, 3], 5: [4, 4, 4, 4]}


def build_answers(willingness_scores, constraint_scores, q5="C", q8="C"):
    """willingness_scores：Q1–Q4 的分值；constraint_scores：Q6、Q7、Q9、Q10 的分值。"""
    assert len(willingness_scores) == 4 and len(constraint_scores) == 4
    answers = {qid: SCORE_TO_LABEL[s] for qid, s in zip(("Q1", "Q2", "Q3", "Q4"), willingness_scores)}
    answers["Q5"] = q5
    answers.update({qid: SCORE_TO_LABEL[s] for qid, s in zip(("Q6", "Q7", "Q9", "Q10"), constraint_scores)})
    answers["Q8"] = q8
    return answers


def review_codes(result):
    return [n.code for n in result.notices if n.kind == "review"]


def conflict_codes(result):
    return [n.code for n in result.notices if n.kind == "conflict"]


def make_client(**overrides):
    data = {
        "client_id": "DEMO-TEST-02",
        "age_group": "30–39岁",
        "monthly_income": 20000,
        "monthly_expenses": 8000,
        "investable_assets": 500000,
        "emergency_fund": 50000,
        "total_liabilities": 0,
        "investment_horizon": "5年以上",
        "liquidity_need": "低",
        "investment_goal": "稳健增值",
        "investment_experience": "有一定经验",
    }
    data.update(overrides)
    return parse_client(data)


# ---------------------------------------------------------------------------
# 配置完整性
# ---------------------------------------------------------------------------


def test_config_has_ten_questions_with_four_options_each():
    assert len(cfg.QUESTIONS) == 10
    assert [q.id for q in cfg.QUESTIONS] == [f"Q{i}" for i in range(1, 11)]
    for question in cfg.QUESTIONS:
        assert [o.label for o in question.options] == ["A", "B", "C", "D"]
        assert [o.score for o in question.options] == [1, 2, 3, 4]
        assert question.text.strip()
        assert all(o.text.strip() for o in question.options)


def test_config_scored_sections_match_design():
    assert cfg.WILLINGNESS_QUESTION_IDS == ("Q1", "Q2", "Q3", "Q4")
    assert cfg.CONSTRAINT_QUESTION_IDS == ("Q6", "Q7", "Q9", "Q10")
    assert cfg.ANCHOR_QUESTION_IDS == ("Q5",)
    assert cfg.EXPERIENCE_QUESTION_IDS == ("Q8",)
    scored_ids = {q.id for q in cfg.QUESTIONS if q.scored}
    assert scored_ids == set(cfg.WILLINGNESS_QUESTION_IDS) | set(cfg.CONSTRAINT_QUESTION_IDS)


def test_score_bands_cover_full_range_without_gaps():
    bands = cfg.SCORE_BANDS
    assert [b.level for b in bands] == [1, 2, 3, 4, 5]
    assert (bands[0].min_score, bands[-1].max_score) == (4, 16)
    for previous, current in zip(bands, bands[1:]):
        assert current.min_score == previous.max_score + 1
    assert [(b.min_score, b.max_score) for b in bands] == [(4, 6), (7, 8), (9, 11), (12, 13), (14, 16)]


def test_boundary_statement_contains_required_phrases():
    text = cfg.BOUNDARY_STATEMENT
    for phrase in (
        "教学模拟",
        "不是证券公司正式客户风险承受能力测评",
        "C1–C5",
        "R1–R5",
        "不构成投资建议",
        "适当性匹配",
    ):
        assert phrase in text


# ---------------------------------------------------------------------------
# 逐题计分与边界答案
# ---------------------------------------------------------------------------


def test_score_question_returns_configured_score():
    assert score_question("Q1", "A") == 1
    assert score_question("Q1", "D") == 4
    assert score_question("Q5", "C") == 3  # 锚点分
    assert score_question("Q8", "D") == 4  # 展示分
    assert score_question("Q1", " c ") == 3  # 大小写与空格不敏感
    with pytest.raises(ValueError, match="选项无效"):
        score_question("Q1", "E")
    with pytest.raises(KeyError):
        get_question("Q11")


def test_all_a_and_all_d_boundary_answers():
    low = score_questionnaire(ALL_A)
    assert (low.willingness_score, low.constraint_score) == (4, 4)
    assert (low.willingness_level, low.constraint_level) == (1, 1)
    assert (low.willingness_label, low.constraint_label) == ("低风险倾向", "约束紧")
    # 全选 A 同时意味着“1 年内动用 + 刚性用途 > 50%”，硬规则 R1 必然命中
    assert low.conflict_required is True
    assert conflict_codes(low) == ["R1"]
    assert low.display_name == "教学模拟·低风险倾向（待核实）"
    assert low.simulated_allocation_level == min(1, 1, 3) == 1

    high = score_questionnaire(ALL_D)
    assert (high.willingness_score, high.constraint_score) == (16, 16)
    assert (high.willingness_level, high.constraint_level) == (5, 5)
    assert (high.willingness_label, high.constraint_label) == ("高风险倾向", "约束宽松")
    assert high.conflict_required is False
    assert high.display_name == "教学模拟·高风险倾向"
    assert high.simulated_allocation_level is None


def test_all_b_and_all_c_are_conflict_free():
    cases = ((ALL_B, 8, "教学模拟·中低风险倾向"), (ALL_C, 12, "教学模拟·中高风险倾向"))
    for answers, score, expected_name in cases:
        result = score_questionnaire(answers)
        assert (result.willingness_score, result.constraint_score) == (score, score)
        assert result.willingness_level == result.constraint_level
        assert result.conflict_required is False
        assert result.display_name == expected_name
        assert result.simulated_allocation_level is None


def test_same_answers_always_produce_same_result():
    answers = build_answers([3, 2, 4, 3], [1, 2, 2, 4], q5="D", q8="A")
    first = score_questionnaire(answers)
    second = score_questionnaire(dict(answers))
    assert first == second


def test_band_lookup_boundaries():
    cases = {4: 1, 6: 1, 7: 2, 8: 2, 9: 3, 11: 3, 12: 4, 13: 4, 14: 5, 16: 5}
    for score, level in cases.items():
        assert band_for_score(score).level == level
    for bad in (3, 17, -1):
        with pytest.raises(ValueError, match="分数超出范围"):
            band_for_score(bad)


def test_every_question_score_is_traceable():
    answers = build_answers([4, 3, 2, 1], [1, 4, 2, 3], q5="D", q8="D")
    result = score_questionnaire(answers)

    assert len(result.detail) == 10
    assert [d.question_id for d in result.detail] == [q.id for q in cfg.QUESTIONS]
    for item in result.detail:
        question = get_question(item.question_id)
        assert item.option_label == answers[item.question_id]
        option = next(o for o in question.options if o.label == item.option_label)
        assert item.option_text == option.text
        assert item.score == option.score == score_question(item.question_id, item.option_label)
        assert item.title == question.title and item.section == question.section
        assert item.scored is question.scored

    willingness_sum = sum(d.score for d in result.detail if d.section == "willingness")
    constraint_sum = sum(d.score for d in result.detail if d.section == "constraint")
    assert result.willingness_score == willingness_sum == 4 + 3 + 2 + 1
    assert result.constraint_score == constraint_sum == 1 + 4 + 2 + 3


def test_q5_and_q8_do_not_enter_any_total():
    base = build_answers([3, 3, 3, 3], [3, 3, 3, 3], q5="A", q8="A")
    changed = {**base, "Q5": "D", "Q8": "D"}
    r1, r2 = score_questionnaire(base), score_questionnaire(changed)

    assert (r1.willingness_score, r1.constraint_score) == (r2.willingness_score, r2.constraint_score)
    assert (r1.willingness_level, r1.constraint_level) == (r2.willingness_level, r2.constraint_level)
    # 明细里锚点分 / 展示分仍然如实变化
    assert r1.detail[4].score == 1 and r2.detail[4].score == 4  # Q5
    assert r1.detail[7].score == 1 and r2.detail[7].score == 4  # Q8
    assert r1.detail[4].scored is False and r1.detail[7].scored is False


def test_changing_one_scored_answer_changes_total_by_delta():
    base = build_answers([2, 2, 2, 2], [2, 2, 2, 2])
    bumped = {**base, "Q2": "D"}  # 2 分 → 4 分
    r1, r2 = score_questionnaire(base), score_questionnaire(bumped)
    assert r2.willingness_score - r1.willingness_score == 2
    assert r2.constraint_score == r1.constraint_score


def test_grouping_depends_only_on_willingness():
    loose = build_answers([3, 3, 3, 3], [1, 1, 1, 1])  # 意愿 12（档 4），约束 4（档 1）
    wide = build_answers([3, 3, 3, 3], [4, 4, 4, 4])    # 意愿 12（档 4），约束 16（档 5）
    r1, r2 = score_questionnaire(loose), score_questionnaire(wide)
    assert (r1.willingness_level, r1.willingness_label) == (4, "中高风险倾向")
    assert (r2.willingness_level, r2.willingness_label) == (4, "中高风险倾向")
    assert r1.constraint_level == 1 and r2.constraint_level == 5
    # 约束档不同导致冲突结论不同，但分组本身不变
    assert r1.conflict_required is True and r2.conflict_required is False


# ---------------------------------------------------------------------------
# 冲突检测：分差规则、硬规则 R1、封顶
# ---------------------------------------------------------------------------


def test_level_diff_one_does_not_trigger_conflict():
    same = score_questionnaire(build_answers([3, 3, 3, 3], [3, 3, 3, 3]))  # 档 4 vs 档 4
    assert same.conflict_required is False
    assert same.simulated_allocation_level is None

    one_apart = score_questionnaire(build_answers([3, 3, 3, 3], [3, 2, 2, 2]))  # 档 4 vs 档 3
    assert (one_apart.willingness_level, one_apart.constraint_level) == (4, 3)
    assert one_apart.conflict_required is False
    assert one_apart.display_name == "教学模拟·中高风险倾向"


def test_level_diff_two_triggers_conflict_in_both_directions():
    # 方向一：W − C = 4 − 2 = 2（Q6=B，不触发 R1，只由分差规则触发）
    up = score_questionnaire(build_answers([3, 3, 3, 3], [2, 2, 2, 2]))
    assert (up.willingness_level, up.constraint_level) == (4, 2)
    assert up.conflict_required is True
    assert conflict_codes(up) == ["W_MINUS_C"]
    assert up.display_name == "教学模拟·中高风险倾向（待核实）"
    assert up.simulated_allocation_level == min(4, 2, 3) == 2
    assert "需要进一步核实" in up.conflict_notices[0].message

    # 方向二：C − W = 4 − 2 = 2
    down = score_questionnaire(build_answers([2, 2, 2, 2], [3, 3, 3, 3]))
    assert (down.willingness_level, down.constraint_level) == (2, 4)
    assert down.conflict_required is True
    assert conflict_codes(down) == ["C_MINUS_W"]
    assert down.display_name == "教学模拟·中低风险倾向（待核实）"
    assert down.simulated_allocation_level == min(2, 4, 3) == 2


def test_complete_conflict_matrix_matches_level_difference_rule():
    triggered = 0
    for w in range(1, 6):
        for c in range(1, 6):
            result = score_questionnaire(build_answers(W_SCORES[w], C_SCORES[c]))
            assert (result.willingness_level, result.constraint_level) == (w, c)
            expected = abs(w - c) >= cfg.LEVEL_DIFF_THRESHOLD
            assert result.conflict_required is expected, f"W={w}, C={c}"
            if expected:
                triggered += 1
                assert result.simulated_allocation_level == min(w, c, cfg.CONFIG_CAP_LEVEL)
    assert triggered == 12  # 6 组区间清单、12 个档位组合


def test_previously_missed_boundary_pairs_trigger():
    # 意愿 14–16 且 约束 9–11（W=5, C=3）；约束 14–16 且 意愿 9–11（C=5, W=3）
    for w, c in ((5, 3), (3, 5)):
        result = score_questionnaire(build_answers(W_SCORES[w], C_SCORES[c]))
        assert (result.willingness_level, result.constraint_level) == (w, c)
        assert result.conflict_required is True
        assert result.simulated_allocation_level == 3


def test_conflict_cap_never_exceeds_level_three():
    for w, c in ((4, 1), (5, 1), (5, 2), (5, 3), (1, 4), (1, 5), (2, 5), (3, 5)):
        result = score_questionnaire(build_answers(W_SCORES[w], C_SCORES[c]))
        assert result.conflict_required is True
        assert result.simulated_allocation_level == min(w, c, 3)
        assert result.simulated_allocation_level <= 3


def test_hard_rule_r1_triggers_even_when_level_diff_is_one():
    # Q6=A(1)、Q7=B(2)、Q9=B(2)、Q10=D(4) → 约束 9（档 3）；意愿 12（档 4）→ 分差仅 1
    result = score_questionnaire(build_answers([3, 3, 3, 3], [1, 2, 2, 4]))
    assert (result.willingness_level, result.constraint_level) == (4, 3)
    assert result.conflict_required is True
    assert conflict_codes(result) == ["R1"]
    assert result.simulated_allocation_level == min(4, 3, 3) == 3
    assert "需要进一步核实" in result.conflict_notices[0].message


def test_hard_rule_r1_does_not_trigger_when_q6_not_a_or_q9_not_ab():
    # Q6=B、Q9=B → 约束 10（档 3），分差 1，R1 不命中
    no_r1 = score_questionnaire(build_answers([3, 3, 3, 3], [2, 2, 2, 4]))
    assert (no_r1.willingness_level, no_r1.constraint_level) == (4, 3)
    assert no_r1.conflict_required is False

    # Q6=A 但 Q9=C（占比不足 20% 或不确定）→ 约束 10（档 3），R1 不命中
    q9_c = score_questionnaire(build_answers([3, 3, 3, 3], [1, 2, 3, 4]))
    assert (q9_c.willingness_level, q9_c.constraint_level) == (4, 3)
    assert q9_c.conflict_required is False


def test_conflict_and_review_notices_are_partitioned_by_kind():
    result = score_questionnaire(build_answers([3, 3, 3, 3], [2, 2, 2, 2]))
    assert len(result.conflict_notices) + len(result.review_notices) == len(result.notices)
    assert all(n.kind == "conflict" for n in result.conflict_notices)
    assert all(n.kind == "review" for n in result.review_notices)


# ---------------------------------------------------------------------------
# 一致性复核提示 C1a–C6
# ---------------------------------------------------------------------------


def test_c1a_and_c1b_are_bidirectional():
    high_expectation = score_questionnaire(build_answers([2, 2, 2, 2], [2, 2, 2, 2], q5="D"))
    assert "C1a" in review_codes(high_expectation) and "C1b" not in review_codes(high_expectation)

    high_tolerance = score_questionnaire(build_answers([4, 2, 2, 2], [2, 2, 2, 2], q5="A"))
    assert "C1b" in review_codes(high_tolerance) and "C1a" not in review_codes(high_tolerance)


def test_c2_compares_q2_and_q4():
    mismatch = score_questionnaire(build_answers([2, 1, 2, 4], [2, 2, 2, 2]))  # |1 − 4| = 3
    assert "C2" in review_codes(mismatch)

    consistent = score_questionnaire(build_answers([2, 2, 2, 2], [2, 2, 2, 2]))
    assert "C2" not in review_codes(consistent)


def test_c3_flags_q6_a_with_q7_d():
    answers = build_answers([2, 2, 2, 2], [1, 4, 3, 2])  # Q6=A、Q7=D、Q9=C、Q10=B → 约束 10（档 3）
    result = score_questionnaire(answers)
    assert "C3" in review_codes(result)
    assert result.conflict_required is False

    fixed = build_answers([2, 2, 2, 2], [1, 3, 3, 2])  # Q7 改为 C
    assert "C3" not in review_codes(score_questionnaire(fixed))


def test_c4_flags_q6_q9_contradictions():
    q6_a_q9_d = score_questionnaire(build_answers([2, 2, 2, 2], [1, 2, 4, 3]))
    assert "C4" in review_codes(q6_a_q9_d)

    q6_d_q9_b = score_questionnaire(build_answers([2, 2, 2, 2], [4, 2, 2, 3]))
    assert "C4" in review_codes(q6_d_q9_b)

    consistent = score_questionnaire(build_answers([2, 2, 2, 2], [3, 2, 3, 3]))  # Q6=C、Q9=C
    assert "C4" not in review_codes(consistent)


def test_c5_flags_low_experience_with_high_willingness():
    flagged = score_questionnaire(build_answers([3, 3, 3, 3], [3, 3, 3, 3], q8="A"))  # 意愿 12（档 4）
    assert "C5" in review_codes(flagged)

    not_flagged = score_questionnaire(build_answers([3, 2, 2, 2], [3, 3, 3, 3], q8="A"))  # 意愿 9（档 3）
    assert "C5" not in review_codes(not_flagged)


def test_c6_flags_q1_q3_mismatch():
    mismatch = score_questionnaire(build_answers([1, 2, 4, 2], [2, 2, 2, 2]))  # |1 − 4| = 3
    assert "C6" in review_codes(mismatch)

    consistent = score_questionnaire(build_answers([2, 2, 2, 2], [2, 2, 2, 2]))
    assert "C6" not in review_codes(consistent)


# ---------------------------------------------------------------------------
# 与客户画像字段交叉核对 H1 / H2
# ---------------------------------------------------------------------------


def test_h1_h2_consistent_with_client_profile():
    # Q6=D（5年以上）、Q7=D（映射为低）→ 与画像一致；其余作答也不触发任何提示
    answers = build_answers([3, 3, 3, 3], [4, 4, 3, 1], q5="B", q8="B")
    result = score_questionnaire(answers, client=make_client())
    assert result.conflict_required is False
    assert result.notices == ()


def test_h1_h2_flag_mismatch_with_client_profile():
    # Q6=A（1年内）、Q7=A（映射为高）→ 与画像（5年以上、低）不一致
    answers = build_answers([3, 3, 3, 3], [1, 1, 3, 4], q5="B", q8="B")
    result = score_questionnaire(answers, client=make_client())
    assert result.conflict_required is False
    codes = review_codes(result)
    assert "H1" in codes and "H2" in codes


def test_h1_h2_skipped_when_no_client_given():
    answers = build_answers([3, 3, 3, 3], [1, 1, 3, 4], q5="B", q8="B")
    codes = review_codes(score_questionnaire(answers))
    assert "H1" not in codes and "H2" not in codes


# ---------------------------------------------------------------------------
# 缺答与非法输入
# ---------------------------------------------------------------------------


def test_missing_answers_raise_with_question_ids():
    answers = build_answers([2, 2, 2, 2], [2, 2, 2, 2])
    del answers["Q3"]
    answers["Q7"] = None

    with pytest.raises(QuestionnaireError) as exc_info:
        score_questionnaire(answers)
    assert isinstance(exc_info.value, ValueError)
    assert "Q3 未作答" in exc_info.value.errors
    assert "Q7 未作答" in exc_info.value.errors
    assert len(exc_info.value.errors) == 2


def test_empty_answers_report_all_ten_questions():
    errors = validate_answers({})
    assert len(errors) == 10
    assert all("未作答" in message for message in errors)


def test_invalid_and_unknown_answers_are_rejected():
    answers = {**ALL_B, "Q1": "E", "Q11": "A"}
    errors = validate_answers(answers)
    assert any("Q1 选项无效" in message for message in errors)
    assert any("未知题号：Q11" in message for message in errors)
    with pytest.raises(QuestionnaireError):
        score_questionnaire(answers)


def test_non_mapping_answers_rejected():
    assert validate_answers(["A"] * 10) == ["答案必须为 {题号: 选项字母} 形式的字典"]
    with pytest.raises(QuestionnaireError):
        score_questionnaire(["A"] * 10)


def test_lowercase_and_whitespace_answers_are_normalised():
    answers = {key: f" {value.lower()} " for key, value in ALL_C.items()}
    result = score_questionnaire(answers)
    assert (result.willingness_score, result.constraint_score) == (12, 12)
    assert all(d.option_label == "C" for d in result.detail)
