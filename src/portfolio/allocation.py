"""资产配置：资产类别、示例模型组合、权重校验与配置派生指标（纯函数）。

设计依据：docs/METHODOLOGY.md（第 3 周口径）。
约定：权重内部统一用 0–1 小数，界面显示百分比；合计必须为 1（只容浮点误差，不自动归一化）。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

ASSET_CLASSES: tuple[str, ...] = ("cash", "fixed_income", "equity", "gold")

ASSET_LABELS: dict[str, str] = {
    "cash": "现金及货币类",
    "fixed_income": "固收类",
    "equity": "权益类",
    "gold": "黄金类",
}

# 现金及低波动资产占比 = 现金及货币类 + 固收类
LOW_VOLATILITY_ASSETS: tuple[str, ...] = ("cash", "fixed_income")

TOTAL_WEIGHT = 1.0
# 只容浮点误差（约 0.0001 个百分点）；不做自动归一化，合计不等于 100% 一律拒绝
WEIGHT_TOLERANCE = 1e-6

# 计划书模块三表格：三套示例模型组合（演示参数，不构成投资建议）
MODEL_PORTFOLIOS: dict[str, dict[str, float]] = {
    "防御示例": {"cash": 0.30, "fixed_income": 0.50, "equity": 0.10, "gold": 0.10},
    "平衡示例": {"cash": 0.15, "fixed_income": 0.40, "equity": 0.35, "gold": 0.10},
    "成长示例": {"cash": 0.10, "fixed_income": 0.25, "equity": 0.55, "gold": 0.10},
}
MODEL_PORTFOLIO_NAMES: tuple[str, ...] = tuple(MODEL_PORTFOLIOS)


class WeightValidationError(ValueError):
    """权重校验失败；errors 保存全部错误信息（中文）。"""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__("；".join(self.errors))


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


def validate_weights(weights: Mapping[str, Any]) -> list[str]:
    """校验四类资产权重；返回全部错误信息，空列表表示通过。

    规则：4 个字段齐全、未知字段报错、数值有限且非布尔、0 ≤ w ≤ 1、
    合计与 1 的偏差不超过 WEIGHT_TOLERANCE。
    """
    if not isinstance(weights, Mapping):
        return ["权重必须为 {资产代码: 权重} 形式的字典"]

    errors: list[str] = []

    for key in weights:
        if key not in ASSET_LABELS:
            errors.append(f"未知资产类别：{key}")

    parsed: dict[str, float] = {}
    for asset in ASSET_CLASSES:
        label = ASSET_LABELS[asset]
        if asset not in weights or _is_missing(weights[asset]):
            errors.append(f"缺少资产类别：{label}（{asset}）")
            continue
        raw = weights[asset]
        if isinstance(raw, bool):
            errors.append(f"{label}权重必须为数字，当前值：{raw!r}")
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            errors.append(f"{label}权重必须为数字，当前值：{raw!r}")
            continue
        if not math.isfinite(value):
            errors.append(f"{label}权重必须为有限数字，当前值：{raw!r}")
            continue
        if value < 0 or value > 1:
            errors.append(f"{label}权重必须在 0–1 之间（0%–100%），当前值：{value:.4f}")
            continue
        parsed[asset] = value

    if len(parsed) == len(ASSET_CLASSES):
        total = sum(parsed.values())
        if abs(total - TOTAL_WEIGHT) > WEIGHT_TOLERANCE:
            errors.append(
                f"权重合计为 {total:.4f}（即 {total:.2%}），必须等于 1（100%），不做自动归一化"
            )

    return errors


@dataclass(frozen=True)
class PortfolioWeights:
    """已通过校验的四类资产权重（0–1 小数，合计为 1）。"""

    cash: float
    fixed_income: float
    equity: float
    gold: float

    def __post_init__(self) -> None:
        errors = validate_weights(self.as_dict())
        if errors:
            raise WeightValidationError(errors)

    def as_dict(self) -> dict[str, float]:
        return {
            "cash": float(self.cash),
            "fixed_income": float(self.fixed_income),
            "equity": float(self.equity),
            "gold": float(self.gold),
        }

    def as_list(self) -> list[float]:
        return [float(self.cash), float(self.fixed_income), float(self.equity), float(self.gold)]

    @property
    def total(self) -> float:
        return float(self.cash) + float(self.fixed_income) + float(self.equity) + float(self.gold)


def parse_weights(weights: Mapping[str, Any]) -> PortfolioWeights:
    """校验并构造 PortfolioWeights；校验失败抛出 WeightValidationError。"""
    errors = validate_weights(weights)
    if errors:
        raise WeightValidationError(errors)
    return PortfolioWeights(
        cash=float(weights["cash"]),
        fixed_income=float(weights["fixed_income"]),
        equity=float(weights["equity"]),
        gold=float(weights["gold"]),
    )


def model_portfolio(name: str) -> PortfolioWeights:
    """按名称取三套示例模型组合之一；未知名称抛 KeyError。"""
    if name not in MODEL_PORTFOLIOS:
        raise KeyError(f"未知示例组合：{name}（可选：{' / '.join(MODEL_PORTFOLIO_NAMES)}）")
    return parse_weights(MODEL_PORTFOLIOS[name])


def allocation_amounts(weights: PortfolioWeights, total_amount: float) -> dict[str, float]:
    """按权重拆分可投资金额：金额_i = 权重_i × 可投资金额。"""
    if isinstance(total_amount, bool) or not isinstance(total_amount, (int, float)):
        raise ValueError(f"可投资金额必须为数字，当前值：{total_amount!r}")
    amount = float(total_amount)
    if not math.isfinite(amount):
        raise ValueError(f"可投资金额必须为有限数字，当前值：{total_amount!r}")
    if amount < 0:
        raise ValueError(f"可投资金额不得为负数，当前值：{amount:,.2f}")
    return {asset: weight * amount for asset, weight in weights.as_dict().items()}


def low_volatility_weight(weights: PortfolioWeights) -> float:
    """现金及低波动资产占比 = 现金及货币类权重 + 固收类权重。"""
    return weights.cash + weights.fixed_income


def concentration_hhi(weights: PortfolioWeights) -> float:
    """集中度 HHI = Σ w_i²（0–1 小数）。4 资产等权 = 0.25，单一资产 = 1.00。"""
    return float(sum(w * w for w in weights.as_list()))


def weight_differences(weights: PortfolioWeights, benchmark: PortfolioWeights) -> dict[str, float]:
    """与基准组合的权重差异（小数差，页面显示为百分点）：Δw_i = w_i − b_i。"""
    current, base = weights.as_dict(), benchmark.as_dict()
    return {asset: current[asset] - base[asset] for asset in ASSET_CLASSES}
