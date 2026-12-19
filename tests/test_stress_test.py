"""情景压力测试单元测试：默认情景、冲击校验、手算核对、极端值、金额与多组合对比。"""
from dataclasses import FrozenInstanceError

import numpy as np
import pandas as pd
import pytest

from src.portfolio.allocation import ASSET_CLASSES, MODEL_PORTFOLIO_NAMES, model_portfolio, parse_weights
from src.portfolio.stress_test import (
    DEFAULT_SCENARIOS,
    DEFAULT_SCENARIO_NAMES,
    EXTREME_LOSS_THRESHOLD,
    EXTREME_SHOCK_THRESHOLD,
    SHOCK_MAX,
    SHOCK_MIN,
    TABLE_COLUMNS,
    Scenario,
    ShockSet,
    ShockValidationError,
    evaluate_scenario,
    evaluate_stress,
    parse_shocks,
    scenario_comparison,
    scenario_spread,
    shock_warnings,
    validate_shocks,
)


def weights(cash, fixed_income, equity, gold):
    return parse_weights({"cash": cash, "fixed_income": fixed_income, "equity": equity, "gold": gold})


def shocks(cash=0.0, fixed_income=0.0, equity=0.0, gold=0.0):
    return parse_shocks({"cash": cash, "fixed_income": fixed_income, "equity": equity, "gold": gold})


def custom_scenario(name="自定义情景", cash=0.0, fixed_income=0.0, equity=0.0, gold=0.0):
    return Scenario(name=name, shocks=shocks(cash, fixed_income, equity, gold))


# ---------------------------------------------------------------------------
# 配置常量与默认情景
# ---------------------------------------------------------------------------


def test_default_scenarios_match_plan_table():
    assert DEFAULT_SCENARIO_NAMES == ("温和回撤", "权益市场明显下跌", "多资产同时承压")
    expected = [
        {"cash": 0.00, "fixed_income": -0.02, "equity": -0.10, "gold": -0.03},
        {"cash": 0.00, "fixed_income": -0.03, "equity": -0.25, "gold": 0.02},
        {"cash": 0.00, "fixed_income": -0.08, "equity": -0.30, "gold": -0.10},
    ]
    assert isinstance(DEFAULT_SCENARIOS, tuple) and len(DEFAULT_SCENARIOS) == 3
    for scenario, shocks_expected in zip(DEFAULT_SCENARIOS, expected):
        assert scenario.shocks.as_dict() == shocks_expected
        assert scenario.note.strip()


def test_threshold_constants_are_documented_demo_values():
    assert SHOCK_MIN == -1.0 and SHOCK_MAX == 1.0
    assert EXTREME_SHOCK_THRESHOLD == 0.50
    assert EXTREME_LOSS_THRESHOLD == -0.30


def test_shock_set_and_scenario_are_frozen_and_validated():
    valid = shocks(0.0, -0.02, -0.10, -0.03)
    with pytest.raises(FrozenInstanceError):
        valid.equity = -0.5  # type: ignore[misc]

    with pytest.raises(ShockValidationError):
        ShockSet(0.0, 0.0, -1.5, 0.0)

    scenario = custom_scenario(equity=-0.1)
    with pytest.raises(FrozenInstanceError):
        scenario.name = "改名"  # type: ignore[misc]

    with pytest.raises(ValueError, match="情景名称不能为空"):
        Scenario(name="  ", shocks=valid)
    with pytest.raises(ValueError, match="必须为 ShockSet"):
        Scenario(name="坏情景", shocks={"equity": -0.1})  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 冲击校验
# ---------------------------------------------------------------------------


def test_validate_shocks_accepts_valid_values():
    assert validate_shocks({"cash": 0.0, "fixed_income": -0.02, "equity": -0.10, "gold": -0.03}) == []
    assert validate_shocks({"cash": 0, "fixed_income": 0, "equity": 1, "gold": -1}) == []
    assert validate_shocks({"cash": "0.0", "fixed_income": "0.1", "equity": "-0.2", "gold": "0"}) == []


def test_validate_shocks_reports_missing_fields():
    errors = validate_shocks({})
    assert len(errors) == 4
    assert all(message.startswith("缺少") for message in errors)

    errors = validate_shocks({"cash": 0.0, "equity": -0.1})
    assert len(errors) == 2
    assert any("缺少固收类冲击值（fixed_income）" in message for message in errors)
    assert any("缺少黄金类冲击值（gold）" in message for message in errors)


