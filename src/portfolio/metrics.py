"""组合收益与风险指标（纯函数，不依赖 Streamlit）。

设计依据：docs/METHODOLOGY.md「组合收益与风险指标口径」（第 3 周）。
频率约定：输入为月度收益序列（每月一个观测），月度指标按 12 期年化：
- 收益率：几何年化 (1 + R_cum)^(12/N) − 1
- 波动率：月度样本标准差（ddof=1）× √12
- Sharpe：无风险利率按年给、几何折算成月度，月度超额收益均值/标准差 × √12
- 相关性：60 个月 Pearson 相关系数，不年化
- 风险贡献：月度样本协方差矩阵（ddof=1），占比合计 100%
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from src.portfolio.allocation import ASSET_CLASSES, PortfolioWeights

PERIODS_PER_YEAR = 12
# 演示假设：取现金及货币类的年化收益假设（2.0%）作为无风险利率代理，页面可调
DEFAULT_RISK_FREE_ANNUAL = 0.02


# ---------------------------------------------------------------------------
# 内部工具
# ---------------------------------------------------------------------------


def _to_return_array(returns: Any) -> np.ndarray:
    """把收益序列转为一维 float 数组，并做空值 / 非有限 / ≤ −100% 检查。"""
    arr = np.asarray(returns, dtype=float).ravel()
    if arr.size == 0:
        raise ValueError("收益序列不能为空")
    if not np.all(np.isfinite(arr)):
        raise ValueError("收益序列包含缺失或非有限值")
    if np.any(arr <= -1.0):
        raise ValueError("月度收益必须大于 -100%")
    return arr


def _validate_periods(periods_per_year: Any) -> float:
    if isinstance(periods_per_year, bool) or not isinstance(periods_per_year, (int, float)):
        raise ValueError(f"年化期数必须为数字，当前值：{periods_per_year!r}")
    value = float(periods_per_year)
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"年化期数必须为正数，当前值：{periods_per_year!r}")
    return value


def _validate_risk_free(risk_free_annual: Any) -> float:
    if isinstance(risk_free_annual, bool) or not isinstance(risk_free_annual, (int, float)):
        raise ValueError(f"无风险利率必须为数字，当前值：{risk_free_annual!r}")
    value = float(risk_free_annual)
    if not math.isfinite(value):
        raise ValueError(f"无风险利率必须为有限数字，当前值：{risk_free_annual!r}")
    if value <= -1.0:
        raise ValueError(f"无风险利率必须大于 -100%，当前值：{value:.2%}")
    return value


def _asset_frame(returns_df: pd.DataFrame) -> pd.DataFrame:
    """校验收益表：必须是 DataFrame、含四类资产列、数值有限、非空。"""
    if not isinstance(returns_df, pd.DataFrame):
        raise ValueError("收益数据必须为 DataFrame")
    missing = [asset for asset in ASSET_CLASSES if asset not in returns_df.columns]
    if missing:
        raise ValueError(f"收益数据缺少列：{', '.join(missing)}")
    if len(returns_df) == 0:
        raise ValueError("收益数据不能为空")
    frame = returns_df[list(ASSET_CLASSES)].astype(float)
    values = frame.to_numpy()
    if frame.isna().any().any() or not np.isfinite(values).all():
        raise ValueError("收益数据包含缺失或非有限值")
    return frame


# ---------------------------------------------------------------------------
# 单序列指标
# ---------------------------------------------------------------------------


def nav_series(returns: Any) -> np.ndarray:
    """净值序列：NAV_0 = 1.00，NAV_t = Π(1 + r_k)，长度 N + 1。"""
    arr = _to_return_array(returns)
    nav = np.empty(arr.size + 1, dtype=float)
    nav[0] = 1.0
    nav[1:] = np.cumprod(1.0 + arr)
    return nav


def cumulative_return(returns: Any) -> float:
    """累计收益率 = Π(1 + r_t) − 1（观察期累计，不年化）。"""
    arr = _to_return_array(returns)
    return float(np.prod(1.0 + arr) - 1.0)


def annualized_return(returns: Any, periods_per_year: float = PERIODS_PER_YEAR) -> float:
    """年化收益率（几何）= (1 + R_cum)^(periods_per_year / N) − 1。"""
    arr = _to_return_array(returns)
    ppy = _validate_periods(periods_per_year)
    growth = float(np.prod(1.0 + arr))
    return float(growth ** (ppy / arr.size) - 1.0)


def annualized_volatility(returns: Any, periods_per_year: float = PERIODS_PER_YEAR) -> float | None:
    """年化波动率 = 月度样本标准差（ddof=1）× √periods_per_year；不足 2 期返回 None。"""
    arr = _to_return_array(returns)
    ppy = _validate_periods(periods_per_year)
    if arr.size < 2:
        return None
    return float(np.std(arr, ddof=1) * math.sqrt(ppy))


def drawdown_series(nav: Any) -> np.ndarray:
    """回撤序列：DD_t = NAV_t / max(NAV_0..NAV_t) − 1（≤ 0）。"""
    arr = np.asarray(nav, dtype=float).ravel()
    if arr.size == 0:
        raise ValueError("净值序列不能为空")
    if not np.all(np.isfinite(arr)):
        raise ValueError("净值序列包含缺失或非有限值")
    if np.any(arr <= 0):
        raise ValueError("净值必须为正数")
    peaks = np.maximum.accumulate(arr)
    return arr / peaks - 1.0


def max_drawdown(nav: Any) -> float:
    """最大回撤 = min(DD_t)，返回 ≤ 0 的负数；单调上涨时为 0.0。"""
    return float(drawdown_series(nav).min())


def sharpe_ratio(
    returns: Any,
    risk_free_annual: float = DEFAULT_RISK_FREE_ANNUAL,
    periods_per_year: float = PERIODS_PER_YEAR,
) -> float | None:
    """年化 Sharpe Ratio。

    rf_period = (1 + rf_annual)^(1 / periods_per_year) − 1
    excess_t  = r_t − rf_period
    SR = mean(excess) / std(excess, ddof=1) × √periods_per_year

    不足 2 期或超额收益标准差为 0 时返回 None（无法定义）。
    """
    arr = _to_return_array(returns)
    rf_annual = _validate_risk_free(risk_free_annual)
    ppy = _validate_periods(periods_per_year)
    if arr.size < 2:
        return None
    rf_period = (1.0 + rf_annual) ** (1.0 / ppy) - 1.0
    excess = arr - rf_period
    std = float(np.std(excess, ddof=1))
    if std == 0.0:
        return None
    return float(excess.mean() / std * math.sqrt(ppy))


# ---------------------------------------------------------------------------
# 组合层指标
# ---------------------------------------------------------------------------


def portfolio_returns(returns_df: pd.DataFrame, weights: PortfolioWeights) -> pd.Series:
    """组合月度收益（每月末按目标权重再平衡）：r_p,t = Σ_i w_i · r_i,t。"""
    frame = _asset_frame(returns_df)
    w = np.asarray(weights.as_list(), dtype=float)
    values = frame.to_numpy() @ w
    return pd.Series(values, index=returns_df.index, name="portfolio")


def covariance_matrix(returns_df: pd.DataFrame) -> pd.DataFrame:
    """四类资产的月度样本协方差矩阵（ddof=1，列顺序固定为 ASSET_CLASSES）。"""
    frame = _asset_frame(returns_df)
    if len(frame) < 2:
        raise ValueError("计算协方差至少需要 2 期收益")
    return frame.cov(ddof=1).loc[list(ASSET_CLASSES), list(ASSET_CLASSES)]


def correlation_matrix(returns_df: pd.DataFrame) -> pd.DataFrame:
    """四类资产的月度 Pearson 相关系数矩阵（不年化）。"""
    frame = _asset_frame(returns_df)
    if len(frame) < 2:
        raise ValueError("计算相关系数至少需要 2 期收益")
    return frame.corr(method="pearson").loc[list(ASSET_CLASSES), list(ASSET_CLASSES)]


@dataclass(frozen=True, eq=False)
class RiskContributionResult:
    """风险贡献结果：月度组合波动率 + 逐资产明细表。

    table 列：asset, weight, marginal_contribution, risk_contribution, risk_share
    - risk_contribution 之和 = portfolio_volatility_monthly
    - risk_share 之和 = 1（组合波动率为 0 时为 NaN，无定义）
    """

    portfolio_volatility_monthly: float
    table: pd.DataFrame


def risk_contribution(returns_df: pd.DataFrame, weights: PortfolioWeights) -> RiskContributionResult:
    """资产风险贡献（基于月度样本协方差矩阵，ddof=1）。

    σ_p = √(wᵀΣw)；MCR_i = (Σw)_i / σ_p；RC_i = w_i · (Σw)_i / σ_p；
    RC%_i = w_i · (Σw)_i / (wᵀΣw)。
    """
    frame = _asset_frame(returns_df)
    if len(frame) < 2:
        raise ValueError("计算风险贡献至少需要 2 期收益")
    cov = frame.cov(ddof=1).loc[list(ASSET_CLASSES), list(ASSET_CLASSES)].to_numpy()
    w = np.asarray(weights.as_list(), dtype=float)
    sigma_w = cov @ w
    variance = float(w @ sigma_w)
    sigma_p = math.sqrt(max(variance, 0.0))

    if sigma_p == 0.0:
        mcr = np.full(len(ASSET_CLASSES), np.nan)
        rc = np.zeros(len(ASSET_CLASSES))
        share = np.full(len(ASSET_CLASSES), np.nan)
    else:
        mcr = sigma_w / sigma_p
        rc = w * sigma_w / sigma_p
        share = w * sigma_w / variance

    table = pd.DataFrame(
        {
            "asset": list(ASSET_CLASSES),
            "weight": w,
            "marginal_contribution": mcr,
            "risk_contribution": rc,
            "risk_share": share,
        }
    )
    return RiskContributionResult(portfolio_volatility_monthly=float(sigma_p), table=table)


# ---------------------------------------------------------------------------
# 统一入口
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PortfolioMetrics:
    """组合指标汇总（全部基于同一段月度收益序列）。"""

    cumulative_return: float
    annualized_return: float
    annualized_volatility: float | None
    max_drawdown: float
    sharpe_ratio: float | None


@dataclass(frozen=True, eq=False)
class PortfolioEvaluation:
    """evaluate_portfolio 的完整输出，供页面与测试共用。"""

    weights: PortfolioWeights
    monthly_returns: pd.Series
    nav: pd.Series
    drawdown: pd.Series
    metrics: PortfolioMetrics
    risk_contribution: RiskContributionResult
    correlation: pd.DataFrame
    risk_free_annual: float


def _nav_index(monthly_index: pd.Index) -> pd.Index:
    """净值序列索引：首月往前推一个月作为期初（如 2021-01 → 2020-12），失败则用“期初”。"""
    labels = [str(i) for i in monthly_index]
    try:
        start = str(pd.Period(labels[0], freq="M") - 1)
    except (ValueError, TypeError):
        start = "期初"
    return pd.Index([start] + labels)


def evaluate_portfolio(
    returns_df: pd.DataFrame,
    weights: PortfolioWeights,
    risk_free_annual: float = DEFAULT_RISK_FREE_ANNUAL,
) -> PortfolioEvaluation:
    """一次性计算组合的月度收益、净值、回撤、指标、风险贡献与相关性矩阵。"""
    monthly = portfolio_returns(returns_df, weights)
    values = monthly.to_numpy(dtype=float)

    nav_values = nav_series(values)
    drawdown_values = drawdown_series(nav_values)
    index = _nav_index(monthly.index)
    nav = pd.Series(nav_values, index=index, name="nav")
    drawdown = pd.Series(drawdown_values, index=index, name="drawdown")

    metrics = PortfolioMetrics(
        cumulative_return=float(nav_values[-1] - 1.0),
        annualized_return=annualized_return(values),
        annualized_volatility=annualized_volatility(values),
        max_drawdown=float(drawdown_values.min()),
        sharpe_ratio=sharpe_ratio(values, risk_free_annual=risk_free_annual),
    )

    return PortfolioEvaluation(
        weights=weights,
        monthly_returns=monthly,
        nav=nav,
        drawdown=drawdown,
        metrics=metrics,
        risk_contribution=risk_contribution(returns_df, weights),
        correlation=correlation_matrix(returns_df),
        risk_free_annual=float(risk_free_annual),
    )
