"""风险问卷配置：题目、选项、分值、分组阈值与判据参数（只读常量）。

设计依据：docs/RISK_QUESTIONNAIRE.md（V0.2）。
本文件只放“配置”，不含任何计算逻辑；计算与判定见 src/client/questionnaire.py。
页面展示的阈值、判据文字统一从本文件读取，保证页面、文档、测试三处一致。
"""
from __future__ import annotations

from dataclasses import dataclass

from src.client.profile import INVESTMENT_HORIZONS


@dataclass(frozen=True)
class Option:
    """单个选项：字母、文字、分值（锚点题 / 经验题的分值不计入总分）。"""

    label: str
    text: str
    score: int


@dataclass(frozen=True)
class Question:
    """单道题目。section 取值：willingness / constraint / anchor / experience。"""

    id: str
    title: str
    section: str
    scored: bool
    text: str
    options: tuple[Option, ...]


@dataclass(frozen=True)
class Band:
    """五档分数带：level 1–5，意愿分档名与约束分档名分开命名。"""

    level: int
    min_score: int
    max_score: int
    willingness_label: str
    constraint_label: str


def _options(*pairs: tuple[str, int]) -> tuple[Option, ...]:
    return tuple(Option(label=label, text=text, score=score) for label, text, score in pairs)


# ---------------------------------------------------------------------------
# 题目配置（顺序即页面展示顺序，Q1–Q10）
# ---------------------------------------------------------------------------

QUESTIONS: tuple[Question, ...] = (
    Question(
        id="Q1",
        title="可接受阶段性亏损",
        section="willingness",
        scored=True,
        text="假设您投入 10 万元，一年内出现以下最大账面亏损，哪一种仍能让您按原计划继续持有？",
        options=_options(
            ("A", "最多接受 5% 以内（亏损不超过 5,000 元）", 1),
            ("B", "最多接受 10% 左右（亏损约 10,000 元）", 2),
            ("C", "最多接受 20% 左右（亏损约 20,000 元）", 3),
            ("D", "能接受 30% 甚至更多（亏损 30,000 元以上）", 4),
        ),
    ),
    Question(
        id="Q2",
        title="对净值波动的心理反应",
        section="willingness",
        scored=True,
        text="如果您的投资组合在一个月内下跌 15%，您的第一反应最接近：",
        options=_options(
            ("A", "非常焦虑，想立刻全部卖出", 1),
            ("B", "比较担心，考虑先赎回一部分", 2),
            ("C", "会关注，但能继续持有并观察", 3),
            ("D", "视为正常波动，甚至考虑分批加仓", 4),
        ),
    ),
    Question(
        id="Q3",
        title="对收益不确定性的取舍",
        section="willingness",
        scored=True,
        text="某类产品历史年化收益约 8%，但过去 5 年中有 2 年出现亏损。您更倾向：",
        options=_options(
            ("A", "不能接受亏损年份，宁愿选收益更低但稳定的产品", 1),
            ("B", "只接受偶尔小幅亏损（5% 以内）", 2),
            ("C", "能接受个别年份亏损 10%–15%，换取长期更高收益", 3),
            ("D", "能接受个别年份亏损 20% 以上，只要长期逻辑不变", 4),
        ),
    ),
    Question(
        id="Q4",
        title="市场下跌时的可能行为",
        section="willingness",
        scored=True,
        text=(
            "假设您并不急需用钱、也不需要靠卖出这笔投资来周转（没有流动性压力），"
            "如果投资组合下跌 20% 并持续半年，您最可能怎么做？"
        ),
        options=_options(
            ("A", "全部卖出，避免继续亏损", 1),
            ("B", "赎回大部分，只留少量观察", 2),
            ("C", "持有不动，等待回升", 3),
            ("D", "按原计划继续投入，甚至分批加仓", 4),
        ),
    ),
    Question(
        id="Q5",
        title="收益预期",
        section="anchor",
        scored=False,
        text="您对这笔资金未来 3 年的年化收益预期是：",
        options=_options(
            ("A", "3% 左右，不亏本金、跑赢通胀即可", 1),
            ("B", "4%–6%", 2),
            ("C", "7%–10%", 3),
            ("D", "10% 以上", 4),
        ),
    ),
    Question(
        id="Q6",
        title="投资期限",
        section="constraint",
        scored=True,
        text="这笔可投资资金计划多久后才会动用？",
        # 选项文字直接复用第 1 周画像字段的取值，保证 H1 可以直接做字符串比较
        options=_options(
            ("A", INVESTMENT_HORIZONS[0], 1),
            ("B", INVESTMENT_HORIZONS[1], 2),
            ("C", INVESTMENT_HORIZONS[2], 3),
            ("D", INVESTMENT_HORIZONS[3], 4),
        ),
    ),
    Question(
        id="Q7",
        title="流动性需求",
        section="constraint",
        scored=True,
        text="未来 1 年内，您预计需要从这笔资金中取用的比例是：",
        options=_options(
            ("A", "30% 以上", 1),
            ("B", "10%–30%", 2),
            ("C", "10% 以内", 3),
            ("D", "基本不需要取用", 4),
        ),
    ),
    Question(
        id="Q8",
        title="投资经验与行为准备度",
        section="experience",
        scored=False,
        text="您过去投资过净值波动较大的产品（如股票、股票型基金）吗？持续多久？",
        options=_options(
            ("A", "几乎没有，主要持有存款或货币基金", 1),
            ("B", "买过一些，但经验不足 1 年", 2),
            ("C", "有 1–3 年经验，经历过明显波动", 3),
            ("D", "有 3 年以上经验，经历过完整下跌周期", 4),
        ),
    ),
    Question(
        id="Q9",
        title="短期刚性用途",
        section="constraint",
        scored=True,
        text="这笔资金在未来 3 年内是否有确定的刚性用途（购房首付、学费、婚嫁、还债等）？",
        options=_options(
            ("A", "有，且所需金额占这笔资金 50% 以上", 1),
            ("B", "有，所需金额占这笔资金 20%–50%", 2),
            ("C", "有，但占比不足 20%；或可能有，但时间和金额都不确定", 3),
            ("D", "没有确定的刚性用途，这笔钱可长期闲置", 4),
        ),
    ),
    Question(
        id="Q10",
        title="收入与现金流稳定性",
        section="constraint",
        scored=True,
        text="您未来 2–3 年的收入稳定性如何？",
        options=_options(
            ("A", "不稳定，可能中断或明显下降", 1),
            ("B", "一般，存在一定不确定性", 2),
            ("C", "比较稳定", 3),
            ("D", "非常稳定，且有持续结余可追加投资", 4),
        ),
    ),
)

