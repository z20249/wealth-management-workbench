"""压力测试图表（Plotly）：情景对比分组柱状图、逐资产损益贡献条形图。

只负责把已算好的数据画成图，不含任何计算逻辑；新建文件，不改动 charts.py。
只读复用 charts.ASSET_COLORS 作为四类资产配色。
"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from src.portfolio.allocation import ASSET_LABELS
from src.visualization.charts import ASSET_COLORS

PORTFOLIO_COLORS: tuple[str, ...] = ("#8C8C8C", "#7B61FF", "#FF7A45")
POSITIVE_COLOR = "#D14343"  # 正损益：红色（A 股习惯：红涨绿跌）
NEGATIVE_COLOR = "#2E8B57"  # 负损益：绿色
BASELINE_COLOR = "#BFBFBF"


def scenario_comparison_chart(comparison: pd.DataFrame) -> go.Figure:
    """情景对比分组柱状图：x = 情景，每个情景一组柱 = 各组合情景收益率（%）。

    comparison：行 = 情景名称，列 = 组合名称，值 = 组合情景收益率（小数）。
    """
    scenarios = [str(label) for label in comparison.index]
    fig = go.Figure()

    for index, column in enumerate(comparison.columns):
        values = comparison[column].to_numpy(dtype=float) * 100.0
        fig.add_trace(
            go.Bar(
                name=str(column),
                x=scenarios,
                y=values,
                marker_color=PORTFOLIO_COLORS[index % len(PORTFOLIO_COLORS)],
                text=[f"{value:.2f}%" for value in values],
                textposition="outside",
                hovertemplate=f"{column}<br>%{{x}}<br>组合情景收益率 %{{y:.2f}}%<extra></extra>",
            )
        )

    flat = comparison.to_numpy(dtype=float) * 100.0
    y_min, y_max = float(flat.min()), float(flat.max())
    top = max(0.0, y_max) + 2.5
    bottom = min(0.0, y_min) * 1.25 if y_min < 0 else 0.0

    fig.update_layout(
        barmode="group",
        height=380,
        margin=dict(t=50, b=10, l=10, r=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        xaxis=dict(title="情景"),
        yaxis=dict(title="组合情景收益率（%）", ticksuffix="%", range=[bottom, top]),
    )
    return fig


def pnl_contribution_bar(table: pd.DataFrame) -> go.Figure:
    """逐资产损益贡献条形图：x = 资产类别，y = 损益金额（元）；正红负绿。

    table：evaluate_stress / evaluate_scenario 返回的明细表（含 asset、pnl_amount 列）。
    """
    labels = [ASSET_LABELS[asset] for asset in table["asset"]]
    values = table["pnl_amount"].to_numpy(dtype=float)
    colors = [POSITIVE_COLOR if value >= 0 else NEGATIVE_COLOR for value in values]
    text = ["0.00" if abs(value) < 1e-9 else f"{value:+,.2f}" for value in values]

    fig = go.Figure(
        go.Bar(
            x=labels,
            y=values,
            marker_color=colors,
            text=text,
            textposition="outside",
            hovertemplate="%{x}<br>损益 %{y:,.2f} 元<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_color=BASELINE_COLOR, line_width=1)

    y_min, y_max = float(values.min()), float(values.max())
    top = max(y_max * 1.3, 0.0)
    bottom = min(y_min * 1.3, 0.0)
    if top == 0.0 and bottom == 0.0:
        top = 1.0

    fig.update_layout(
        height=320,
        margin=dict(t=30, b=10, l=10, r=10),
        showlegend=False,
        xaxis=dict(title="资产类别"),
        yaxis=dict(title="损益金额（元）", range=[bottom, top]),
    )
    return fig
