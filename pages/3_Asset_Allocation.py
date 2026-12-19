"""资产配置与组合分析页面：权重输入 → 校验 → 组合指标、配置图与表现图。

对应计划书「模块三：示例资产配置方案」与「模块四：组合风险收益分析」。
权重校验、指标计算全部在 src/portfolio/ 中完成；本页面只做输入、调用、格式化与展示。
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

# 允许在项目根目录直接运行本页面脚本（streamlit run pages/3_Asset_Allocation.py）
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
import streamlit as st

from config.settings import APP_TITLE, DISCLAIMER
from src.data.synthetic_returns import (
    DEFAULT_RETURNS_PATH,
    SELECTED_SEED,
    load_synthetic_returns,
)
from src.portfolio.allocation import (
    ASSET_CLASSES,
    ASSET_LABELS,
    MODEL_PORTFOLIO_NAMES,
    PortfolioWeights,
    allocation_amounts,
    concentration_hhi,
    low_volatility_weight,
    model_portfolio,
    parse_weights,
    validate_weights,
    weight_differences,
)
from src.portfolio.metrics import (
    DEFAULT_RISK_FREE_ANNUAL,
    PortfolioEvaluation,
    evaluate_portfolio,
)
from src.visualization import charts

st.set_page_config(page_title=f"资产配置与组合分析 · {APP_TITLE}", layout="wide")

SOURCE_MODEL = "示例模型组合"
SOURCE_CUSTOM = "自定义权重"

# 自定义权重的初始值：平衡示例 15 / 40 / 35 / 10（百分数）
CUSTOM_DEFAULT_PERCENT: dict[str, float] = {
    "cash": 15.0,
    "fixed_income": 40.0,
    "equity": 35.0,
    "gold": 10.0,
}


@st.cache_data(show_spinner=False)
def load_returns_cached(path_text: str) -> pd.DataFrame:
    """读取入库的模拟收益 CSV（只读、带缓存，不改变数据内容）。"""
    return load_synthetic_returns(path_text)


def fmt_pct(value: float | None, digits: int = 2) -> str:
    return "—" if value is None else f"{value:.{digits}%}"


def fmt_number(value: float | None, digits: int = 2) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def allocation_detail_table(
    weights: PortfolioWeights,
    benchmark: PortfolioWeights,
    total_amount: float,
) -> pd.DataFrame:
    amounts = allocation_amounts(weights, total_amount)
    differences = weight_differences(weights, benchmark)
    current = weights.as_dict()
    rows = []
    for asset in ASSET_CLASSES:
        diff = differences[asset]
        rows.append(
            {
                "资产类别": ASSET_LABELS[asset],
                "权重": f"{current[asset]:.1%}",
                "金额（元）": f"{amounts[asset]:,.0f}",
                "相对基准（百分点）": "0.0" if abs(diff) < 1e-12 else f"{diff * 100:+.1f}",
            }
        )
    return pd.DataFrame(rows)


def comparison_table(
    entries: list[tuple[str, PortfolioEvaluation, PortfolioWeights]],
) -> pd.DataFrame:
    rows = []
    for label, evaluation, weights in entries:
        m = evaluation.metrics
        rows.append(
            {
                "组合": label,
                "累计收益率": fmt_pct(m.cumulative_return),
                "年化收益率": fmt_pct(m.annualized_return),
                "年化波动率": fmt_pct(m.annualized_volatility),
                "最大回撤": fmt_pct(m.max_drawdown),
                "Sharpe Ratio": fmt_number(m.sharpe_ratio),
                "HHI 集中度": f"{concentration_hhi(weights):.3f}",
            }
        )
    return pd.DataFrame(rows)


def risk_contribution_table(risk_table: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for _, item in risk_table.iterrows():
        share = item["risk_share"]
        undefined = pd.isna(share)
        rows.append(
            {
                "资产类别": ASSET_LABELS[item["asset"]],
                "权重": f"{item['weight']:.1%}",
                "风险贡献占比": "—" if undefined else f"{share:.1%}",
                "年化风险贡献（百分点）": (
                    "—" if undefined else f"{item['risk_contribution'] * math.sqrt(12) * 100:.2f}"
                ),
            }
        )
    return pd.DataFrame(rows)


def render_results(
    weights: PortfolioWeights,
    current_label: str,
    is_model: bool,
    selected_model: str | None,
    benchmark: PortfolioWeights,
    benchmark_name: str,
    total_amount: float,
    risk_free_annual: float,
    returns_df: pd.DataFrame,
) -> None:
    evaluation = evaluate_portfolio(returns_df, weights, risk_free_annual=risk_free_annual)
    model_evaluations = {
        name: evaluate_portfolio(returns_df, model_portfolio(name), risk_free_annual=risk_free_annual)
        for name in MODEL_PORTFOLIO_NAMES
    }
    metrics = evaluation.metrics

    # 1) 指标卡
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(
        "累计收益率",
        fmt_pct(metrics.cumulative_return),
        help=f"Π(1 + 月度收益) − 1，观察期 {len(evaluation.monthly_returns)} 个月。",
    )
    c2.metric(
        "年化收益率",
        fmt_pct(metrics.annualized_return),
        help="几何年化：(1 + 累计收益)^(12 / 月数) − 1。",
    )
    c3.metric(
        "年化波动率",
        fmt_pct(metrics.annualized_volatility),
        help="月度样本标准差（ddof=1）× √12；不足 2 期显示“—”。",
    )
    c4.metric(
        "最大回撤",
        fmt_pct(metrics.max_drawdown),
        help="在含期初 1.00 的净值序列上：min(NAV / 历史峰值 − 1)，≤ 0。",
    )

    d1, d2, d3, d4 = st.columns(4)
    d1.metric(
        "Sharpe Ratio",
        fmt_number(metrics.sharpe_ratio),
        help=f"月度超额收益（无风险利率 {risk_free_annual:.2%}/年 折算为月度）均值 ÷ 标准差 × √12；标准差为 0 时显示“—”。",
    )
    d2.metric(
        "HHI 集中度",
        f"{concentration_hhi(weights):.3f}",
        help="Σ 权重²，只反映权重集中程度，不等于风险水平；四类资产等权 = 0.25。",
    )
    d3.metric(
        "现金及低波动资产占比",
        fmt_pct(low_volatility_weight(weights)),
        help="现金及货币类权重 + 固收类权重。",
    )
    d4.metric(
        "模拟数据期数",
        f"{len(returns_df)} 个月",
        help=f"synthetic data（seed={SELECTED_SEED}），非真实市场数据。",
    )

    # 2) 配置环图 + 配置明细
    st.subheader("资产配置")
    left, right = st.columns([5, 6])
    with left:
        st.plotly_chart(charts.allocation_donut(weights.as_dict()), width="stretch")
    with right:
        st.markdown(f"**配置明细**（对比基准：{benchmark_name}；可投资金额 {total_amount:,.0f} 元）")
        st.dataframe(
            allocation_detail_table(weights, benchmark, total_amount),
            hide_index=True,
            width="stretch",
        )
        st.caption("金额 = 权重 × 可投资金额，仅用于展示，不影响收益率与风险指标；差异单位为百分点（权重差 × 100）。")

    # 3) 组合表现图
    st.subheader("组合表现（模拟月度收益，每月末按目标权重再平衡）")
    model_navs = {
        name: model_evaluations[name].nav
        for name in MODEL_PORTFOLIO_NAMES
        if not (is_model and name == selected_model)
    }
    st.plotly_chart(charts.nav_curve(evaluation.nav, model_navs, current_label=current_label), width="stretch")
    st.plotly_chart(charts.drawdown_area(evaluation.drawdown), width="stretch")
    st.caption("净值期初 = 1.00；回撤 = 净值 ÷ 历史峰值 − 1。示例组合为演示参数，不构成投资建议。")

    # 4) 指标对比表
    st.markdown("**指标对比（三套示例组合 + 当前组合）**")
    entries: list[tuple[str, PortfolioEvaluation, PortfolioWeights]] = [
        (name, model_evaluations[name], model_portfolio(name)) for name in MODEL_PORTFOLIO_NAMES
    ]
    if not is_model:
        entries.append((current_label, evaluation, weights))
    st.dataframe(comparison_table(entries), hide_index=True, width="stretch")
    st.caption(
        f"同一段模拟收益、同一无风险利率（{risk_free_annual:.2%}/年）；Sharpe 的无风险利率、收益频率与年化口径保持一致。"
    )

    # 5) 相关性矩阵 + 风险贡献
    st.subheader("相关性与风险贡献")
    left, right = st.columns([5, 6])
    with left:
        st.markdown("**相关性矩阵**（60 个月 Pearson，不年化）")
        st.plotly_chart(charts.correlation_heatmap(evaluation.correlation), width="stretch")
    with right:
        st.markdown("**资产风险贡献**（基于月度样本协方差矩阵，ddof=1）")
        risk_result = evaluation.risk_contribution
        if risk_result.table["risk_share"].isna().all():
            st.info("组合波动率为 0，风险贡献占比无定义（显示为“—”）。")
        else:
            st.plotly_chart(charts.risk_contribution_bar(risk_result.table), width="stretch")
        st.dataframe(risk_contribution_table(risk_result.table), hide_index=True, width="stretch")
        st.caption("风险贡献占比合计 100%，绝对贡献合计等于年化波动率；只使用二阶矩（协方差），不含尾部风险。")

    # 6) 口径与局限
    with st.expander("口径与局限（公式、频率、年化约定）"):
        st.markdown(
            f"""
            - **组合月度收益**：`r_p,t = Σ w_i · r_i,t`，假设每月末按目标权重再平衡，忽略交易成本与税费。
            - **净值 / 累计收益率**：`NAV_0 = 1.00`，`NAV_t = Π(1 + r_p,k)`；`累计收益 = NAV_N − 1`。
            - **年化收益率**：`(1 + 累计收益)^(12 / N) − 1`（几何年化，不用“月度均值 × 12”）。
            - **年化波动率**：月度样本标准差（ddof=1）× √12。
            - **最大回撤**：`min(NAV_t / 历史峰值 − 1)`，含期初 1.00，结果 ≤ 0。
            - **Sharpe Ratio**：无风险利率按年给（当前 {risk_free_annual:.2%}），几何折算为月度 `(1 + rf)^(1/12) − 1`；
              月度超额收益均值 ÷ 标准差（ddof=1）× √12。
            - **相关性**：60 个月 Pearson 相关系数，不年化。
            - **风险贡献**：`σ_p = √(wᵀΣw)`，`RC_i = w_i(Σw)_i / σ_p`，占比 `= w_i(Σw)_i / (wᵀΣw)`。
            - **HHI**：`Σ w_i²`，只反映权重集中程度；四类资产等权 = 0.25，单一资产 = 1.00。
            - **局限**：收益数据为固定种子的多元正态模拟（非真实市场）；历史 / 模拟统计不代表未来；未模拟交易成本、税费、再平衡摩擦与尾部风险。
            """
        )


# ---------------------------------------------------------------------------
# 页面主体
# ---------------------------------------------------------------------------

st.title("资产配置与组合分析")
st.caption("示例资产配置 · 模拟月度收益 · 组合风险收益指标")

st.info(
    f"本页使用固定随机种子（seed={SELECTED_SEED}）生成的**模拟月度收益（synthetic data）**，"
    "不是真实市场行情；示例组合权重为演示参数，不构成投资建议，也不构成任何产品适当性匹配结论。"
)

returns_df = load_returns_cached(str(DEFAULT_RETURNS_PATH))
st.caption(
    f"模拟数据：{DEFAULT_RETURNS_PATH.name} ｜ {len(returns_df)} 个月"
    f"（{returns_df.index[0]} ~ {returns_df.index[-1]}）｜ 四类资产：现金及货币类 / 固收类 / 权益类 / 黄金类"
)

# ---- 输入区 ----
with st.container(border=True):
    st.markdown("**配置输入**")
    source = st.radio("配置来源", options=[SOURCE_MODEL, SOURCE_CUSTOM], horizontal=True, key="alloc_source")

    selected_model: str | None = None
    raw_weights: dict[str, float] | None = None

    if source == SOURCE_MODEL:
        selected_model = st.selectbox("示例模型组合", options=list(MODEL_PORTFOLIO_NAMES), key="alloc_model")
        st.caption(
            "防御示例 30/50/10/10 ｜ 平衡示例 15/40/35/10 ｜ 成长示例 10/25/55/10"
            "（现金及货币类 / 固收类 / 权益类 / 黄金类）"
        )
    else:
        st.caption("输入四类资产权重（百分比），合计必须等于 100%；不等于 100% 时阻止计算，不做自动归一化。")
        cols = st.columns(4)
        percent_inputs: dict[str, float] = {}
        for column, asset in zip(cols, ASSET_CLASSES):
            with column:
                percent_inputs[asset] = st.number_input(
                    f"{ASSET_LABELS[asset]}（%）",
                    min_value=0.0,
                    max_value=100.0,
                    value=CUSTOM_DEFAULT_PERCENT[asset],
                    step=5.0,
                    format="%.1f",
                    key=f"alloc_w_{asset}",
                )
        total_percent = sum(percent_inputs.values())
        st.markdown(f"**权重合计：{total_percent:.2f}%**")
        raw_weights = {asset: percent_inputs[asset] / 100.0 for asset in ASSET_CLASSES}

    in1, in2, in3 = st.columns(3)
    with in1:
        total_amount = st.number_input(
            "可投资金额（元，仅用于金额展示）",
            min_value=0.0,
            value=500000.0,
            step=10000.0,
            format="%.0f",
            key="alloc_amount",
        )
    with in2:
        risk_free_percent = st.number_input(
            "无风险利率（年化 %）",
            min_value=0.0,
            max_value=10.0,
            value=DEFAULT_RISK_FREE_ANNUAL * 100.0,
            step=0.1,
            format="%.1f",
            key="alloc_rf",
        )
    with in3:
        benchmark_name = st.selectbox(
            "对比基准示例组合",
            options=list(MODEL_PORTFOLIO_NAMES),
            index=1,
            key="alloc_benchmark",
        )

# ---- 权重校验 ----
weights: PortfolioWeights | None = None
errors: list[str] = []

if source == SOURCE_MODEL:
    assert selected_model is not None
    weights = model_portfolio(selected_model)
    current_label = f"{selected_model}（当前）"
else:
    assert raw_weights is not None
    errors = validate_weights(raw_weights)
    if not errors:
        weights = parse_weights(raw_weights)
    current_label = "自定义组合（当前）"

if errors:
    st.error("权重校验未通过，已阻止计算：")
    for message in errors:
        st.markdown(f"- {message}")
else:
    assert weights is not None
    render_results(
        weights=weights,
        current_label=current_label,
        is_model=(source == SOURCE_MODEL),
        selected_model=selected_model,
        benchmark=model_portfolio(benchmark_name),
        benchmark_name=benchmark_name,
        total_amount=total_amount,
        risk_free_annual=risk_free_percent / 100.0,
        returns_df=returns_df,
    )

st.divider()
st.caption(DISCLAIMER)
