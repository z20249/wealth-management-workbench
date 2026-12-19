"""客户画像页面：虚构客户输入 → 数据校验 → 基础财务画像。

对应计划书「模块一：客户信息与财务画像」。
计算与校验逻辑全部在 src/client/profile.py，本页面只负责输入、展示与提示。
"""
from __future__ import annotations

import sys
from pathlib import Path

# 允许在项目根目录直接运行本页面脚本（streamlit run pages/1_Client_Profile.py）
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config.settings import APP_TITLE, DEMO_CLIENTS_PATH, DISCLAIMER
from src.client.profile import (
    AGE_GROUPS,
    EXPERIENCE_LEVELS,
    HIGH_COVERAGE_MONTHS,
    INVESTMENT_GOALS,
    INVESTMENT_HORIZONS,
    LIQUIDITY_NEEDS,
    LOW_COVERAGE_MONTHS,
    ClientProfile,
    parse_client,
    profile_metrics,
    profile_warnings,
    validate_client_input,
)
from src.data.load_data import get_client_record, load_clients_csv
from src.data.validate_data import validate_clients_dataframe

st.set_page_config(page_title=f"客户画像 · {APP_TITLE}", layout="wide")

MODE_DEMO = "示例客户"
MODE_MANUAL = "手动输入"


def fmt_amount(value: float) -> str:
    return f"{value:,.0f} 元"


def fmt_months(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f} 个月"


def fmt_ratio(value: float | None) -> str:
    return "—" if value is None else f"{value:.1%}"


def render_profile(client: ClientProfile) -> None:
    """渲染一位已通过校验的客户画像。"""
    metrics = profile_metrics(client)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric(
        "月度结余",
        fmt_amount(metrics["monthly_surplus"]),
        help="税后月收入 − 每月必要支出；为负表示月度赤字。",
    )
    c2.metric(
        "应急资金覆盖月数",
        fmt_months(metrics["emergency_fund_coverage_months"]),
        help="应急备用金 ÷ 每月必要支出；月支出为 0 时不计算，显示为 —。",
    )
    c3.metric(
        "现金类资产占比",
        fmt_ratio(metrics["cash_asset_ratio"]),
        help="应急备用金 ÷ 可投资金融资产（演示口径）；可投资资产为 0 时不计算，显示为 —。",
    )
    c4.metric(
        "金融净资产",
        fmt_amount(metrics["net_financial_assets"]),
        help="可投资金融资产 − 总负债（演示口径）。",
    )

    warnings = profile_warnings(client)
    for message in warnings:
        st.warning(message)

    left, right = st.columns([5, 6])

    with left:
        st.markdown("##### 可投资金融资产结构")
        if client.investable_assets == 0:
            st.info("可投资金融资产为 0，无法绘制资产结构图。")
        else:
            structure = metrics["asset_structure"]
            fig = go.Figure(
                go.Pie(
                    labels=["现金类（应急备用金）", "其他可投资金融资产"],
                    values=[structure["cash_equivalent"], structure["other_investable"]],
                    hole=0.55,
                    sort=False,
                    marker=dict(colors=["#5B8FF9", "#F6BD16"]),
                    textinfo="label+percent",
                    textposition="outside",
                    hovertemplate="%{label}<br>%{value:,.0f} 元<br>占比 %{percent}<extra></extra>",
                )
            )
            fig.update_layout(
                margin=dict(t=30, b=10, l=10, r=10),
                height=330,
                showlegend=False,
            )
            st.plotly_chart(fig, width="stretch")
            st.caption("口径：应急备用金视为可投资金融资产中的现金类部分。")

    with right:
        st.markdown("##### 客户基本信息")
        info = {
            "客户编号": client.client_id,
            "年龄区间": client.age_group,
            "投资期限": client.investment_horizon,
            "流动性需求": client.liquidity_need,
            "投资目标": client.investment_goal,
            "投资经验": client.investment_experience,
            "税后月收入": fmt_amount(client.monthly_income),
            "每月必要支出": fmt_amount(client.monthly_expenses),
            "可投资金融资产": fmt_amount(client.investable_assets),
            "应急备用金": fmt_amount(client.emergency_fund),
            "总负债": fmt_amount(client.total_liabilities),
        }
        st.dataframe(
            pd.DataFrame({"字段": list(info.keys()), "内容": list(info.values())}),
            hide_index=True,
            width="stretch",
        )

    with st.expander("计算口径与预警阈值说明"):
        st.markdown(
            f"""
            - **月度结余** = 税后月收入 − 每月必要支出（可为负）。
            - **应急资金覆盖月数** = 应急备用金 ÷ 每月必要支出；月支出为 0 时返回空值，页面显示“—”。
            - **现金类资产占比** = 应急备用金 ÷ 可投资金融资产；可投资资产为 0 时显示“—”。
            - **金融净资产** = 可投资金融资产 − 总负债（演示口径，不区分负债是否对应自住房等非金融资产）。
            - **预警阈值（演示设定，不是行业标准，也不构成建议）**：覆盖月数低于 {LOW_COVERAGE_MONTHS:.0f} 个月提示不足，
              高于 {HIGH_COVERAGE_MONTHS:.0f} 个月提示现金类占比偏高。
            - 所有输入均为虚构演示数据，校验规则见 `docs/DATA_DICTIONARY.md`，口径见 `docs/METHODOLOGY.md`。
            """
        )


