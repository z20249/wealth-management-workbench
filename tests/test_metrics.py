"""组合指标测试：净值、收益、波动、回撤、Sharpe、相关性、风险贡献与自洽性。"""
import math

import numpy as np
import pandas as pd
import pytest

from src.portfolio.allocation import ASSET_CLASSES, model_portfolio, parse_weights
from src.portfolio.metrics import (
    DEFAULT_RISK_FREE_ANNUAL,
    PERIODS_PER_YEAR,
    annualized_return,
    annualized_volatility,
    correlation_matrix,
    covariance_matrix,
    cumulative_return,
    drawdown_series,
    evaluate_portfolio,
    max_drawdown,
    nav_series,
    portfolio_returns,
    risk_contribution,
    sharpe_ratio,
)


def make_frame(rows, index=None):
    df = pd.DataFrame(rows, columns=list(ASSET_CLASSES), dtype=float)
    if index is not None:
        df.index = pd.Index(index, name="date")
    return df


def sample_frame(n_rows=60, seed=7):
    rng = np.random.default_rng(seed)
    data = rng.normal(0.004, 0.03, size=(n_rows, 4))
    index = [str(p) for p in pd.period_range("2021-01", periods=n_rows, freq="M")]
    return make_frame(data, index=index)


# ---------------------------------------------------------------------------
# 净值 / 累计收益 / 年化收益
# ---------------------------------------------------------------------------


def test_nav_series_and_cumulative_return():
    returns = [0.10, -0.10]
    nav = nav_series(returns)
    assert nav == pytest.approx([1.0, 1.10, 0.99])
    assert len(nav) == 3
    assert cumulative_return(returns) == pytest.approx(-0.01)


def test_annualized_return_uses_geometric_compounding():
    assert PERIODS_PER_YEAR == 12
    monthly = [0.01] * 12
    annualized = annualized_return(monthly)
    assert annualized == pytest.approx(1.01**12 - 1)
    # 几何年化不等于“月度均值 × 12”
    assert abs(annualized - 0.12) > 1e-4

    two_months = [0.10, -0.10]
    assert annualized_return(two_months) == pytest.approx(0.99**6 - 1)


def test_annualized_return_supports_other_frequencies():
    daily = [0.001] * 252
    assert annualized_return(daily, periods_per_year=252) == pytest.approx(1.001**252 - 1)


# ---------------------------------------------------------------------------
# 年化波动率
# ---------------------------------------------------------------------------


def test_annualized_volatility_formula():
    x = np.array([0.01, -0.01, 0.02, 0.0])
    expected = np.std(x, ddof=1) * math.sqrt(12)
    assert annualized_volatility(x) == pytest.approx(expected)
    assert annualized_volatility([0.01] * 12) == pytest.approx(0.0)


def test_volatility_none_for_single_observation_and_invalid_input():
    assert annualized_volatility([0.01]) is None
    with pytest.raises(ValueError, match="不能为空"):
        annualized_volatility([])
    with pytest.raises(ValueError, match="缺失或非有限值"):
        annualized_volatility([0.01, float("nan")])
    with pytest.raises(ValueError, match="大于 -100%"):
        annualized_volatility([-1.0, 0.01])


# ---------------------------------------------------------------------------
# 回撤
# ---------------------------------------------------------------------------


def test_drawdown_series_and_max_drawdown():
    nav = [1.0, 1.2, 0.9, 1.0, 0.8, 1.1]
    dd = drawdown_series(nav)
    assert dd == pytest.approx([0.0, 0.0, -0.25, 1.0 / 1.2 - 1.0, -1.0 / 3.0, 1.1 / 1.2 - 1.0])
    assert max_drawdown(nav) == pytest.approx(-1.0 / 3.0)


def test_max_drawdown_is_zero_when_nav_only_rises():
    assert max_drawdown([1.0, 1.1, 1.2]) == pytest.approx(0.0)
    assert max_drawdown([1.0]) == pytest.approx(0.0)


def test_drawdown_rejects_empty_or_non_positive_nav():
    with pytest.raises(ValueError, match="不能为空"):
        max_drawdown([])
    with pytest.raises(ValueError, match="必须为正数"):
        drawdown_series([1.0, 0.0, 1.1])


def test_max_drawdown_counts_initial_nav():
    returns = [-0.10, 0.05]
    nav = nav_series(returns)  # [1.0, 0.9, 0.945]
    assert nav == pytest.approx([1.0, 0.9, 0.945])
    assert max_drawdown(nav) == pytest.approx(-0.10)


# ---------------------------------------------------------------------------
# Sharpe Ratio
# ---------------------------------------------------------------------------


def test_sharpe_with_zero_risk_free():
    x = np.array([0.02, -0.01, 0.03, 0.00, 0.01])
    expected = x.mean() / np.std(x, ddof=1) * math.sqrt(12)
    assert sharpe_ratio(x, risk_free_annual=0.0) == pytest.approx(expected)