def test_validate_shocks_rejects_unknown_key():
    errors = validate_shocks({"cash": 0.0, "fixed_income": 0.0, "equity": 0.0, "gold": 0.0, "bond": 0.0})
    assert len(errors) == 1
    assert "未知资产类别：bond" in errors[0]


@pytest.mark.parametrize("bad_value", ["abc", float("nan"), float("inf"), True, None, ""])
def test_validate_shocks_rejects_non_numeric_nan_bool_none(bad_value):
    errors = validate_shocks({"cash": 0.0, "fixed_income": 0.0, "equity": bad_value, "gold": 0.0})
    assert len(errors) == 1
    assert "权益类冲击" in errors[0]


def test_validate_shocks_rejects_out_of_range_with_precise_value():
    low = validate_shocks({"cash": 0.0, "fixed_income": 0.0, "equity": -1.000001, "gold": 0.0})
    assert len(low) == 1
    assert "权益类冲击必须在 -100% 到 +100% 之间" in low[0]
    assert "当前值：-100.0001%" in low[0]

    high = validate_shocks({"cash": 1.5, "fixed_income": 0.0, "equity": 0.0, "gold": 0.0})
    assert len(high) == 1
    assert "现金及货币类冲击必须在 -100% 到 +100% 之间" in high[0]
    assert "当前值：150%" in high[0]


def test_validate_shocks_rejects_non_mapping():
    assert validate_shocks([0.0, 0.0, -0.1, 0.0]) == ["冲击必须为 {资产代码: 冲击幅度} 形式的字典"]
    assert validate_shocks("-10%") == ["冲击必须为 {资产代码: 冲击幅度} 形式的字典"]


def test_parse_shocks_raises_with_all_errors():
    with pytest.raises(ShockValidationError) as exc_info:
        parse_shocks({"cash": 0.0, "fixed_income": 0.0, "equity": -1.5})
    assert isinstance(exc_info.value, ValueError)
    assert len(exc_info.value.errors) == 2  # 黄金类缺失 + 权益类越界
    assert any("缺少黄金类冲击值" in message for message in exc_info.value.errors)
    assert any("权益类冲击必须在 -100% 到 +100% 之间" in message for message in exc_info.value.errors)


# ---------------------------------------------------------------------------
# 单资产 / 多资产手算核对
# ---------------------------------------------------------------------------


def test_single_asset_hand_calculation_equity_loss():
    result = evaluate_stress(weights(0, 0, 1, 0), shocks(equity=-0.10), total_amount=100_000)

    assert result.portfolio_return == pytest.approx(-0.10)
    assert result.pre_amount == pytest.approx(100_000)
    assert result.post_amount == pytest.approx(90_000)
    assert result.pnl_amount == pytest.approx(-10_000)
    assert result.warnings == ()

    table = result.table.set_index("asset")
    assert table.loc["equity", "pre_amount"] == pytest.approx(100_000)
    assert table.loc["equity", "post_amount"] == pytest.approx(90_000)
    assert table.loc["equity", "pnl_amount"] == pytest.approx(-10_000)
    assert table.loc["equity", "return_contribution"] == pytest.approx(-0.10)
    for asset in ("cash", "fixed_income", "gold"):
        assert table.loc[asset, "pnl_amount"] == pytest.approx(0.0)
        assert table.loc[asset, "return_contribution"] == pytest.approx(0.0)


def test_single_asset_hand_calculation_gold_gain():
    result = evaluate_stress(weights(0, 0, 0, 1), shocks(gold=0.20), total_amount=50_000)
    assert result.portfolio_return == pytest.approx(0.20)
    assert result.post_amount == pytest.approx(60_000)
    assert result.pnl_amount == pytest.approx(10_000)


