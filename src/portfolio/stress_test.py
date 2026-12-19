"""情景压力测试：单期加权冲击、逐资产损益贡献与多组合对比（纯函数，不依赖 Streamlit）。

设计依据：docs/METHODOLOGY.md §4（第 4 周口径）。
- 组合情景收益率：R_p = Σ_i w_i · s_i（单期、一次性冲击，不再平衡，不含费用与税费）；
- 资产冲击后金额：V_1,i = w_i · V_0 · (1 + s_i)；损益贡献 ΔV_i = w_i · V_0 · s_i；
- 冲击是人为假设，不是预测；不模拟动态相关性、流动性冲击、再平衡、费用、税费和投资者行为。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from src.portfolio.allocation import ASSET_CLASSES, ASSET_LABELS, PortfolioWeights

# ---------------------------------------------------------------------------
# 配置常量（只读）
# ---------------------------------------------------------------------------

# 冲击合法范围：-100% ~ +100%（小数 -1 ~ 1）；越界一律阻止计算
SHOCK_MIN = -1.0
SHOCK_MAX = 1.0

# 极端值警告阈值（演示阈值，非行业标准；与第 1 周 3/12 个月预警阈值同样性质）
EXTREME_SHOCK_THRESHOLD = 0.50   # |冲击| > 50% → 资产级警告（不阻止计算）
EXTREME_LOSS_THRESHOLD = -0.30   # 组合情景收益率 < -30% → 组合级警告（不阻止计算）

TABLE_COLUMNS: tuple[str, ...] = (
    "asset",
    "weight",
    "shock",
    "pre_amount",
    "post_amount",
    "pnl_amount",
    "return_contribution",
)


class ShockValidationError(ValueError):
    """冲击校验失败；errors 保存全部错误信息（中文）。"""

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


# ---------------------------------------------------------------------------
# 冲击校验（定义在 ShockSet 之前：DEFAULT_SCENARIOS 在模块加载时构造并校验）
# ---------------------------------------------------------------------------


def validate_shocks(shocks: Mapping[str, Any]) -> list[str]:
    """校验四类资产冲击；返回全部错误信息，空列表表示通过。

    规则：四类资产齐全、无未知字段、数值有限且非布尔、-100% ≤ 冲击 ≤ +100%。
    """
    if not isinstance(shocks, Mapping):
        return ["冲击必须为 {资产代码: 冲击幅度} 形式的字典"]

    errors: list[str] = []

    for key in shocks:
        if key not in ASSET_LABELS:
            errors.append(f"未知资产类别：{key}")

    for asset in ASSET_CLASSES:
        label = ASSET_LABELS[asset]
        raw = shocks.get(asset)
        if asset not in shocks or _is_missing(raw):
            errors.append(f"缺少{label}冲击值（{asset}）")
            continue
        if isinstance(raw, bool):
            errors.append(f"{label}冲击必须为数字，当前值：{raw!r}")
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            errors.append(f"{label}冲击必须为数字，当前值：{raw!r}")
            continue
        if not math.isfinite(value):
            errors.append(f"{label}冲击必须为有限数字，当前值：{raw!r}")
            continue
        if value < SHOCK_MIN or value > SHOCK_MAX:
            # 最多显示 4 位小数的百分比，并去掉末尾多余的 0（如 -1.000001 → -100.0001%）
            percent_text = f"{value * 100:.4f}".rstrip("0").rstrip(".")
            errors.append(
                f"{label}冲击必须在 -100% 到 +100% 之间，当前值：{percent_text}%"
            )
            continue

    return errors


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ShockSet:
    """四类资产的假设冲击（小数：-0.25 表示下跌 25%）；构造即校验。"""

    cash: float
    fixed_income: float
    equity: float
    gold: float

    def __post_init__(self) -> None:
        errors = validate_shocks(self.as_dict())
        if errors:
            raise ShockValidationError(errors)

    def as_dict(self) -> dict[str, float]:
        return {
            "cash": float(self.cash),
            "fixed_income": float(self.fixed_income),
            "equity": float(self.equity),
            "gold": float(self.gold),
        }

    def as_list(self) -> list[float]:
        return [float(self.cash), float(self.fixed_income), float(self.equity), float(self.gold)]


@dataclass(frozen=True)
class Scenario:
    """一个压力情景：名称 + 四类资产冲击 + 说明。"""

    name: str
    shocks: ShockSet
    note: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("情景名称不能为空")
        if not isinstance(self.shocks, ShockSet):
            raise ValueError("情景的 shocks 必须为 ShockSet")


def _make_scenario(name: str, note: str, cash: float, fixed_income: float, equity: float, gold: float) -> Scenario:
    return Scenario(
        name=name,
        shocks=ShockSet(cash=cash, fixed_income=fixed_income, equity=equity, gold=gold),
        note=note,
    )


# 计划书模块五的默认演示情景（人为假设，不是预测；页面可编辑，常量本身不变）
DEFAULT_SCENARIOS: tuple[Scenario, ...] = (
    _make_scenario(
        "温和回撤",
        "假设各类资产单期小幅下跌，权益与黄金温和回撤（人为假设，非预测）",
        0.00, -0.02, -0.10, -0.03,
    ),
    _make_scenario(
        "权益市场明显下跌",
        "假设权益市场明显下跌、固收小幅下跌、黄金小幅上涨（人为假设，非预测）",
        0.00, -0.03, -0.25, 0.02,
    ),
    _make_scenario(
        "多资产同时承压",
        "假设固收、权益、黄金同时下跌，仅现金及货币类持平（人为假设，非预测）",
        0.00, -0.08, -0.30, -0.10,
    ),
)
DEFAULT_SCENARIO_NAMES: tuple[str, ...] = tuple(s.name for s in DEFAULT_SCENARIOS)


@dataclass(frozen=True, eq=False)
class StressResult:
    """单组合 × 单情景的压力测试结果。"""

    weights: PortfolioWeights
    shocks: ShockSet
    total_amount: float
    portfolio_return: float
    pre_amount: float
    post_amount: float
    pnl_amount: float
    table: pd.DataFrame
    warnings: tuple[str, ...]


# ---------------------------------------------------------------------------
# 校验与解析（续）
# ---------------------------------------------------------------------------


def parse_shocks(shocks: Mapping[str, Any]) -> ShockSet:
    """校验并构造 ShockSet；校验失败抛出 ShockValidationError。"""
    errors = validate_shocks(shocks)
    if errors:
        raise ShockValidationError(errors)
    return ShockSet(
        cash=float(shocks["cash"]),
        fixed_income=float(shocks["fixed_income"]),
        equity=float(shocks["equity"]),
        gold=float(shocks["gold"]),
    )


def shock_warnings(shocks: ShockSet) -> list[str]:
    """资产级极端冲击警告（|冲击| > 50%，演示阈值；不阻止计算）。"""
    if not isinstance(shocks, ShockSet):
        raise ValueError("shocks 必须为已校验的 ShockSet")
    warnings: list[str] = []
    for asset, value in shocks.as_dict().items():
        if abs(value) > EXTREME_SHOCK_THRESHOLD:
            warnings.append(
                f"极端冲击提示：{ASSET_LABELS[asset]}冲击 {value:+.1%} "
                f"超过 ±{EXTREME_SHOCK_THRESHOLD:.0%} 演示阈值，请确认这是人为设定的极端情景，不是预测。"
            )
    return warnings


def _validate_total_amount(total_amount: Any) -> float:
    if isinstance(total_amount, bool) or not isinstance(total_amount, (int, float)):
        raise ValueError(f"可投资金额必须为数字，当前值：{total_amount!r}")
    amount = float(total_amount)
    if not math.isfinite(amount):
        raise ValueError(f"可投资金额必须为有限数字，当前值：{total_amount!r}")
    if amount < 0:
        raise ValueError(f"可投资金额不得为负数，当前值：{amount:,.2f}")
    return amount


# ---------------------------------------------------------------------------
# 计算
# ---------------------------------------------------------------------------


def evaluate_stress(
    weights: PortfolioWeights,
    shocks: ShockSet,
    total_amount: float = 1.0,
) -> StressResult:
    """计算单个组合在单个情景下的压力测试结果（单期加权冲击，不再平衡、不含费用）。

    参数
    ----
    weights      : 已校验的 PortfolioWeights（0–1 小数，合计 1）。
    shocks       : 已校验的 ShockSet（小数，-0.25 表示 -25%）。
    total_amount : 可投资金额（元），默认 1.0（只看比例）。

    返回
    ----
    StressResult：组合情景收益率、冲击前后金额、损益金额、逐资产明细表与警告。
    """
    if not isinstance(weights, PortfolioWeights):
        raise ValueError("weights 必须为已校验的 PortfolioWeights")
    if not isinstance(shocks, ShockSet):
        raise ValueError("shocks 必须为已校验的 ShockSet")
    amount = _validate_total_amount(total_amount)

    w = np.asarray(weights.as_list(), dtype=float)
    s = np.asarray(shocks.as_list(), dtype=float)

    portfolio_return = float(w @ s)
    pre_amount = amount
    pre_by_asset = w * amount
    post_by_asset = pre_by_asset * (1.0 + s)
    pnl_by_asset = pre_by_asset * s
    contribution = w * s

    post_amount = float(post_by_asset.sum())
    pnl_amount = float(pnl_by_asset.sum())

    table = pd.DataFrame(
        {
            "asset": list(ASSET_CLASSES),
            "weight": w,
            "shock": s,
            "pre_amount": pre_by_asset,
            "post_amount": post_by_asset,
            "pnl_amount": pnl_by_asset,
            "return_contribution": contribution,
        }
    )

    warnings = shock_warnings(shocks)
    if portfolio_return < EXTREME_LOSS_THRESHOLD:
        warnings.append(
            f"组合情景亏损达到 {portfolio_return:.2%}，低于 {EXTREME_LOSS_THRESHOLD:.0%} 演示阈值，"
            "属于极端结果，请确认参数。"
        )

    return StressResult(
        weights=weights,
        shocks=shocks,
        total_amount=amount,
        portfolio_return=portfolio_return,
        pre_amount=pre_amount,
        post_amount=post_amount,
        pnl_amount=pnl_amount,
        table=table,
        warnings=tuple(warnings),
    )


def evaluate_scenario(weights: PortfolioWeights, scenario: Scenario, total_amount: float = 1.0) -> StressResult:
    """按 Scenario 调用 evaluate_stress 的便捷入口。"""
    if not isinstance(scenario, Scenario):
        raise ValueError("scenario 必须为 Scenario")
    return evaluate_stress(weights, scenario.shocks, total_amount)


def scenario_comparison(
    portfolios: Mapping[str, PortfolioWeights],
    scenarios: Sequence[Scenario],
) -> pd.DataFrame:
    """多组合 × 多情景对比：行 = 情景，列 = 组合，值 = 组合情景收益率（小数）。

    只比较收益率（与可投资金额无关）；金额视角由 evaluate_stress / evaluate_scenario 提供。
    """
    if not isinstance(portfolios, Mapping) or len(portfolios) == 0:
        raise ValueError("portfolios 必须为非空的 {组合名称: PortfolioWeights} 字典")
    if not isinstance(scenarios, Sequence) or isinstance(scenarios, (str, bytes)) or len(scenarios) == 0:
        raise ValueError("scenarios 必须为非空的 Scenario 序列")

    names = [scenario.name for scenario in scenarios]
    if len(set(names)) != len(names):
        raise ValueError("情景名称不能重复")

    rows: list[dict[str, float]] = []
    for scenario in scenarios:
        if not isinstance(scenario, Scenario):
            raise ValueError("scenarios 中的元素必须为 Scenario")
        row = {
            name: evaluate_scenario(weights, scenario).portfolio_return
            for name, weights in portfolios.items()
        }
        rows.append(row)

    result = pd.DataFrame(rows, index=pd.Index(names, name="scenario"), columns=list(portfolios.keys()))
    return result


def scenario_spread(comparison: pd.DataFrame) -> pd.Series:
    """每个情景下各组合情景收益率的最大差异（max − min，小数）。"""
    if not isinstance(comparison, pd.DataFrame) or comparison.empty or comparison.shape[1] == 0:
        raise ValueError("comparison 必须为非空 DataFrame")
    spread = comparison.max(axis=1) - comparison.min(axis=1)
    spread.name = "spread"
    return spread