def manual_input() -> None:
    """手动输入虚构客户信息并即时校验。"""
    st.subheader("填写虚构客户信息")
    st.caption("带 * 为必填；金额单位为人民币元，不得为负数；缺失字段会明确报错，不会静默补默认值。")

    col1, col2, col3 = st.columns(3)

    with col1:
        client_id = st.text_input("客户编号 *", value="", placeholder="DEMO-9001", key="m_client_id")
        age_group = st.selectbox(
            "年龄区间 *", AGE_GROUPS, index=None, placeholder="请选择", key="m_age_group"
        )
        monthly_income = st.number_input(
            "税后月收入（元）*", value=None, step=1000.0, placeholder="例如 20000", key="m_income"
        )
        monthly_expenses = st.number_input(
            "每月必要支出（元）*", value=None, step=500.0, placeholder="例如 8000", key="m_expenses"
        )

    with col2:
        investable_assets = st.number_input(
            "可投资金融资产（元）*", value=None, step=10000.0, placeholder="例如 500000", key="m_assets"
        )
        emergency_fund = st.number_input(
            "应急备用金（元）*", value=None, step=5000.0, placeholder="例如 50000", key="m_emergency"
        )
        total_liabilities = st.number_input(
            "总负债（元）*", value=0.0, step=10000.0, placeholder="无负债填 0", key="m_liabilities"
        )
        investment_horizon = st.selectbox(
            "投资期限 *", INVESTMENT_HORIZONS, index=None, placeholder="请选择", key="m_horizon"
        )

    with col3:
        liquidity_need = st.selectbox(
            "流动性需求 *", LIQUIDITY_NEEDS, index=None, placeholder="请选择", key="m_liquidity"
        )
        investment_goal = st.selectbox(
            "投资目标 *", INVESTMENT_GOALS, index=None, placeholder="请选择", key="m_goal"
        )
        investment_experience = st.selectbox(
            "投资经验 *", EXPERIENCE_LEVELS, index=None, placeholder="请选择", key="m_experience"
        )

    data = {
        "client_id": client_id,
        "age_group": age_group,
        "monthly_income": monthly_income,
        "monthly_expenses": monthly_expenses,
        "investable_assets": investable_assets,
        "emergency_fund": emergency_fund,
        "total_liabilities": total_liabilities,
        "investment_horizon": investment_horizon,
        "liquidity_need": liquidity_need,
        "investment_goal": investment_goal,
        "investment_experience": investment_experience,
    }

    # 尚未开始填写时只给引导，不刷一屏报错
    untouched = all(
        value is None or (isinstance(value, str) and value.strip() == "")
        for key, value in data.items()
        if key != "total_liabilities"
    )
    if untouched:
        st.info("请填写左侧客户信息，系统将在校验通过后生成画像。")
        return

    errors = validate_client_input(data)
    if errors:
        st.error(f"输入校验未通过（{len(errors)} 项）：")
        for message in errors:
            st.markdown(f"- {message}")
        return

    client = parse_client(data)
    st.success("校验通过，已生成客户画像。")
    st.divider()
    render_profile(client)


def demo_mode() -> None:
    """从 data/sample/demo_clients.csv 选择示例客户。"""
    df = load_clients_csv(DEMO_CLIENTS_PATH)
    issues = validate_clients_dataframe(df)
    if issues:
        st.error("示例客户数据校验未通过，请检查 data/sample/demo_clients.csv：")
        st.json(issues)
        return

    labels = {
        row["client_id"]: (
            f"{row['client_id']} ｜ {row['age_group']} ｜ {row['investment_goal']} ｜ "
            f"{row['investment_horizon']} ｜ 流动性{row['liquidity_need']}"
        )
        for _, row in df.iterrows()
    }
    selected = st.selectbox(
        "选择示例客户",
        options=list(labels.keys()),
        format_func=lambda key: labels[key],
        key="demo_client_id",
    )
    st.caption(f"示例客户共 {len(df)} 位，全部为虚构数据（{DEMO_CLIENTS_PATH.name}）。")
    client = parse_client(get_client_record(df, selected))
    st.divider()
    render_profile(client)


st.title("客户画像")
st.caption("客户信息与财务画像 · 虚构演示客户 · 不包含任何真实客户信息")

mode = st.radio(
    "数据来源",
    options=[MODE_DEMO, MODE_MANUAL],
    horizontal=True,
    key="client_source_mode",
)

if mode == MODE_DEMO:
    demo_mode()
else:
    manual_input()

st.divider()
st.caption(DISCLAIMER)
