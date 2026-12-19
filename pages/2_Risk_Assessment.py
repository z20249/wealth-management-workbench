"""风险测评页面：教学模拟问卷 → 逐题计分 → 风险倾向分组 → 冲突检测。

对应计划书「模块二：风险测评（教学模拟版）」。
题目 / 分值 / 阈值 / 判据全部来自 src/client/questionnaire_config.py，
计分与判定全部在 src/client/questionnaire.py，本页面只负责输入、展示与提示。
"""
from __future__ import annotations

import sys
from pathlib import Path

# 允许在项目根目录直接运行本页面脚本（streamlit run pages/2_Risk_Assessment.py）
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
import streamlit as st

from config.settings import APP_TITLE, DEMO_CLIENTS_PATH, DISCLAIMER
from src.client import questionnaire_config as cfg
from src.client.profile import parse_client
from src.client.questionnaire import (
    QuestionnaireResult,
    score_questionnaire,
    validate_answers,
)
from src.data.load_data import get_client_record, load_clients_csv

st.set_page_config(page_title=f"风险测评 · {APP_TITLE}", layout="wide")

# 示例作答（全部为虚构演示答案，仅用于快速查看不同判定路径）
PRESETS: dict[str, dict[str, str]] = {
    "不载入示例": {},
    "场景 1｜稳健型：中低风险倾向（无冲突）": {
        "Q1": "B", "Q2": "B", "Q3": "B", "Q4": "B", "Q5": "B",
        "Q6": "B", "Q7": "B", "Q8": "B", "Q9": "B", "Q10": "B",
    },
    "场景 2｜半年后买房、意愿偏高（触发 R1 与分差冲突）": {
        "Q1": "C", "Q2": "C", "Q3": "C", "Q4": "C", "Q5": "C",
        "Q6": "A", "Q7": "B", "Q8": "C", "Q9": "B", "Q10": "C",
    },
    "场景 3｜客观宽裕、意愿很低（触发反向冲突）": {
        "Q1": "A", "Q2": "A", "Q3": "A", "Q4": "A", "Q5": "A",
        "Q6": "D", "Q7": "D", "Q8": "D", "Q9": "D", "Q10": "D",
    },
    "场景 4｜长期资金、意愿高（无冲突）": {
        "Q1": "D", "Q2": "D", "Q3": "D", "Q4": "D", "Q5": "D",
        "Q6": "D", "Q7": "D", "Q8": "D", "Q9": "D", "Q10": "D",
    },
    "场景 5｜作答前后矛盾（触发多条复核提示）": {
        "Q1": "D", "Q2": "A", "Q3": "A", "Q4": "D", "Q5": "A",
        "Q6": "A", "Q7": "D", "Q8": "A", "Q9": "D", "Q10": "C",
    },
}

PART_ONE_IDS = ("Q1", "Q2", "Q3", "Q4", "Q5")
PART_TWO_IDS = ("Q6", "Q7", "Q8", "Q9", "Q10")


def format_option(question: cfg.Question, label: str) -> str:
    """把选项格式化为“A. 文字（x 分）”，让分值在页面上可见、可追溯。"""
    option = next(o for o in question.options if o.label == label)
    if question.scored:
        return f"{option.label}. {option.text}（{option.score} 分）"
    if question.section == "anchor":
        return f"{option.label}. {option.text}（锚点分 {option.score}，不计分）"
    return f"{option.label}. {option.text}（展示分 {option.score}，不计分）"


def render_question(question: cfg.Question) -> None:
    st.markdown(f"**{question.id}｜{question.title}**　`{cfg.SECTION_LABELS[question.section]}`")
    st.radio(
        question.text,
        options=[o.label for o in question.options],
        format_func=lambda label: format_option(question, label),
        index=None,
        key=f"q_{question.id}",
    )