def test_sharpe_converts_annual_risk_free_to_monthly():
    assert DEFAULT_RISK_FREE_ANNUAL == 0.02
    x = np.array([0.02, -0.01, 0.03, 0.00, 0.01])
    rf_monthly = 1.02 ** (1.0 / 12.0) - 1.0
    excess = x - rf_monthly
    expected = excess.mean() / np.std(excess, ddof=1) * math.sqrt(12)
    assert sharpe_ratio(x, risk_free_annual=0.02) == pytest.approx(expected)

    # 与“（几何年化收益 − 年化无风险）/ 年化波动”这种分子分母口径不一致的算法不同
    naive = (annualized_return(x) - 0.02) / annualized_volatility(x)
    assert abs(sharpe_ratio(x, risk_free_annual=0.02) - naive) > 1e-4


def test_sharpe_none_cases_and_input_validation():
    assert sharpe_ratio([0.01, 0.01, 0.01]) is None  # 超额收益标准差为 0
    assert sharpe_ratio([0.01]) is None  # 不足 2 期
    with pytest.raises(ValueError, match="不能为空"):
        sharpe_ratio([])
    with pytest.raises(ValueError, match="无风险利率必须大于 -100%"):
        sharpe_ratio([0.01, 0.02], risk_free_annual=-1.0)
    with pytest.raises(ValueError, match="无风险利率必须为数字"):
        sharpe_ratio([0.01, 0.02], risk_free_annual=True)
    with pytest.raises(ValueError, match="年化期数必须为正数"):
        sharpe_ratio([0.01, 0.02], periods_per_year=0)


# ---------------------------------------------------------------------------
# 组合收益与协方差 / 相关性
# ---------------------------------------------------------------------------


def test_portfolio_returns_is_weighted_average():
    df = make_frame(
        [[0.01, 0.02, 0.10, -0.03], [0.00, 0.01, -0.05, 0.04]],
        index=["2021-01", "2021-02"],
    )
    weights = parse_weights({"cash": 0.5, "fixed_income": 0.3, "equity": 0.2, "gold": 0.0})
    result = portfolio_returns(df, weights)
    assert result.name == "portfolio"
    assert list(result.index) == ["2021-01", "2021-02"]
    assert result.to_numpy() == pytest.approx([0.031, -0.007])


def test_portfolio_returns_rejects_bad_frames():
    weights = model_portfolio("平衡示例")
    with pytest.raises(ValueError, match="缺少列"):
        portfolio_returns(pd.DataFrame({"cash": [0.01], "equity": [0.02]}), weights)
    bad = make_frame([[0.01, 0.02, 0.03, float("nan")]])
    with pytest.raises(ValueError, match="缺失或非有限值"):
        portfolio_returns(bad, weights)
    with pytest.raises(ValueError, match="必须为 DataFrame"):
        portfolio_returns([[0.01, 0.02, 0.03, 0.04]], weights)
    empty = pd.DataFrame(columns=list(ASSET_CLASSES), dtype=float)
    with pytest.raises(ValueError, match="不能为空"):
        portfolio_returns(empty, weights)


def test_covariance_and_correlation_matrices():
    df = sample_frame(60, seed=11)
    cov = covariance_matrix(df)
    assert list(cov.columns) == list(ASSET_CLASSES)
    assert list(cov.index) == list(ASSET_CLASSES)
    assert np.allclose(cov.to_numpy(), cov.to_numpy().T)
    assert np.allclose(cov.to_numpy(), df.cov(ddof=1).to_numpy())

    corr = correlation_matrix(df)
    values = corr.to_numpy()
    assert corr.shape == (4, 4)
    assert np.allclose(values, values.T)
    assert np.allclose(np.diag(values), 1.0)
    assert (values >= -1.0 - 1e-12).all() and (values <= 1.0 + 1e-12).all()
    assert np.allclose(values, df.corr().to_numpy())


def test_correlation_extremes():
    a = np.array([0.01, -0.02, 0.03, -0.01, 0.02])
    df = make_frame(
        np.column_stack([np.zeros(5), -a, a, 2.0 * a + 0.01]),
        index=[f"2021-0{i}" for i in range(1, 6)],
    )
    corr = correlation_matrix(df)
    assert corr.loc["equity", "gold"] == pytest.approx(1.0)
    assert corr.loc["equity", "fixed_income"] == pytest.approx(-1.0)


def test_correlation_and_covariance_require_two_rows():
    one_row = make_frame([[0.01, 0.02, 0.03, 0.04]])
    with pytest.raises(ValueError, match="至少需要 2 期"):
        correlation_matrix(one_row)
    with pytest.raises(ValueError, match="至少需要 2 期"):
        covariance_matrix(one_row)


# ---------------------------------------------------------------------------
# 风险贡献
# ---------------------------------------------------------------------------


def test_risk_contribution_sums_to_portfolio_volatility():
    df = sample_frame(60, seed=13)
    weights = model_portfolio("平衡示例")
    result = risk_contribution(df, weights)
    table = result.table

    sigma = portfolio_returns(df, weights).std(ddof=1)
    assert result.portfolio_volatility_monthly == pytest.approx(sigma)
    assert list(table["asset"]) == list(ASSET_CLASSES)
    assert len(table) == 4
    assert table["risk_contribution"].sum() == pytest.approx(sigma)
    assert table["risk_share"].sum() == pytest.approx(1.0)
    assert (table["risk_share"] >= -1e-12).all()
    assert table["weight"].tolist() == pytest.approx(weights.as_list())


