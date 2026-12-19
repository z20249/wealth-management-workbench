"""情景压力测试与对比页面：单期加权冲击 → 金额变化、损益贡献、多组合对比。

对应计划书「模块五：情景压力测试」与第 4 周任务。
冲击校验、压力测试计算、多组合对比全部在 src/portfolio/stress_test.py；
本页面只负责输入、调用、格式化与展示，不写任何计算公式。
"""
from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

# 允许在项目根目录直接运行本页面脚本（streamlit run pages/4_Stress_Test.py）
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
import streamlit as st

from config.settings import APP_TITLE, DISCLAIMER
from src.portfolio.allocation import ASSET_CLASSES, ASSET_LABELS, MODEL_PORTFOLIO_NAMES, model_portfolio
from src.portfolio.stress_test import (
    DEFAULT_SCENARIOS,
    DEFAULT_SCENARIO_NAMES,
    EXTREME_LOSS_THRESHOLD,
    EXTREME_SHOCK_THRESHOLD,
    Scenario,
    evaluate_scenario,
    parse_shocks,
    scenario_comparison,
    scenario_spread,
    validate_shocks,
)
from src.visualization import stress_charts

st.set_page_config(page_title=f"情景压力测试 · {APP_TITLE}", layout="wide")


def shock_key(scenario_index: int, asset: str) -> str:
    return f"stress_{scenario_index}_{asset}"


def fmt_amount(value: float) -> str:
    return f"{value:,.2f} 元"


def fmt_shock(value: float) -> str:
    return "0.0%" if abs(value) < 1e-12 else f"{value:+.1%}"


def fmt_pp(value: float) -> str:
    return "0.00" if abs(value) < 1e-12 else f"{value:+.2f}"


def comparison_table(comparison: pd.DataFrame, spread: pd.Series) -> pd.DataFrame:
    rows = []
    for scenario_name in comparison.index:
        row: dict[str, str] = {"情景": str(scenario_name)}
        for column in comparison.columns:
            row[str(column)] = f"{float(comparison.loc[scenario_name, column]):.2%}"
        row["最大差异（百分点）"] = f"{float(spread.loc[scenario_name]) * 100:.2f}"
        rows.append(row)
    return pd.DataFrame(rows)


def detail_table(result) -> pd.DataFrame:
    rows = []
    for _, item in result.table.iterrows():
        rows.append(
            {
                "资产类别": ASSET_LABELS[item["asset"]],
                "权重": f"{item['weight']:.1%}",
                "假设冲击": fmt_shock(float(item["shock"])),
                "冲击前金额（元）": f"{item['pre_amount']:,.2f}",
                "冲击后金额（元）": f"{item['post_amount']:,.2f}",
                "损益金额（元）": f"{item['pnl_amount']:,.2f}",
                "收益率贡献（百分点）": fmt_pp(float(item["return_contribution"]) * 100.0),
            }
        )
    rows.append(
        {
            "资产类别": "合计",
            "权重": "100.0%",
            "假设冲击": "—",
            "冲击前金额（元）": f"{result.pre_amount:,.2f}",
            "冲击后金额（元）": f"{result.post_amount:,.2f}",
            "损益金额（元）": f"{result.pnl_amount:,.2f}",
            "收益率贡献（百分点）": fmt_pp(result.portfolio_return * 100.0),
        }
    )
    return pd.DataFrame(rows)


def render_results(scenarios: list[Scenario], total_amount: float) -> None:
    portfolios = {name: model_portfolio(name) for name in MODEL_PORTFOLIO_NAMES}
    results = {
        (scenario.name, portfolio_name): evaluate_scenario(weights, scenario, total_amount)
        for scenario in scenarios
        for portfolio_name, weights in portfolios.items()
    }

    # 1) 极端值提示（黄色警告，不阻止计算；同一提示只显示一次）
    warnings: list[str] = []
    for result in results.values():
        for message in result.warnings:
            if message not in warnings:
                warnings.append(message)
    if warnings:
        st.warning("**极端值提示（不阻止计算）：**\n\n" + "\n".join(f"- {message}" for message in warnings))

    # 2) 多组合情景对比
    st.subheader("多组合情景对比")
    comparison = scenario_comparison(portfolios, scenarios)
    spread = scenario_spread(comparison)
    st.plotly_chart(stress_charts.scenario_comparison_chart(comparison), width="stretch")
    st.dataframe(comparison_table(comparison, spread), hide_index=True, width="stretch")
    st.caption(
        "行 = 情景，列 = 组合（单元格为组合情景收益率）；最大差异 = 同一情景下最高与最低组合收益率之差（百分点）。"
        "三套示例组合为演示参数，不构成投资建议。"
    )

    # 3) 单情景金额明细
    st.subheader("单个情景的金额明细")
    select_left, select_right = st.columns(2)
    with select_left:
        scenario_name = st.selectbox(
            "查看情景",
            options=[scenario.name for scenario in scenarios],
            index=0,
            key="stress_detail_scenario",
        )
    with select_right:
        portfolio_name = st.selectbox(
            "查看组合",
            options=list(MODEL_PORTFOLIO_NAMES),
            index=1,
            key="stress_detail_portfolio",
        )

    result = results[(scenario_name, portfolio_name)]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("冲击前金额", fmt_amount(result.pre_amount))
    c2.metric("冲击后金额", fmt_amount(result.post_amount))
    c3.metric(
        "组合损益金额",
        fmt_amount(result.pnl_amount),
        help="= 冲击后金额 − 冲击前金额 = Σ 各资产损益金额。",
    )
    c4.metric(
        "组合情景收益率",
        f"{result.portfolio_return:.2%}",
        help="= Σ 权重 × 假设冲击（单期加权冲击，不再平衡、不含费用税费）。",
    )

    st.markdown(f"**{scenario_name} × {portfolio_name}：逐资产明细**")
    st.dataframe(detail_table(result), hide_index=True, width="stretch")
    st.plotly_chart(stress_charts.pnl_contribution_bar(result.table), width="stretch")
    st.caption(
        "条形图配色：正损益红色、负损益绿色；收益率贡献（百分点）= 权重 × 假设冲击 × 100，合计等于组合情景收益率 × 100。"
    )