def render_result(result: QuestionnaireResult) -> None:
    """展示分组结果、计分过程与冲突 / 复核提示。"""
    st.divider()
    st.subheader("测评结果")

    # 1) 冲突横幅：命中时最先展示“需要进一步核实”
    if result.conflict_required:
        st.error(
            "**需要进一步核实**：问卷结果与客观约束存在冲突。"
            "本页不给出中高及以上模拟配置参考，也不构成任何产品适当性匹配结论。"
        )

    # 2) 四个结果指标
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("风险倾向分组", result.display_name, help="只由意愿分决定；展示名统一加“教学模拟·”前缀。")
    m2.metric(
        "意愿分",
        f"{result.willingness_score} / 16",
        help=f"Q1–Q4 相加；第 {result.willingness_level} 档（{result.willingness_label}）。",
    )
    m3.metric(
        "约束分",
        f"{result.constraint_score} / 16",
        help=f"Q6、Q7、Q9、Q10 相加；第 {result.constraint_level} 档（{result.constraint_label}）。",
    )
    if result.conflict_required:
        m4.metric(
            "模拟配置参考档位",
            f"第 {result.simulated_allocation_level} 档（封顶）",
            help="冲突命中时 = min(W, C, 3)，最高只到第 3 档“中等”；仅用于教学演示。",
        )
    else:
        m4.metric(
            "模拟配置参考档位",
            "—",
            help="未触发冲突：本模块不输出配置档位结论，资产配置在第 3 周模块中演示。",
        )

    # 3) 冲突原因
    if result.conflict_notices:
        st.markdown("**冲突判据命中（需要进一步核实）：**")
        for notice in result.conflict_notices:
            st.error(f"【{notice.code}】{notice.message}")

    # 4) 计分过程（逐题可追溯）
    st.markdown("**计分过程（逐题可追溯）**")
    detail_rows = [
        {
            "题号": d.question_id,
            "维度": d.title,
            "计分归属": cfg.SECTION_LABELS[d.section],
            "所选选项": d.option_label,
            "选项文字": d.option_text,
            "得分": d.score,
            "计入总分": "是" if d.scored else "否",
        }
        for d in result.detail
    ]
    st.dataframe(pd.DataFrame(detail_rows), hide_index=True, width="stretch")

    w_formula = " + ".join(f"{d.question_id}({d.score})" for d in result.detail if d.section == "willingness")
    c_formula = " + ".join(f"{d.question_id}({d.score})" for d in result.detail if d.section == "constraint")
    st.markdown(
        f"""
        - 意愿分 = {w_formula} = **{result.willingness_score}** → 第 {result.willingness_level} 档（{result.willingness_label}）
        - 约束分 = {c_formula} = **{result.constraint_score}** → 第 {result.constraint_level} 档（{result.constraint_label}）
        - Q5（锚点分）、Q8（展示分）不计入任何总分，只参与一致性提示。
        """
    )

    # 5) 一致性复核提示
    if result.review_notices:
        st.warning("以下一致性提示**不改变分组**，只建议复核：")
        for notice in result.review_notices:
            st.markdown(f"- 【{notice.code}】{notice.message}")
    elif not result.conflict_required:
        st.success("未触发冲突，也未触发一致性复核提示。")

    # 6) 冲突时的封顶说明
    if result.conflict_required:
        st.info(
            f"模拟配置参考档位封顶为第 {result.simulated_allocation_level} 档"
            "（= min(W, C, 3)，最高只到第 3 档“中等风险倾向”）。"
            "该档位仅用于教学演示，不是产品匹配结论，也不构成投资建议。"
        )
    else:
        st.caption("未触发冲突：本模块不输出配置档位结论；资产配置演示见第 3 周模块。")


