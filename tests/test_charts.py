"""图表层冒烟测试：7 个 Plotly 构造函数返回 Figure、数据与配色约定正确（第 6 周审计补测）。"""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import pytest

from src.portfolio.allocation import ASSET_CLASSES, ASSET_LABELS, model_portfolio
from src.portfolio.metrics import evaluate_portfolio
from src.portfolio.stress_test import DEFAULT_SCENARIOS, evaluate_scenario
from src.visualization import charts, stress_charts


@pytest.fixture(scope="module")
def returns_df():
    from src.data.synthetic_returns import load_synthetic_returns

    return load_synthetic_returns()


def test_asset_colors_cover_all_asset_classes():
    assert set(charts.ASSET_COLORS) == set(ASSET_CLASSES)
    assert stress_charts.ASSET_COLORS is charts.ASSET_COLORS


def test_allocation_donut():
    weights = model_portfolio("平衡示例").as_dict()
    fig = charts.allocation_donut(weights)
    assert isinstance(fig, go.Figure)
    trace = fig.data[0]
    assert trace.type == "pie"
    assert trace.hole == pytest.approx(0.55)
    assert list(trace.labels) == [ASSET_LABELS[a] for a in ASSET_CLASSES]
    assert list(trace.values) == pytest.approx([weights[a] * 100.0 for a in ASSET_CLASSES])
    assert sum(trace.values) == pytest.approx(100.0)
    assert list(trace.marker.colors) == [charts.ASSET_COLORS[a] for a in ASSET_CLASSES]


def test_nav_curve(returns_df):
    ev = evaluate_portfolio(returns_df, model_portfolio("平衡示例"))
    model_navs = {
        "示例组合 A": evaluate_portfolio(returns_df, model_portfolio("防御示例")).nav,
        "示例组合 C": evaluate_portfolio(returns_df, model_portfolio("成长示例")).nav,
    }
    fig = charts.nav_curve(ev.nav, model_navs, current_label="示例组合 B（当前）")
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 3
    assert [t.name for t in fig.data[:2]] == ["示例组合 A", "示例组合 C"]
    assert fig.data[0].line.dash == "dot"
    assert fig.data[2].name == "示例组合 B（当前）"
    assert fig.data[2].line.width == pytest.approx(3.2)
    assert list(fig.data[2].y) == pytest.approx(ev.nav.to_numpy())


def test_drawdown_area(returns_df):
    ev = evaluate_portfolio(returns_df, model_portfolio("平衡示例"))
    fig = charts.drawdown_area(ev.drawdown)
    assert isinstance(fig, go.Figure)
    trace = fig.data[0]
    assert trace.fill == "tozeroy"
    assert list(trace.y) == pytest.approx(ev.drawdown.to_numpy() * 100.0)
    assert min(trace.y) == pytest.approx(ev.metrics.max_drawdown * 100.0)


def test_correlation_heatmap(returns_df):
    ev = evaluate_portfolio(returns_df, model_portfolio("平衡示例"))
    fig = charts.correlation_heatmap(ev.correlation)
    assert isinstance(fig, go.Figure)
    trace = fig.data[0]
    assert trace.type == "heatmap"
    assert trace.zmin == -1 and trace.zmax == 1
    assert np.allclose(np.asarray(trace.z, dtype=float), ev.correlation.to_numpy())
    assert list(trace.x) == [ASSET_LABELS[a] for a in ASSET_CLASSES]


def test_risk_contribution_bar_skips_nan_rows(returns_df):
    ev = evaluate_portfolio(returns_df, model_portfolio("平衡示例"))
    table = ev.risk_contribution.table
    fig = charts.risk_contribution_bar(table)
    assert isinstance(fig, go.Figure)
    trace = fig.data[0]
    assert trace.orientation == "h"
    assert len(trace.y) == 4
    # 图表按风险贡献占比升序排列（横向条形图从上到下递减）
    ordered = table.dropna(subset=["risk_share"]).sort_values("risk_share", ascending=True)
    assert list(trace.y) == [ASSET_LABELS[a] for a in ordered["asset"]]
    assert list(trace.x) == pytest.approx(ordered["risk_share"].to_numpy() * 100.0)

    # 全 NaN 表（组合波动率为 0 的场景）：不报错，返回空条形图
    nan_table = table.copy()
    nan_table["risk_share"] = np.nan
    empty_fig = charts.risk_contribution_bar(nan_table)
    assert len(empty_fig.data[0].x) == 0


def test_scenario_comparison_chart():
    comparison = pd.DataFrame(
        {"示例组合 A": [-0.023, -0.038], "示例组合 B": [-0.046, -0.0975]},
        index=pd.Index(["温和回撤", "权益市场明显下跌"], name="scenario"),
    )
    fig = stress_charts.scenario_comparison_chart(comparison)
    assert isinstance(fig, go.Figure)
    assert fig.layout.barmode == "group"
    assert len(fig.data) == 2
    assert list(fig.data[0].x) == ["温和回撤", "权益市场明显下跌"]
    assert list(fig.data[0].y) == pytest.approx([-2.3, -3.8])
    assert list(fig.data[1].y) == pytest.approx([-4.6, -9.75])


def test_pnl_contribution_bar_colors():
    result = evaluate_scenario(model_portfolio("平衡示例"), DEFAULT_SCENARIOS[2], 450_000.0)
    table = result.table
    fig = stress_charts.pnl_contribution_bar(table)
    assert isinstance(fig, go.Figure)
    trace = fig.data[0]
    assert list(trace.x) == [ASSET_LABELS[a] for a in ASSET_CLASSES]
    assert list(trace.y) == pytest.approx(table["pnl_amount"].to_numpy())

    # A 股习惯：正损益红色、负损益绿色；现金冲击 0 → 归入 >= 0（红）
    pnl = table["pnl_amount"].to_numpy()
    expected_colors = [
        stress_charts.POSITIVE_COLOR if value >= 0 else stress_charts.NEGATIVE_COLOR for value in pnl
    ]
    assert list(trace.marker.color) == expected_colors
    assert stress_charts.POSITIVE_COLOR == "#D14343"
    assert stress_charts.NEGATIVE_COLOR == "#2E8B57"
    assert trace.y[0] == 0.0 and trace.text[0] == "0.00"