def test_defensive_mild_pullback_hand_calculation():
    # 防御示例 30/50/10/10 × (0, -2%, -10%, -3%)
    # R = 0.5×(-2%) + 0.1×(-10%) + 0.1×(-3%) = -2.30%
    result = evaluate_scenario(model_portfolio("防御示例"), DEFAULT_SCENARIOS[0], total_amount=1_000_000)

    assert result.portfolio_return == pytest.approx(-0.023)
    assert result.pre_amount == pytest.approx(1_000_000)
    assert result.post_amount == pytest.approx(977_000)
    assert result.pnl_amount == pytest.approx(-23_000)

    table = result.table.set_index("asset")
    expected = {
        "cash": (300_000, 300_000, 0, 0.0),
        "fixed_income": (500_000, 490_000, -10_000, -0.010),
        "equity": (100_000, 90_000, -10_000, -0.010),
        "gold": (100_000, 97_000, -3_000, -0.003),
    }
    for asset, (pre, post, pnl, contribution) in expected.items():
        assert table.loc[asset, "pre_amount"] == pytest.approx(pre)
        assert table.loc[asset, "post_amount"] == pytest.approx(post)
        assert table.loc[asset, "pnl_amount"] == pytest.approx(pnl)
        assert table.loc[asset, "return_contribution"] == pytest.approx(contribution)


def test_balanced_equity_selloff_hand_calculation():
    # 平衡示例 15/40/35/10 × (0, -3%, -25%, +2%)
    # R = 0.4×(-3%) + 0.35×(-25%) + 0.1×(+2%) = -9.75%
    result = evaluate_scenario(model_portfolio("平衡示例"), DEFAULT_SCENARIOS[1])

    assert result.portfolio_return == pytest.approx(-0.0975)
    table = result.table.set_index("asset")
    assert table.loc["cash", "return_contribution"] == pytest.approx(0.0)
    assert table.loc["fixed_income", "return_contribution"] == pytest.approx(-0.012)
    assert table.loc["equity", "return_contribution"] == pytest.approx(-0.0875)
    assert table.loc["gold", "return_contribution"] == pytest.approx(0.002)


def test_growth_broad_selloff_hand_calculation():
    # 成长示例 10/25/55/10 × (0, -8%, -30%, -10%)
    # R = 0.25×(-8%) + 0.55×(-30%) + 0.1×(-10%) = -19.50%
    result = evaluate_scenario(model_portfolio("成长示例"), DEFAULT_SCENARIOS[2], total_amount=500_000)
    assert result.portfolio_return == pytest.approx(-0.195)
    assert result.pnl_amount == pytest.approx(-97_500)
    assert result.post_amount == pytest.approx(402_500)


def test_balanced_broad_selloff_amounts_hand_calculation():
    # 平衡示例 × 多资产同时承压，V0 = 500,000 → ΔV = -73,500，V1 = 426,500
    result = evaluate_scenario(model_portfolio("平衡示例"), DEFAULT_SCENARIOS[2], total_amount=500_000)

    assert result.portfolio_return == pytest.approx(-0.147)
    assert result.pre_amount == pytest.approx(500_000)
    assert result.pnl_amount == pytest.approx(-73_500)
    assert result.post_amount == pytest.approx(426_500)

    table = result.table.set_index("asset")
    expected = {
        "cash": (75_000, 75_000, 0, 0.0),
        "fixed_income": (200_000, 184_000, -16_000, -0.032),
        "equity": (175_000, 122_500, -52_500, -0.105),
        "gold": (50_000, 45_000, -5_000, -0.010),
    }
    for asset, (pre, post, pnl, contribution) in expected.items():
        assert table.loc[asset, "pre_amount"] == pytest.approx(pre)
        assert table.loc[asset, "post_amount"] == pytest.approx(post)
        assert table.loc[asset, "pnl_amount"] == pytest.approx(pnl)
        assert table.loc[asset, "return_contribution"] == pytest.approx(contribution)