def render_rules() -> None:
    """计分规则（页面必须展示，阈值文字全部来自配置常量）。"""
    st.divider()
    st.subheader("计分规则")
    st.markdown("**1. 加总规则**：每题 4 个选项、分值 1–4 分，等权相加；Q5、Q8 不计分。")
    rules_df = pd.DataFrame(
        [
            {
                "子分": "意愿分",
                "题目": "、".join(cfg.WILLINGNESS_QUESTION_IDS),
                "计算方式": "4 题所选选项分值直接相加",
                "总分范围": f"{cfg.SCORE_BANDS[0].min_score}–{cfg.SCORE_BANDS[-1].max_score}",
            },
            {
                "子分": "约束分",
                "题目": "、".join(cfg.CONSTRAINT_QUESTION_IDS),
                "计算方式": "4 题所选选项分值直接相加",
                "总分范围": f"{cfg.SCORE_BANDS[0].min_score}–{cfg.SCORE_BANDS[-1].max_score}",
            },
            {
                "子分": "不计分",
                "题目": "、".join(cfg.ANCHOR_QUESTION_IDS + cfg.EXPERIENCE_QUESTION_IDS),
                "计算方式": "Q5 锚点分、Q8 展示分，仅参与一致性提示",
                "总分范围": "—",
            },
        ]
    )
    st.dataframe(rules_df, hide_index=True, width="stretch")

    st.markdown("**2. 五档阈值**（意愿分与约束分共用同一套分数带）：")
    band_df = pd.DataFrame(
        [
            {
                "档位序号": b.level,
                "分数带": f"{b.min_score}–{b.max_score}",
                "意愿分档名（= 风险倾向分组）": b.willingness_label,
                "约束分档名（越高 = 约束越宽松）": b.constraint_label,
            }
            for b in cfg.SCORE_BANDS
        ]
    )
    st.dataframe(band_df, hide_index=True, width="stretch")

    st.markdown(
        "**3. 风险倾向分组**：只看意愿分 → 分组 = 意愿分档名，页面展示名统一加“"
        f"{cfg.DISPLAY_PREFIX}”前缀；不输出 C1–C5 / R1–R5 正式评级。"
    )
    st.markdown(
        f"**4. 冲突检测**（任一命中 → “需要进一步核实”，模拟配置参考档位封顶 min(W, C, {cfg.CONFIG_CAP_LEVEL})）："
    )
    st.markdown(
        f"- 硬规则 R1：Q6 选 A（1 年内动用）且 Q9 选 A 或 B（3 年内有占比 20% 以上的刚性用途），不看分差。"
    )
    st.markdown(
        f"- 分差规则：|W − C| ≥ {cfg.LEVEL_DIFF_THRESHOLD}（意愿档位与约束档位相差 2 档及以上；差 1 档不触发）。"
    )
    st.markdown("**5. 一致性复核提示**（不改变分组，只提示复核）：")
    review_df = pd.DataFrame(
        [{"编号": code, "判据": criterion} for code, criterion in cfg.REVIEW_RULE_CRITERIA]
    )
    st.dataframe(review_df, hide_index=True, width="stretch")


# ---------------------------------------------------------------------------
# 页面主体
# ---------------------------------------------------------------------------

st.title("风险测评（教学模拟问卷）")
st.caption("客户风险画像 · 教学模拟问卷 · 所有作答均为虚构演示数据")

st.warning(cfg.BOUNDARY_STATEMENT)

preset_col, client_col = st.columns([3, 2])
with preset_col:
    preset_name = st.selectbox(
        "载入示例作答（可选）",
        options=list(PRESETS.keys()),
        index=0,
        key="preset_select",
    )
with client_col:
    clients_df = load_clients_csv(DEMO_CLIENTS_PATH)
    link_options = ["不关联"] + clients_df["client_id"].tolist()
    linked_id = st.selectbox(
        "关联示例客户（可选，用于画像字段交叉核对 H1/H2）",
        options=link_options,
        index=0,
        key="linked_client",
    )

# 载入示例：把答案写入各题 widget 的 session_state（在 radio 创建之前写入即可生效）
if preset_name == "不载入示例":
    st.session_state["_applied_preset"] = None
elif st.session_state.get("_applied_preset") != preset_name:
    for qid, label in PRESETS[preset_name].items():
        st.session_state[f"q_{qid}"] = label
    st.session_state["_applied_preset"] = preset_name

linked_client = (
    parse_client(get_client_record(clients_df, linked_id)) if linked_id != "不关联" else None
)
if linked_client is not None:
    st.caption(
        f"已关联示例客户 {linked_client.client_id}（虚构）：投资期限 {linked_client.investment_horizon}，"
        f"流动性需求 {linked_client.liquidity_need}。"
    )

st.subheader("第一部分：风险意愿（Q1–Q4 计入意愿分；Q5 为不计分锚点）")
for qid in PART_ONE_IDS:
    render_question(next(q for q in cfg.QUESTIONS if q.id == qid))

st.subheader("第二部分：客观条件与承受能力（Q6、Q7、Q9、Q10 计入约束分；Q8 不计分）")
for qid in PART_TWO_IDS:
    render_question(next(q for q in cfg.QUESTIONS if q.id == qid))

answers = {q.id: st.session_state.get(f"q_{q.id}") for q in cfg.QUESTIONS}
answered = sum(1 for v in answers.values() if v is not None)
st.progress(answered / len(cfg.QUESTIONS), text=f"已作答 {answered} / {len(cfg.QUESTIONS)} 题")

errors = validate_answers(answers)
if errors:
    unanswered = [qid for qid, v in answers.items() if v is None]
    if unanswered:
        st.info(f"还有 {len(unanswered)} 题未作答：{'、'.join(unanswered)}。完成全部 10 题后自动显示计分结果。")
    else:
        st.error("作答存在问题：" + "；".join(errors))
else:
    result = score_questionnaire(answers, client=linked_client)
    render_result(result)

render_rules()

st.divider()
st.caption(DISCLAIMER)