def render_method_notes() -> None:
    st.divider()
    st.subheader("口径说明与局限")
    st.markdown(
        f"""
        - **组合情景收益率**：`R_p = Σ w_i · s_i`（单期加权冲击）；资产冲击后金额 `V_1,i = w_i · V_0 · (1 + s_i)`；
          损益 `ΔV_i = w_i · V_0 · s_i`；组合冲击后金额 `V_1 = V_0 · (1 + R_p)`，`ΔV = Σ ΔV_i`。
        - **不再平衡、不含费用与税费**：冲击按单期一次性施加，不模拟期间调仓、交易成本、税费与流动性折价。
        - **口径区分**：压力测试是单期人为假设冲击，与第 3 周的最大回撤（序列峰值到谷值）口径不同，允许比历史最大回撤更极端——
          它回答的是“如果发生某种冲击会怎样”，不是“历史上最差发生过什么”，也不是预测。
        - **演示阈值（非行业标准）**：`|冲击| > {EXTREME_SHOCK_THRESHOLD:.0%}` 触发资产级黄色警告、
          `组合情景收益率 < {EXTREME_LOSS_THRESHOLD:.0%}` 触发组合级黄色警告；两者都不阻止计算，
          与第 1 周 3 / 12 个月预警阈值同样性质。
        - **输入范围**：单个冲击合法范围 −100% ~ +100%；越界或缺失时阻止计算并逐条列出原因。
        - **页面范围**：本页第一版只提供三套示例组合的对比，不做自定义权重输入；自定义权重的压力测试可通过核心函数
          `evaluate_stress(weights, shocks, total_amount)` 计算（`weights` 为已校验的 `PortfolioWeights`）。
        - **局限**：不模拟动态相关性（冲击按资产独立给定）、流动性冲击、再平衡、费用、税费和投资者行为；
          单期一次性冲击，不模拟多期路径与恢复时间；冲击幅度是人为假设，不代表发生概率，不是预测，也不构成投资建议。
        """
    )


# ---------------------------------------------------------------------------
# 页面主体
# ---------------------------------------------------------------------------

st.title("情景压力测试与对比")
st.caption("单期加权冲击：组合情景收益率 = Σ 权重 × 假设冲击（不再平衡、不含费用税费）")

st.warning("情景参数为人为假设，不是预测；不模拟动态相关性、流动性冲击、再平衡、费用、税费和投资者行为。")

with st.container(border=True):
    st.markdown("**输入区**")
    total_amount = st.number_input(
        "可投资金额（元）",
        min_value=0.0,
        value=500000.0,
        step=10000.0,
        format="%.0f",
        key="stress_amount",
    )
    st.caption("可投资金额只影响金额展示（冲击前 / 冲击后 / 损益金额），不影响情景收益率；本页独立输入，不读取其他页面的数值。")

    tabs = st.tabs(list(DEFAULT_SCENARIO_NAMES))
    shock_inputs: dict[str, dict[str, float]] = {}
    for index, (tab, default) in enumerate(zip(tabs, DEFAULT_SCENARIOS)):
        with tab:
            st.caption(
                f"{default.note}。负值表示下跌（例如 -10 表示下跌 10%）；"
                "合法范围 −100% ~ +100%，越界将阻止计算。"
            )
            columns = st.columns(4)
            percents: dict[str, float] = {}
            for column, asset in zip(columns, ASSET_CLASSES):
                with column:
                    percents[asset] = st.number_input(
                        f"{ASSET_LABELS[asset]} 假设涨跌幅（%）",
                        value=default.shocks.as_dict()[asset] * 100.0,
                        step=1.0,
                        format="%.1f",
                        key=shock_key(index, asset),
                    )
            shock_inputs[default.name] = {asset: percents[asset] / 100.0 for asset in ASSET_CLASSES}

    if st.button("恢复三组默认情景", key="stress_reset"):
        for index in range(len(DEFAULT_SCENARIOS)):
            for asset in ASSET_CLASSES:
                st.session_state.pop(shock_key(index, asset), None)
        st.rerun()

errors: list[str] = []
for default in DEFAULT_SCENARIOS:
    for message in validate_shocks(shock_inputs[default.name]):
        errors.append(f"【{default.name}】{message}")

if errors:
    st.error("冲击校验未通过，已阻止计算：")
    for message in errors:
        st.markdown(f"- {message}")
else:
    scenarios = [
        replace(default, shocks=parse_shocks(shock_inputs[default.name]))
        for default in DEFAULT_SCENARIOS
    ]
    render_results(scenarios, total_amount)

render_method_notes()

st.divider()
st.caption(DISCLAIMER)