# ---------------------------------------------------------------------------
# 明细表不变量
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "portfolio_name, scenario_index, amount",
    [("防御示例", 0, 1_000_000), ("平衡示例", 1, 500_000), ("成长示例", 2, 123_456.78), ("平衡示例", 2, 0)],
)
def test_table_invariants(portfolio_name, scenario_index, amount):
    result = evaluate_scenario(model_portfolio(portfolio_name), DEFAULT_SCENARIOS[scenario_index], amount)
    table = result.table

    assert list(table.columns) == list(TABLE_COLUMNS)
    assert list(table["asset"]) == list(ASSET_CLASSES)
    assert table["pre_amount"].sum() == pytest.approx(result.pre_amount)
    assert table["post_amount"].sum() == pytest.approx(result.post_amount)
    assert table["pnl_amount"].sum() == pytest.approx(result.pnl_amount)
    assert table["return_contribution"].sum() == pytest.approx(result.portfolio_return)
    assert np.allclose(table["post_amount"], table["pre_amount"] * (1.0 + table["shock"]))
    assert np.allclose(table["pnl_amount"], table["pre_amount"] * table["shock"])
    assert np.allclose(table["return_contribution"], table["weight"] * table["shock"])
    assert result.post_amount == pytest.approx(result.pre_amount * (1.0 + result.portfolio_return))
    assert result.pnl_amount == pytest.approx(result.post_amount - result.pre_amount)


# ---------------------------------------------------------------------------
# 零权重 / 零冲击 / 正负抵消
# ---------------------------------------------------------------------------


def test_zero_weight_assets_contribute_nothing():
    result = evaluate_stress(
        weights(0.5, 0.5, 0.0, 0.0),
        shocks(cash=0.0, fixed_income=-0.02, equity=-0.30, gold=-0.20),
        total_amount=200_000,
    )
    assert result.portfolio_return == pytest.approx(-0.01)
    table = result.table.set_index("asset")
    for asset in ("equity", "gold"):
        assert table.loc[asset, "pre_amount"] == pytest.approx(0.0)
        assert table.loc[asset, "post_amount"] == pytest.approx(0.0)
        assert table.loc[asset, "pnl_amount"] == pytest.approx(0.0)
        assert table.loc[asset, "return_contribution"] == pytest.approx(0.0)


def test_zero_weight_asset_with_extreme_shock_still_warns_about_input():
    result = evaluate_stress(
        weights(0.5, 0.5, 0.0, 0.0),
        shocks(fixed_income=-0.02, equity=-0.60),
        total_amount=100_000,
    )
    assert result.portfolio_return == pytest.approx(-0.01)
    assert len(result.warnings) == 1
    assert "权益类冲击 -60.0%" in result.warnings[0]


def test_100_percent_cash_ignores_other_asset_shocks():
    result = evaluate_stress(
        weights(1.0, 0.0, 0.0, 0.0),
        shocks(cash=0.0, fixed_income=-0.05, equity=-0.40, gold=-0.20),
        total_amount=100_000,
    )
    assert result.portfolio_return == pytest.approx(0.0)
    assert result.pnl_amount == pytest.approx(0.0)
    assert result.post_amount == pytest.approx(100_000)
    assert result.table["return_contribution"].abs().sum() == pytest.approx(0.0)


def test_all_zero_shocks_give_zero_change_and_no_warning():
    result = evaluate_stress(model_portfolio("平衡示例"), shocks(), total_amount=500_000)
    assert result.portfolio_return == pytest.approx(0.0)
    assert result.pnl_amount == pytest.approx(0.0)
    assert result.post_amount == pytest.approx(500_000)
    assert result.warnings == ()
    assert result.table["pnl_amount"].abs().sum() == pytest.approx(0.0)
    assert result.table["return_contribution"].abs().sum() == pytest.approx(0.0)


def test_offsetting_shocks_can_sum_to_zero_without_division():
    result = evaluate_stress(
        weights(0.0, 0.5, 0.5, 0.0),
        shocks(fixed_income=0.10, equity=-0.10),
        total_amount=500_000,
    )
    assert result.portfolio_return == pytest.approx(0.0)
    assert result.pnl_amount == pytest.approx(0.0)
    table = result.table.set_index("asset")
    assert table.loc["fixed_income", "pnl_amount"] == pytest.approx(25_000)
    assert table.loc["equity", "pnl_amount"] == pytest.approx(-25_000)


# ---------------------------------------------------------------------------
# 极端值警告（不阻止计算）
# ---------------------------------------------------------------------------


def test_asset_level_extreme_shock_warning_boundaries():
    assert shock_warnings(shocks(equity=-0.50)) == []
    assert shock_warnings(shocks(equity=0.50)) == []

    below = shock_warnings(shocks(equity=-0.500001))
    assert len(below) == 1
    assert "极端冲击提示" in below[0]
    assert "权益类冲击 -50.0%" in below[0]
    assert "50% 演示阈值" in below[0]

    above = shock_warnings(shocks(gold=0.500001))
    assert len(above) == 1 and "黄金类冲击 +50.0%" in above[0]


