"""客户分析报告页面：选择客户、教学模拟作答、示例组合与基准金额 → 预览关键数字并下载 PDF。

对应计划书「第 5 周：报告导出与界面完善」。
- 报告上下文由 src/reporting/report_context.py 调用第 1–4 周核心函数组装；
- PDF 由 src/reporting/pdf_report.py 生成（纯内存，本页不向 reports/ 写文件）；
- 预览数字与下载的 PDF 来自同一个 ReportContext，不重新计算、不硬编码数字。
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

# 允许在项目根目录直接运行本页面脚本（streamlit run pages/5_Client_Report.py）
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from config.settings import APP_TITLE, DEMO_CLIENTS_PATH, DISCLAIMER
from src.client.profile import parse_client, profile_metrics
from src.data.load_data import get_client_record, load_clients_csv
from src.portfolio.metrics import DEFAULT_RISK_FREE_ANNUAL
from src.portfolio.stress_test import DEFAULT_SCENARIOS, DEFAULT_SCENARIO_NAMES
from src.reporting.pdf_report import build_report_bytes, register_cjk_fonts, report_filename
from src.reporting.report_context import (
    DEMO_ANSWERS,
    build_report_context,
    portfolio_alias_map,
)
from src.reporting.report_texts import CHAPTER_TITLES

st.set_page_config(page_title=f"客户分析报告 · {APP_TITLE}", layout="wide")

QUESTION_IDS = tuple(f"Q{i}" for i in range(1, 11))

# 教学演示作答（与第 2 周页面预设一致，全部为虚构答案）
PRESETS: dict[str, dict[str, str]] = {
    "场景 2｜半年后买房、意愿偏高（触发冲突核实）": dict(DEMO_ANSWERS),
    "场景 1｜稳健作答：中低风险倾向（无冲突）": {qid: "B" for qid in QUESTION_IDS},
    "场景 4｜长期资金、意愿高（无冲突）": {qid: "D" for qid in QUESTION_IDS},
    "场景 5｜作答前后矛盾（多条复核提示）": {
        "Q1": "D", "Q2": "A", "Q3": "A", "Q4": "D", "Q5": "A",
        "Q6": "A", "Q7": "D", "Q8": "A", "Q9": "D", "Q10": "C",
    },
}

st.title("客户分析报告（教学模拟）")
st.caption("客户画像 · 教学模拟问卷结果 · 当前资产结构 · 示例资产配置 · 组合风险收益指标 · 情景压力测试")

st.info(
    "本页与各页面使用同一套核心函数与同一组输入生成报告，报告层不重新计算、不硬编码数字；"
    "客户信息与收益数据均为虚构或模拟数据，教学模拟，不构成投资建议，也不构成任何产品适当性匹配结论。"
)

clients_df = load_clients_csv(DEMO_CLIENTS_PATH)
client_ids = [str(value) for value in clients_df["client_id"]]
alias_map = portfolio_alias_map()

with st.container(border=True):
    st.markdown("**报告输入**")
    row1_left, row1_right = st.columns(2)
    with row1_left:
        client_id = st.selectbox("示例客户", options=client_ids, key="report_client_id")
    client = parse_client(get_client_record(clients_df, client_id))
    default_v0 = float(profile_metrics(client)["asset_structure"]["other_investable"])

    # 切换客户时把 V_0 重置为该客户的默认口径（其他可投资金融资产），用户仍可手改
    if st.session_state.get("report_v0_client") != client_id:
        st.session_state["report_v0"] = float(default_v0)
        st.session_state["report_v0_client"] = client_id

    with row1_right:
        preset_name = st.selectbox("教学模拟作答", options=list(PRESETS), key="report_preset")

    row2_left, row2_right = st.columns(2)
    with row2_left:
        portfolio_alias = st.selectbox(
            "报告示例组合",
            options=list(alias_map),
            index=1,
            format_func=lambda alias: f"{alias}（对应第 3 周页面：{alias_map[alias]}）",
            key="report_portfolio",
        )
    with row2_right:
        detail_scenario = st.selectbox(
            "压力测试明细情景",
            options=list(DEFAULT_SCENARIO_NAMES),
            index=len(DEFAULT_SCENARIO_NAMES) - 1,
            key="report_detail_scenario",
        )

    row3_left, row3_right = st.columns(2)
    with row3_left:
        v0 = st.number_input(
            "报告基准金额 V_0（元）",
            min_value=0.0,
            step=10000.0,
            format="%.0f",
            key="report_v0",
        )
    with row3_right:
        rf_percent = st.number_input(
            "无风险利率（年化 %）",
            min_value=0.0,
            max_value=10.0,
            value=DEFAULT_RISK_FREE_ANNUAL * 100.0,
            step=0.1,
            format="%.1f",
            key="report_rf",
        )

    st.caption(
        "默认 V_0 口径 = 可投资金融资产 − 应急备用金（画像中的“其他可投资金融资产”）："
        f"本客户默认 ¥{default_v0:,.2f}；应急备用金不纳入示例配置与压力测试金额。"
    )
    if default_v0 == 0:
        st.warning("该客户默认基准金额为 0，可在本页手动输入 V_0；报告金额表将全为 0，收益率照常计算。")
    if abs(float(v0) - default_v0) > 0.005:
        st.info(f"当前 V_0 = ¥{float(v0):,.2f} 为手动调整值，已偏离默认口径 ¥{default_v0:,.2f}。")

benchmark_alias = "示例组合 A" if portfolio_alias != "示例组合 A" else "示例组合 B"

try:
    context = build_report_context(
        client=client,
        answers=PRESETS[preset_name],
        portfolio_name=alias_map[portfolio_alias],
        benchmark_name=alias_map[benchmark_alias],
        scenarios=DEFAULT_SCENARIOS,
        detail_scenario_name=detail_scenario,
        total_amount=float(v0),
        risk_free_annual=rf_percent / 100.0,
        generated_at=datetime.now(),
    )
    pdf_bytes = build_report_bytes(context)
except (ValueError, KeyError) as exc:
    st.error(f"报告生成失败：{exc}")
    st.stop()

family, source = register_cjk_fonts()
metrics = context.evaluation.metrics

st.subheader("报告预览（关键数字）")
c1, c2, c3, c4 = st.columns(4)
c1.metric("客户编号", client.client_id)
c2.metric("教学模拟风险倾向示意分组", context.questionnaire.display_name)
c3.metric("报告示例组合", context.portfolio_alias)
c4.metric("报告基准金额 V_0", f"¥{context.total_amount:,.2f}")

d1, d2, d3, d4 = st.columns(4)
d1.metric("模拟期内累计收益率", f"{metrics.cumulative_return:.2%}")
d2.metric("年化波动率", "—" if metrics.annualized_volatility is None else f"{metrics.annualized_volatility:.2%}")
d3.metric("最大回撤", f"{metrics.max_drawdown:.2%}")
d4.metric("最差压力情景", f"{context.worst_scenario_name}（{context.worst_scenario_return:.2%}）")

st.download_button(
    "下载 PDF 报告",
    data=pdf_bytes,
    file_name=report_filename(context.client.client_id, context.generated_at),
    mime="application/pdf",
    key="report_download",
)
st.caption(
    f"报告编号 RPT-{client.client_id}-{context.generated_at:%Y%m%d-%H%M%S} ｜ "
    f"文件大小 {len(pdf_bytes):,} 字节 ｜ 中文字体 {family}（source={source}） ｜ "
    "本页只生成下载内容，不向 reports/ 写文件（本地留档用 python -m src.reporting.pdf_report --demo）。"
)

with st.expander("报告章节结构"):
    for number, title in CHAPTER_TITLES:
        st.markdown(f"- {number}. {title}")

st.divider()
st.caption(DISCLAIMER)
