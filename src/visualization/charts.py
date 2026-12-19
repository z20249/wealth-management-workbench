"""组合分析图表（Plotly）。

只负责把已经算好的数据画成图：权重字典、净值序列、回撤序列、相关性矩阵、风险贡献表。
不包含任何指标计算；计算全部在 src/portfolio/ 中完成。
"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from src.portfolio.allocation import ASSET_CLASSES, ASSET_LABELS

ASSET_COLORS: dict[str, str] = {
    "cash": "#5B8FF9",
    "fixed_income": "#61DDAA",
    "equity": "#F6BD16",
    "gold": "#E8684A",
}

MODEL_COLORS: tuple[str, ...] = ("#8C8C8C", "#7B61FF", "#FF7A45")
CURRENT_COLOR = "#1F3B73"
DRAWDOWN_COLOR = "#E8684A"
BASELINE_COLOR = "#BFBFBF"


def allocation_donut(weights: dict[str, float]) -> go.Figure:
    """配置环图：四类资产权重（weights 为 0–1 小数，图内显示百分比）。"""
    labels = [ASSET_LABELS[a] for a in ASSET_CLASSES]
    values = [weights[a] * 100.0 for a in ASSET_CLASSES]
    colors = [ASSET_COLORS[a] for a in ASSET_CLASSES]

    fig = go.Figure(
        go.Pie(
            labels=labels,
            values=values,
            hole=0.55,
            sort=False,
            marker=dict(colors=colors),
            textinfo="label+percent",
            textposition="outside",
            hovertemplate="%{label}<br>权重 %{value:.1f}%<extra></extra>",
        )
    )
    fig.update_layout(margin=dict(t=30, b=10, l=10, r=10), height=340, showlegend=False)
    return fig


def nav_curve(
    current_nav: pd.Series,
    model_navs: dict[str, pd.Series],
    current_label: str = "当前组合",
) -> go.Figure:
    """累计净值曲线：当前组合加粗实线，三套示例组合为虚线（模型净值 = 期初 1.00 起的累计净值）。"""
    fig = go.Figure()

    for index, (name, nav) in enumerate(model_navs.items()):
        fig.add_trace(
            go.Scatter(
                x=[str(i) for i in nav.index],
                y=nav.to_numpy(),
                mode="lines",
                name=name,
                line=dict(color=MODEL_COLORS[index % len(MODEL_COLORS)], width=1.6, dash="dot"),
                hovertemplate=f"{name}<br>%{{x}}<br>净值 %{{y:.4f}}<extra></extra>",
            )
        )

    fig.add_trace(
        go.Scatter(
            x=[str(i) for i in current_nav.index],
            y=current_nav.to_numpy(),
            mode="lines",
            name=current_label,
            line=dict(color=CURRENT_COLOR, width=3.2),
            hovertemplate=f"{current_label}<br>%{{x}}<br>净值 %{{y:.4f}}<extra></extra>",
        )
    )

    fig.add_hline(y=1.0, line_dash="dot", line_color=BASELINE_COLOR, line_width=1)
    fig.update_layout(
        height=400,
        margin=dict(t=50, b=10, l=10, r=10),
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        xaxis=dict(title="月份", nticks=10),
        yaxis=dict(title="累计净值（期初 = 1.00）"),
    )
    return fig


def drawdown_area(drawdown: pd.Series) -> go.Figure:
    """回撤面积图：drawdown 为 ≤ 0 的小数序列，图内显示为百分比。"""
    fig = go.Figure(
        go.Scatter(
            x=[str(i) for i in drawdown.index],
            y=drawdown.to_numpy() * 100.0,
            mode="lines",
            fill="tozeroy",
            line=dict(color=DRAWDOWN_COLOR, width=1.5),
            fillcolor="rgba(232, 104, 74, 0.22)",
            name="回撤",
            hovertemplate="%{x}<br>回撤 %{y:.2f}%<extra></extra>",
        )
    )
    fig.update_layout(
        height=230,
        margin=dict(t=30, b=10, l=10, r=10),
        showlegend=False,
        xaxis=dict(nticks=10),
        yaxis=dict(title="回撤（%）", ticksuffix="%"),
    )
    return fig


def correlation_heatmap(correlation: pd.DataFrame) -> go.Figure:
    """相关性热力图：正相关偏红、负相关偏蓝，z 轴固定 −1 ~ 1。"""
    labels = [ASSET_LABELS[a] for a in correlation.columns]
    values = correlation.to_numpy()
    text = [[f"{value:.2f}" for value in row] for row in values]

    fig = go.Figure(
        go.Heatmap(
            z=values,
            x=labels,
            y=labels,
            text=text,
            texttemplate="%{text}",
            zmin=-1,
            zmax=1,
            zmid=0,
            colorscale="RdBu",
            reversescale=True,
            colorbar=dict(title="ρ"),
            hovertemplate="%{y} × %{x}<br>ρ = %{z:.2f}<extra></extra>",
        )
    )
    fig.update_layout(
        height=380,
        margin=dict(t=30, b=10, l=10, r=10),
        xaxis=dict(tickangle=-20),
        yaxis=dict(autorange="reversed"),
    )
    return fig


def risk_contribution_bar(table: pd.DataFrame) -> go.Figure:
    """风险贡献占比横向条形图：table 需含 asset 与 risk_share 两列（NaN 行自动跳过）。"""
    data = table.dropna(subset=["risk_share"]).sort_values("risk_share", ascending=True)
    labels = [ASSET_LABELS[a] for a in data["asset"]]
    values = data["risk_share"].to_numpy() * 100.0
    colors = [ASSET_COLORS[a] for a in data["asset"]]
    x_max = max(float(values.max()) * 1.25, 5.0) if len(values) else 5.0

    fig = go.Figure(
        go.Bar(
            x=values,
            y=labels,
            orientation="h",
            marker_color=colors,
            text=[f"{value:.1f}%" for value in values],
            textposition="outside",
            hovertemplate="%{y}<br>风险贡献占比 %{x:.1f}%<extra></extra>",
        )
    )
    fig.update_layout(
        height=300,
        margin=dict(t=20, b=10, l=10, r=40),
        xaxis=dict(title="风险贡献占比（%）", range=[0, x_max]),
    )
    return fig