def test_shock_minus_100_percent_is_valid_and_warned():
    result = evaluate_stress(weights(0, 0, 1, 0), shocks(equity=-1.0), total_amount=100_000)
    assert result.portfolio_return == pytest.approx(-1.0)
    assert result.post_amount == pytest.approx(0.0)
    assert result.pnl_amount == pytest.approx(-100_000)
    codes = " ".join(result.warnings)
    assert "极端冲击提示" in codes
    assert "组合情景亏损达到 -100.00%" in codes


def test_shock_plus_100_percent_is_valid_and_warned():
    result = evaluate_stress(weights(0, 0, 1, 0), shocks(equity=1.0), total_amount=100_000)
    assert result.portfolio_return == pytest.approx(1.0)
    assert result.post_amount == pytest.approx(200_000)
    assert result.pnl_amount == pytest.approx(100_000)
    assert len(result.warnings) == 1 and "极端冲击提示" in result.warnings[0]


def test_portfolio_level_extreme_loss_warning_boundaries():
    exactly = evaluate_stress(weights(0, 0, 1, 0), shocks(equity=-0.30))
    assert exactly.portfolio_return == pytest.approx(-0.30)
    assert exactly.warnings == ()

    below = evaluate_stress(weights(0, 0, 1, 0), shocks(equity=-0.300001))
    assert below.portfolio_return < EXTREME_LOSS_THRESHOLD
    assert len(below.warnings) == 1
    assert "组合情景亏损达到" in below.warnings[0]
    assert "-30% 演示阈值" in below.warnings[0]


def test_all_assets_minus_40_triggers_only_portfolio_warning():
    result = evaluate_stress(
        model_portfolio("成长示例"),
        shocks(cash=-0.40, fixed_income=-0.40, equity=-0.40, gold=-0.40),
    )
    assert result.portfolio_return == pytest.approx(-0.40)
    assert len(result.warnings) == 1
    assert "组合情景亏损达到" in result.warnings[0]
    assert "极端冲击提示" not in result.warnings[0]


def test_both_asset_and_portfolio_warnings_can_fire_together():
    # 成长示例，权益 -60% → R = 0.55 × -60% = -33%
    result = evaluate_stress(model_portfolio("成长示例"), shocks(equity=-0.60))
    assert result.portfolio_return == pytest.approx(-0.33)
    assert len(result.warnings) == 2
    assert any("极端冲击提示" in message for message in result.warnings)
    assert any("组合情景亏损达到" in message for message in result.warnings)


# ---------------------------------------------------------------------------
# 金额校验与入参类型
# ---------------------------------------------------------------------------


def test_amount_zero_and_scaling():
    portfolio = model_portfolio("平衡示例")
    scenario = DEFAULT_SCENARIOS[2]

    zero = evaluate_scenario(portfolio, scenario, total_amount=0)
    assert zero.portfolio_return == pytest.approx(-0.147)
    assert zero.pre_amount == 0.0 and zero.post_amount == 0.0 and zero.pnl_amount == 0.0
    assert zero.table["pnl_amount"].abs().sum() == 0.0

    base = evaluate_scenario(portfolio, scenario, total_amount=100_000)
    doubled = evaluate_scenario(portfolio, scenario, total_amount=200_000)
    assert doubled.portfolio_return == pytest.approx(base.portfolio_return)
    assert doubled.pnl_amount == pytest.approx(2 * base.pnl_amount)
    assert doubled.post_amount == pytest.approx(2 * base.post_amount)
    assert doubled.table["pnl_amount"].to_numpy() == pytest.approx(2 * base.table["pnl_amount"].to_numpy())

    unit = evaluate_scenario(portfolio, scenario)  # 默认 total_amount = 1.0
    assert unit.pre_amount == pytest.approx(1.0)
    assert unit.post_amount == pytest.approx(1.0 + unit.portfolio_return)


@pytest.mark.parametrize("bad_amount", [-1, True, "500000", float("nan"), float("inf")])
def test_amount_rejects_invalid_values(bad_amount):
    with pytest.raises(ValueError):
        evaluate_stress(model_portfolio("平衡示例"), shocks(), total_amount=bad_amount)


