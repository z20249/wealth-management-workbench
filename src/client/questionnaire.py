"""教学模拟风险问卷：逐题计分、子分加总、风险倾向分组与冲突检测。

设计依据：docs/RISK_QUESTIONNAIRE.md（V0.2）。
题目 / 选项 / 分值 / 阈值 / 判据参数全部来自 src/client/questionnaire_config.py；
本模块只做计算，全部为纯函数，不依赖 Streamlit。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from src.client import questionnaire_config as cfg
from src.client.profile import ClientProfile

_QUESTION_BY_ID: dict[str, cfg.Question] = {q.id: q for q in cfg.QUESTIONS}


class QuestionnaireError(ValueError):
    """答案缺失或非法；errors 保存全部错误信息（中文）。"""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__("；".join(self.errors))


@dataclass(frozen=True)
class QuestionScore:
    """单题得分明细：用于页面展示“计分过程”与测试追溯。"""

    question_id: str
    title: str
    section: str  # willingness / constraint / anchor / experience
    scored: bool
    option_label: str
    option_text: str
    score: int


@dataclass(frozen=True)
class Notice:
    """提示项。kind = "conflict"（需要进一步核实）或 "review"（建议复核）。"""

    code: str
    kind: str
    message: str


@dataclass(frozen=True)
class QuestionnaireResult:
    """问卷计分与判定的完整结果。"""

    willingness_score: int
    constraint_score: int
    willingness_level: int
    constraint_level: int
    willingness_label: str
    constraint_label: str
    display_name: str
    conflict_required: bool
    simulated_allocation_level: int | None
    notices: tuple[Notice, ...]
    detail: tuple[QuestionScore, ...]

    @property
    def conflict_notices(self) -> tuple[Notice, ...]:
        return tuple(n for n in self.notices if n.kind == "conflict")

    @property
    def review_notices(self) -> tuple[Notice, ...]:
        return tuple(n for n in self.notices if n.kind == "review")


# ---------------------------------------------------------------------------
# 基础查询
# ---------------------------------------------------------------------------


def get_question(question_id: str) -> cfg.Question:
    """按题号取题目配置；未知题号抛 KeyError。"""
    try:
        return _QUESTION_BY_ID[question_id]
    except KeyError:
        raise KeyError(f"未知题号：{question_id}") from None


def option_map(question_id: str) -> dict[str, cfg.Option]:
    """返回 {选项字母: Option}。"""
    return {opt.label: opt for opt in get_question(question_id).options}


def score_question(question_id: str, option_label: str) -> int:
    """单题计分：返回所选选项的分值（Q5 为锚点分、Q8 为展示分，均不计入总分）。"""
    label = str(option_label).strip().upper()
    options = option_map(question_id)
    if label not in options:
        raise ValueError(f"{question_id} 选项无效：{option_label!r}（可选 A/B/C/D）")
    return options[label].score


def band_for_score(score: int) -> cfg.Band:
    """分数 → 五档档位；超出 4–16 范围抛 ValueError。"""
    for band in cfg.SCORE_BANDS:
        if band.min_score <= score <= band.max_score:
            return band
    raise ValueError(
        f"分数超出范围：{score}（应在 {cfg.SCORE_BANDS[0].min_score}–{cfg.SCORE_BANDS[-1].max_score} 之间）"
    )


def validate_answers(answers: Mapping[str, Any]) -> list[str]:
    """检查 10 题是否全部作答、选项是否合法；返回错误列表（空列表 = 通过）。"""
    if not isinstance(answers, Mapping):
        return ["答案必须为 {题号: 选项字母} 形式的字典"]

    errors: list[str] = []
    for question_id in cfg.ALL_QUESTION_IDS:
        raw = answers.get(question_id)
        if raw is None or str(raw).strip() == "":
            errors.append(f"{question_id} 未作答")
            continue
        label = str(raw).strip().upper()
        if label not in option_map(question_id):
            errors.append(f"{question_id} 选项无效：{raw!r}（可选 A/B/C/D）")

    for key in answers:
        if key not in _QUESTION_BY_ID:
            errors.append(f"未知题号：{key}")

    return errors


# ---------------------------------------------------------------------------
# 计分主流程
# ---------------------------------------------------------------------------


def _normalise_answers(answers: Mapping[str, Any]) -> dict[str, str]:
    return {qid: str(answers[qid]).strip().upper() for qid in cfg.ALL_QUESTION_IDS}


def _build_detail(normalised: Mapping[str, str]) -> tuple[QuestionScore, ...]:
    detail: list[QuestionScore] = []
    for question in cfg.QUESTIONS:
        label = normalised[question.id]
        option = option_map(question.id)[label]
        detail.append(
            QuestionScore(
                question_id=question.id,
                title=question.title,
                section=question.section,
                scored=question.scored,
                option_label=option.label,
                option_text=option.text,
                score=option.score,
            )
        )
    return tuple(detail)


def _detect_conflicts(
    by_id: Mapping[str, QuestionScore],
    w_band: cfg.Band,
    c_band: cfg.Band,
    w_level: int,
    c_level: int,
) -> list[Notice]:
    """冲突检测（docs §6.1 硬规则 R1 与 §6.2 分差主规则，或关系）。"""
    notices: list[Notice] = []
    cap = min(w_level, c_level, cfg.CONFIG_CAP_LEVEL)

    # 硬规则 R1：Q6 = A 且 Q9 ∈ {A, B}，不看分差
    if (
        by_id["Q6"].option_label in cfg.R1_Q6_OPTIONS
        and by_id["Q9"].option_label in cfg.R1_Q9_OPTIONS
    ):
        notices.append(
            Notice(
                code="R1",
                kind="conflict",
                message=(
                    "投资期限在 1 年内，且 3 年内有占比 20% 以上的刚性用途。"
                    "无论风险意愿档位如何，系统均不给出中高及以上模拟配置参考，"
                    f"模拟配置参考档位封顶为第 {cap} 档，需要进一步核实资金用途与期限。"
                ),
            )
        )

    # 分差主规则：|W − C| ≥ 2
    if w_level - c_level >= cfg.LEVEL_DIFF_THRESHOLD:
        notices.append(
            Notice(
                code="W_MINUS_C",
                kind="conflict",
                message=(
                    f"问卷显示风险意愿为{w_band.willingness_label}，"
                    f"但投资期限、流动性、收入等客观约束为{c_band.constraint_label}，两者不匹配。"
                    "系统不据此给出中高及以上模拟配置参考，"
                    f"模拟配置参考档位封顶为第 {cap} 档，需要进一步核实资金用途与期限。"
                ),
            )
        )
    elif c_level - w_level >= cfg.LEVEL_DIFF_THRESHOLD:
        notices.append(
            Notice(
                code="C_MINUS_W",
                kind="conflict",
                message=(
                    f"客观承受能力为{c_band.constraint_label}，但风险意愿仅为{w_band.willingness_label}。"
                    f"模拟配置参考档位同样封顶为第 {cap} 档（即第 {w_level} 档），"
                    "需要进一步核实是否存在对波动的误解或未说明的顾虑。"
                ),
            )
        )

    return notices


def _detect_reviews(
    by_id: Mapping[str, QuestionScore],
    w_level: int,
    client: ClientProfile | None,
) -> list[Notice]:
    """一致性复核提示（docs §6.5 C1a–C6 与 §6.6 H1–H2），不改变分组。"""
    notices: list[Notice] = []
    diff = cfg.CONSISTENCY_DIFF_THRESHOLD

    # C1a / C1b：收益预期锚点分与亏损容忍度（Q1）双向比较
    gap_q5_q1 = by_id["Q5"].score - by_id["Q1"].score
    if gap_q5_q1 >= diff:
        notices.append(
            Notice(
                code="C1a",
                kind="review",
                message="收益预期明显高于亏损容忍度所对应的水平，建议复核 Q1、Q5 的回答。",
            )
        )
    elif -gap_q5_q1 >= diff:
        notices.append(
            Notice(
                code="C1b",
                kind="review",
                message="亏损容忍度明显高于收益预期（能承受较大亏损却只期望很低收益），建议复核 Q1、Q5 的回答。",
            )
        )

    # C2：短期急跌反应（Q2）与持续下跌行为（Q4）是否一致
    if abs(by_id["Q2"].score - by_id["Q4"].score) >= diff:
        notices.append(
            Notice(
                code="C2",
                kind="review",
                message="短期急跌反应与持续下跌行为不一致（Q4 已限定无流动性压力），建议复核 Q2、Q4 的回答。",
            )
        )

    # C3：Q6 = A 且 Q7 = D
    if by_id["Q6"].option_label == cfg.C3_Q6_OPTION and by_id["Q7"].option_label == cfg.C3_Q7_OPTION:
        notices.append(
            Notice(
                code="C3",
                kind="review",
                message="投资期限为 1 年内、却表示基本不需要取用，两者矛盾，建议复核 Q6、Q7 的回答。",
            )
        )

    # C4：(Q6 = A 且 Q9 = D) 或 (Q6 ∈ {C, D} 且 Q9 ∈ {A, B})
    q6_label, q9_label = by_id["Q6"].option_label, by_id["Q9"].option_label
    c4_hit = (q6_label == cfg.C4_FIRST_Q6_OPTION and q9_label == cfg.C4_FIRST_Q9_OPTION) or (
        q6_label in cfg.C4_SECOND_Q6_OPTIONS and q9_label in cfg.C4_SECOND_Q9_OPTIONS
    )
    if c4_hit:
        notices.append(
            Notice(
                code="C4",
                kind="review",
                message="投资期限与短期刚性用途矛盾，建议复核 Q6、Q9 的回答。",
            )
        )

    # C5：Q8 = A 且意愿档 W ≥ 4
    if (
        by_id["Q8"].option_label == cfg.C5_Q8_OPTION
        and w_level >= cfg.C5_MIN_WILLINGNESS_LEVEL
    ):
        notices.append(
            Notice(
                code="C5",
                kind="review",
                message="投资经验较少但风险意愿偏高，建议复核并补充沟通。",
            )
        )

    # C6：Q1 与 Q3 交叉验证
    if abs(by_id["Q1"].score - by_id["Q3"].score) >= diff:
        notices.append(
            Notice(
                code="C6",
                kind="review",
                message="亏损容忍度（Q1）与收益不确定性取舍（Q3）回答不一致，建议复核 Q1、Q3 的回答。",
            )
        )

    # H1 / H2：仅在传入客户画像时做交叉核对
    if client is not None:
        if client.investment_horizon != by_id["Q6"].option_text:
            notices.append(
                Notice(
                    code="H1",
                    kind="review",
                    message="画像中的投资期限与问卷 Q6 不一致，建议复核。",
                )
            )
        mapped_liquidity = cfg.Q7_TO_LIQUIDITY_NEED[by_id["Q7"].option_label]
        if client.liquidity_need != mapped_liquidity:
            notices.append(
                Notice(
                    code="H2",
                    kind="review",
                    message="画像中的流动性需求与问卷 Q7 不一致，建议复核。",
                )
            )

    return notices


def score_questionnaire(
    answers: Mapping[str, Any],
    client: ClientProfile | None = None,
) -> QuestionnaireResult:
    """问卷计分主入口。

    参数
    ----
    answers : {题号: 选项字母}，10 题必答；选项字母大小写不敏感。
    client  : 可选的第 1 周客户画像；传入时额外做 H1/H2 交叉核对。

    返回
    ----
    QuestionnaireResult：意愿分 / 约束分、档位 W / C、分组名、冲突标志、
    模拟配置参考档位（仅冲突命中时给出，= min(W, C, 3)）、提示列表、逐题明细。

    异常
    ----
    QuestionnaireError：缺答、选项非法或出现未知题号，errors 列出全部问题。
    """
    errors = validate_answers(answers)
    if errors:
        raise QuestionnaireError(errors)

    normalised = _normalise_answers(answers)
    detail = _build_detail(normalised)
    by_id = {item.question_id: item for item in detail}

    # 两个子分等权相加；Q5（锚点）、Q8（展示）不计分
    willingness_score = sum(by_id[qid].score for qid in cfg.WILLINGNESS_QUESTION_IDS)
    constraint_score = sum(by_id[qid].score for qid in cfg.CONSTRAINT_QUESTION_IDS)

    w_band = band_for_score(willingness_score)
    c_band = band_for_score(constraint_score)
    w_level, c_level = w_band.level, c_band.level

    # 冲突检测：R1 与分差规则任一命中
    conflict_notices = _detect_conflicts(by_id, w_band, c_band, w_level, c_level)
    conflict_required = bool(conflict_notices)

    # 风险倾向分组只看意愿分；冲突命中时加“（待核实）”
    display_name = cfg.DISPLAY_PREFIX + w_band.willingness_label
    if conflict_required:
        display_name += cfg.DISPLAY_PENDING_SUFFIX

    simulated_allocation_level = (
        min(w_level, c_level, cfg.CONFIG_CAP_LEVEL) if conflict_required else None
    )

    review_notices = _detect_reviews(by_id, w_level, client)

    return QuestionnaireResult(
        willingness_score=willingness_score,
        constraint_score=constraint_score,
        willingness_level=w_level,
        constraint_level=c_level,
        willingness_label=w_band.willingness_label,
        constraint_label=c_band.constraint_label,
        display_name=display_name,
        conflict_required=conflict_required,
        simulated_allocation_level=simulated_allocation_level,
        notices=tuple(conflict_notices + review_notices),
        detail=detail,
    )