ALL_QUESTION_IDS: tuple[str, ...] = tuple(q.id for q in QUESTIONS)
WILLINGNESS_QUESTION_IDS: tuple[str, ...] = tuple(q.id for q in QUESTIONS if q.section == "willingness")
CONSTRAINT_QUESTION_IDS: tuple[str, ...] = tuple(q.id for q in QUESTIONS if q.section == "constraint")
ANCHOR_QUESTION_IDS: tuple[str, ...] = tuple(q.id for q in QUESTIONS if q.section == "anchor")
EXPERIENCE_QUESTION_IDS: tuple[str, ...] = tuple(q.id for q in QUESTIONS if q.section == "experience")

SECTION_LABELS: dict[str, str] = {
    "willingness": "意愿分",
    "constraint": "约束分",
    "anchor": "不计分（一致性锚点）",
    "experience": "不计分（行为准备度）",
}

# ---------------------------------------------------------------------------
# 五档阈值（docs §4.2）：两个子分共用 4–16 分数带，以 10 为中点对称切分
# ---------------------------------------------------------------------------

SCORE_BANDS: tuple[Band, ...] = (
    Band(1, 4, 6, "低风险倾向", "约束紧"),
    Band(2, 7, 8, "中低风险倾向", "约束偏紧"),
    Band(3, 9, 11, "中等风险倾向", "约束中等"),
    Band(4, 12, 13, "中高风险倾向", "约束偏松"),
    Band(5, 14, 16, "高风险倾向", "约束宽松"),
)

# ---------------------------------------------------------------------------
# 冲突判定参数（docs §5、§6.1、§6.2）
# ---------------------------------------------------------------------------

LEVEL_DIFF_THRESHOLD = 2  # |W − C| ≥ 2 触发“需要进一步核实”；差 1 不触发
CONFIG_CAP_LEVEL = 3      # 冲突命中时：模拟配置参考档位 = min(W, C, 3)，最高只到第 3 档“中等”

R1_Q6_OPTIONS: tuple[str, ...] = ("A",)        # 硬规则 R1：Q6 = A（1 年内动用）
R1_Q9_OPTIONS: tuple[str, ...] = ("A", "B")    #           且 Q9 ∈ {A, B}（刚性用途占比 ≥ 20%）

# ---------------------------------------------------------------------------
# 一致性复核参数（docs §6.5、§6.6）
# ---------------------------------------------------------------------------

CONSISTENCY_DIFF_THRESHOLD = 2

C3_Q6_OPTION = "A"
C3_Q7_OPTION = "D"

C4_FIRST_Q6_OPTION = "A"
C4_FIRST_Q9_OPTION = "D"
C4_SECOND_Q6_OPTIONS: tuple[str, ...] = ("C", "D")
C4_SECOND_Q9_OPTIONS: tuple[str, ...] = ("A", "B")

C5_Q8_OPTION = "A"
C5_MIN_WILLINGNESS_LEVEL = 4

# H2：问卷 Q7 选项 → 画像 liquidity_need 取值（A→高，B→中，C/D→低）
Q7_TO_LIQUIDITY_NEED: dict[str, str] = {"A": "高", "B": "中", "C": "低", "D": "低"}

# 页面“计分规则”表用的判据文字（提示文案由 questionnaire.py 生成）
REVIEW_RULE_CRITERIA: tuple[tuple[str, str], ...] = (
    ("C1a", "Q5 锚点分 − Q1 得分 ≥ 2"),
    ("C1b", "Q1 得分 − Q5 锚点分 ≥ 2"),
    ("C2", "|Q2 得分 − Q4 得分| ≥ 2"),
    ("C3", "Q6 = A 且 Q7 = D"),
    ("C4", "(Q6 = A 且 Q9 = D) 或 (Q6 ∈ {C, D} 且 Q9 ∈ {A, B})"),
    ("C5", "Q8 = A 且意愿档 W ≥ 4"),
    ("C6", "|Q1 得分 − Q3 得分| ≥ 2"),
    ("H1", "画像 investment_horizon ≠ Q6 所选选项文字"),
    ("H2", "画像 liquidity_need ≠ Q7 映射（A→高，B→中，C/D→低）"),
)

# ---------------------------------------------------------------------------
# 展示文案（docs §1、§5）
# ---------------------------------------------------------------------------

DISPLAY_PREFIX = "教学模拟·"
DISPLAY_PENDING_SUFFIX = "（待核实）"

BOUNDARY_STATEMENT = (
    "本问卷为教学模拟问卷，不是证券公司正式客户风险承受能力测评，"
    "不输出 C1–C5 / R1–R5 正式评级，不构成投资建议，也不构成任何产品适当性匹配结论，"
    "不用于真实客户适当性判断、产品销售或交易决策。"
)