def test_evaluate_rejects_wrong_argument_types():
    valid_weights = model_portfolio("平衡示例")
    valid_shocks = shocks(equity=-0.1)

    with pytest.raises(ValueError, match="PortfolioWeights"):
        evaluate_stress({"cash": 1.0}, valid_shocks)
    with pytest.raises(ValueError, match="ShockSet"):
        evaluate_stress(valid_weights, {"equity": -0.1})
    with pytest.raises(ValueError, match="Scenario"):
        evaluate_scenario(valid_weights, {"name": "坏情景"})


# ---------------------------------------------------------------------------
# 多组合对比
# ---------------------------------------------------------------------------


def test_scenario_comparison_matrix_and_consistency():
    portfolios = {name: model_portfolio(name) for name in MODEL_PORTFOLIO_NAMES}
    comparison = scenario_comparison(portfolios, DEFAULT_SCENARIOS)

    assert comparison.shape == (3, 3)
    assert comparison.index.tolist() == list(DEFAULT_SCENARIO_NAMES)
    assert comparison.columns.tolist() == list(MODEL_PORTFOLIO_NAMES)

    expected = np.array(
        [
            [-0.023, -0.046, -0.063],   # 温和回撤
            [-0.038, -0.0975, -0.143],  # 权益市场明显下跌
            [-0.080, -0.147, -0.195],   # 多资产同时承压
        ]
    )
    assert np.allclose(comparison.to_numpy(), expected)

    # 每个格子与逐对 evaluate_scenario 的结果一致
    for scenario in DEFAULT_SCENARIOS:
        for name, weight_set in portfolios.items():
            assert comparison.loc[scenario.name, name] == pytest.approx(
                evaluate_scenario(weight_set, scenario).portfolio_return
            )

    # 重复调用结果完全一致
    pd.testing.assert_frame_equal(comparison, scenario_comparison(portfolios, DEFAULT_SCENARIOS))


def test_scenario_spread_values():
    portfolios = {name: model_portfolio(name) for name in MODEL_PORTFOLIO_NAMES}
    comparison = scenario_comparison(portfolios, DEFAULT_SCENARIOS)
    spread = scenario_spread(comparison)

    assert spread.name == "spread"
    assert spread.index.tolist() == list(DEFAULT_SCENARIO_NAMES)
    assert spread.to_numpy() == pytest.approx([0.040, 0.105, 0.115])
    assert np.allclose(spread.to_numpy(), (comparison.max(axis=1) - comparison.min(axis=1)).to_numpy())

    single = comparison[["防御示例"]]
    assert scenario_spread(single).abs().sum() == pytest.approx(0.0)


def test_scenario_comparison_validation():
    portfolios = {name: model_portfolio(name) for name in MODEL_PORTFOLIO_NAMES}
    with pytest.raises(ValueError, match="portfolios"):
        scenario_comparison({}, DEFAULT_SCENARIOS)
    with pytest.raises(ValueError, match="scenarios"):
        scenario_comparison(portfolios, [])
    with pytest.raises(ValueError, match="情景名称不能重复"):
        scenario_comparison(portfolios, [DEFAULT_SCENARIOS[0], DEFAULT_SCENARIOS[0]])
    with pytest.raises(ValueError, match="PortfolioWeights"):
        scenario_comparison({"坏组合": {"cash": 1.0}}, DEFAULT_SCENARIOS)
    with pytest.raises(ValueError):
        scenario_spread(pd.DataFrame())


def test_evaluate_scenario_equals_evaluate_stress():
    portfolio = model_portfolio("成长示例")
    scenario = DEFAULT_SCENARIOS[1]
    via_scenario = evaluate_scenario(portfolio, scenario, total_amount=250_000)
    via_stress = evaluate_stress(portfolio, scenario.shocks, total_amount=250_000)

    assert via_scenario.portfolio_return == via_stress.portfolio_return
    assert via_scenario.pre_amount == via_stress.pre_amount
    assert via_scenario.post_amount == via_stress.post_amount
    assert via_scenario.pnl_amount == via_stress.pnl_amount
    assert via_scenario.warnings == via_stress.warnings
    pd.testing.assert_frame_equal(via_scenario.table, via_stress.table)