def test_risk_contribution_single_asset_full_weight():
    df = sample_frame(60, seed=17)
    weights = parse_weights({"cash": 0.0, "fixed_income": 0.0, "equity": 1.0, "gold": 0.0})
    result = risk_contribution(df, weights)
    table = result.table.set_index("asset")
    equity_vol = df["equity"].std(ddof=1)
    assert result.portfolio_volatility_monthly == pytest.approx(equity_vol)
    assert table.loc["equity", "risk_share"] == pytest.approx(1.0)
    assert table.loc["equity", "risk_contribution"] == pytest.approx(equity_vol)
    for asset in ("cash", "fixed_income", "gold"):
        assert table.loc[asset, "risk_contribution"] == pytest.approx(0.0)
        assert table.loc[asset, "risk_share"] == pytest.approx(0.0)


def test_risk_contribution_zero_weight_asset_contributes_zero():
    df = sample_frame(60, seed=19)
    weights = parse_weights({"cash": 0.5, "fixed_income": 0.5, "equity": 0.0, "gold": 0.0})
    table = risk_contribution(df, weights).table.set_index("asset")
    for asset in ("equity", "gold"):
        assert table.loc[asset, "risk_contribution"] == pytest.approx(0.0)
        assert table.loc[asset, "risk_share"] == pytest.approx(0.0)


def test_risk_contribution_zero_volatility_gives_nan_share():
    zeros = make_frame(np.zeros((60, 4)), index=[str(p) for p in pd.period_range("2021-01", periods=60, freq="M")])
    result = risk_contribution(zeros, model_portfolio("平衡示例"))
    assert result.portfolio_volatility_monthly == 0.0
    table = result.table
    assert (table["risk_contribution"] == 0.0).all()
    assert table["risk_share"].isna().all()
    assert table["marginal_contribution"].isna().all()


def test_risk_contribution_requires_two_rows():
    one_row = make_frame([[0.01, 0.02, 0.03, 0.04]])
    with pytest.raises(ValueError, match="至少需要 2 期"):
        risk_contribution(one_row, model_portfolio("平衡示例"))


# ---------------------------------------------------------------------------
# evaluate_portfolio 统一入口与自洽性
# ---------------------------------------------------------------------------


def test_evaluate_portfolio_consistency():
    df = sample_frame(6, seed=23)
    weights = model_portfolio("平衡示例")
    ev = evaluate_portfolio(df, weights)

    assert len(ev.monthly_returns) == 6
    assert len(ev.nav) == 7
    assert list(ev.nav.index) == ["2020-12", "2021-01", "2021-02", "2021-03", "2021-04", "2021-05", "2021-06"]
    assert list(ev.drawdown.index) == list(ev.nav.index)
    assert ev.nav.iloc[0] == pytest.approx(1.0)
    assert ev.nav.iloc[-1] == pytest.approx(1.0 + ev.metrics.cumulative_return)
    assert ev.metrics.max_drawdown == pytest.approx(ev.drawdown.min())
    assert ev.metrics.annualized_return == pytest.approx((1.0 + ev.metrics.cumulative_return) ** (12 / 6) - 1.0)
    assert ev.metrics.annualized_volatility == pytest.approx(ev.monthly_returns.std(ddof=1) * math.sqrt(12))
    assert ev.metrics.sharpe_ratio == pytest.approx(sharpe_ratio(ev.monthly_returns.to_numpy(), 0.02))
    assert ev.correlation.shape == (4, 4)
    assert len(ev.risk_contribution.table) == 4
    assert ev.risk_contribution.portfolio_volatility_monthly == pytest.approx(
        ev.metrics.annualized_volatility / math.sqrt(12)
    )
    assert ev.risk_free_annual == 0.02
    assert ev.weights == weights


def test_evaluate_portfolio_falls_back_to_initial_label_for_non_period_index():
    df = sample_frame(4, seed=29).reset_index(drop=True)
    ev = evaluate_portfolio(df, model_portfolio("防御示例"))
    assert ev.nav.index[0] == "期初"
    assert ev.nav.index[1] == "0"
    assert len(ev.nav) == 5


def test_risk_free_rate_changes_only_sharpe():
    df = sample_frame(24, seed=31)
    weights = model_portfolio("成长示例")
    ev_low = evaluate_portfolio(df, weights, risk_free_annual=0.0)
    ev_high = evaluate_portfolio(df, weights, risk_free_annual=0.03)
    assert ev_low.metrics.cumulative_return == ev_high.metrics.cumulative_return
    assert ev_low.metrics.annualized_return == ev_high.metrics.annualized_return
    assert ev_low.metrics.annualized_volatility == ev_high.metrics.annualized_volatility
    assert ev_low.metrics.max_drawdown == ev_high.metrics.max_drawdown
    assert ev_low.metrics.sharpe_ratio > ev_high.metrics.sharpe_ratio
