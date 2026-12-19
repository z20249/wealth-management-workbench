"""资产配置模块测试：示例组合、权重校验、金额拆分、低波动占比、HHI 与权重差异。"""
from dataclasses import FrozenInstanceError

import pytest

from src.portfolio.allocation import (
    ASSET_CLASSES,
    ASSET_LABELS,
    LOW_VOLATILITY_ASSETS,
    MODEL_PORTFOLIOS,
    MODEL_PORTFOLIO_NAMES,
    WEIGHT_TOLERANCE,
    PortfolioWeights,
    WeightValidationError,
    allocation_amounts,
    concentration_hhi,
    low_volatility_weight,
    model_portfolio,
    parse_weights,
    validate_weights,
    weight_differences,
)

EQUAL = {"cash": 0.25, "fixed_income": 0.25, "equity": 0.25, "gold": 0.25}


# ---------------------------------------------------------------------------
# 常量与示例组合
# ---------------------------------------------------------------------------


def test_asset_constants():
    assert ASSET_CLASSES == ("cash", "fixed_income", "equity", "gold")
    assert ASSET_LABELS == {
        "cash": "现金及货币类",
        "fixed_income": "固收类",
        "equity": "权益类",
        "gold": "黄金类",
    }
    assert LOW_VOLATILITY_ASSETS == ("cash", "fixed_income")


def test_model_portfolios_match_plan_table():
    assert MODEL_PORTFOLIO_NAMES == ("防御示例", "平衡示例", "成长示例")
    assert MODEL_PORTFOLIOS["防御示例"] == {"cash": 0.30, "fixed_income": 0.50, "equity": 0.10, "gold": 0.10}
    assert MODEL_PORTFOLIOS["平衡示例"] == {"cash": 0.15, "fixed_income": 0.40, "equity": 0.35, "gold": 0.10}
    assert MODEL_PORTFOLIOS["成长示例"] == {"cash": 0.10, "fixed_income": 0.25, "equity": 0.55, "gold": 0.10}
    for name in MODEL_PORTFOLIO_NAMES:
        weights = model_portfolio(name)
        assert weights.total == pytest.approx(1.0)
        assert weights.as_dict() == MODEL_PORTFOLIOS[name]


def test_unknown_model_name_raises_key_error():
    with pytest.raises(KeyError, match="未知示例组合"):
        model_portfolio("激进示例")


# ---------------------------------------------------------------------------
# 权重校验
# ---------------------------------------------------------------------------


def test_parse_valid_weights():
    weights = parse_weights(EQUAL)
    assert weights.as_dict() == EQUAL
    assert weights.as_list() == [0.25, 0.25, 0.25, 0.25]
    assert weights.total == pytest.approx(1.0)
    assert validate_weights(EQUAL) == []


def test_parse_accepts_numeric_strings():
    raw = {"cash": "0.25", "fixed_income": "0.25", "equity": "0.25", "gold": "0.25"}
    assert validate_weights(raw) == []
    assert parse_weights(raw).total == pytest.approx(1.0)


def test_weight_tolerance_boundary():
    assert WEIGHT_TOLERANCE == 1e-6
    just_inside_high = {"cash": 0.25 + 4e-7, "fixed_income": 0.25, "equity": 0.25, "gold": 0.25}
    just_inside_low = {"cash": 0.25 - 4e-7, "fixed_income": 0.25, "equity": 0.25, "gold": 0.25}
    assert validate_weights(just_inside_high) == []
    assert validate_weights(just_inside_low) == []

    just_outside = {"cash": 0.25 + 2e-6, "fixed_income": 0.25, "equity": 0.25, "gold": 0.25}
    errors = validate_weights(just_outside)
    assert len(errors) == 1 and "权重合计" in errors[0]


def test_rejects_sum_not_equal_to_one():
    errors = validate_weights({"cash": 0.30, "fixed_income": 0.30, "equity": 0.30, "gold": 0.0})
    assert len(errors) == 1
    assert "权重合计" in errors[0]
    assert "90.00%" in errors[0]
    assert "不做自动归一化" in errors[0]

    errors = validate_weights({"cash": 0.40, "fixed_income": 0.40, "equity": 0.40, "gold": 0.10})
    assert len(errors) == 1 and "130.00%" in errors[0]


def test_rejects_negative_and_above_one_weights():
    negative = {"cash": -0.10, "fixed_income": 0.40, "equity": 0.40, "gold": 0.30}
    errors = validate_weights(negative)
    assert len(errors) == 1
    assert "现金及货币类权重必须在 0–1 之间" in errors[0]

    above_one = {"cash": 1.20, "fixed_income": 0.0, "equity": 0.0, "gold": 0.0}
    errors = validate_weights(above_one)
    assert len(errors) == 1
    assert "现金及货币类权重必须在 0–1 之间" in errors[0]


def test_rejects_missing_and_unknown_keys():
    errors = validate_weights({"cash": 0.5, "equity": 0.5})
    assert len(errors) == 2
    assert any("缺少资产类别：固收类（fixed_income）" in e for e in errors)
    assert any("缺少资产类别：黄金类（gold）" in e for e in errors)

    errors = validate_weights({**EQUAL, "bond": 0.0})
    assert len(errors) == 1
    assert "未知资产类别：bond" in errors[0]


@pytest.mark.parametrize("bad_value", ["abc", float("nan"), float("inf"), True, None, ""])
def test_rejects_non_numeric_nan_bool_none(bad_value):
    errors = validate_weights({**EQUAL, "cash": bad_value})
    assert len(errors) == 1
    assert "现金及货币类" in errors[0]


def test_rejects_non_mapping_input():
    assert validate_weights([0.25, 0.25, 0.25, 0.25]) == ["权重必须为 {资产代码: 权重} 形式的字典"]
    assert validate_weights("0.25,0.25,0.25,0.25") == ["权重必须为 {资产代码: 权重} 形式的字典"]


def test_all_zero_weights_rejected():
    errors = validate_weights({"cash": 0.0, "fixed_income": 0.0, "equity": 0.0, "gold": 0.0})
    assert len(errors) == 1 and "0.00%" in errors[0]


def test_single_asset_full_weight_is_valid():
    weights = parse_weights({"cash": 0.0, "fixed_income": 0.0, "equity": 1.0, "gold": 0.0})
    assert weights.equity == 1.0
    assert concentration_hhi(weights) == pytest.approx(1.0)
    assert low_volatility_weight(weights) == pytest.approx(0.0)


def test_portfolio_weights_cannot_be_constructed_invalid():
    with pytest.raises(WeightValidationError):
        PortfolioWeights(0.5, 0.5, 0.5, 0.5)
    assert issubclass(WeightValidationError, ValueError)


def test_parse_weights_raises_with_all_errors():
    with pytest.raises(WeightValidationError) as exc_info:
        parse_weights({"cash": 0.5, "fixed_income": 0.5, "equity": -0.1})
    assert len(exc_info.value.errors) == 2


def test_portfolio_weights_is_frozen():
    weights = parse_weights(EQUAL)
    with pytest.raises(FrozenInstanceError):
        weights.cash = 0.5  # type: ignore[misc]


# ---------------------------------------------------------------------------
# 金额拆分、低波动占比、HHI、权重差异
# ---------------------------------------------------------------------------


def test_allocation_amounts():
    weights = parse_weights(EQUAL)
    amounts = allocation_amounts(weights, 500000)
    assert amounts == {"cash": 125000.0, "fixed_income": 125000.0, "equity": 125000.0, "gold": 125000.0}
    assert sum(amounts.values()) == pytest.approx(500000.0)
    assert allocation_amounts(weights, 0) == {asset: 0.0 for asset in ASSET_CLASSES}


@pytest.mark.parametrize("bad_total", [-1, True, "500000", float("nan"), float("inf")])
def test_allocation_amounts_rejects_bad_total(bad_total):
    weights = parse_weights(EQUAL)
    with pytest.raises(ValueError):
        allocation_amounts(weights, bad_total)


def test_low_volatility_weight():
    assert low_volatility_weight(model_portfolio("防御示例")) == pytest.approx(0.80)
    assert low_volatility_weight(model_portfolio("平衡示例")) == pytest.approx(0.55)
    assert low_volatility_weight(model_portfolio("成长示例")) == pytest.approx(0.35)
    assert low_volatility_weight(parse_weights(EQUAL)) == pytest.approx(0.50)


def test_concentration_hhi():
    assert concentration_hhi(parse_weights(EQUAL)) == pytest.approx(0.25)
    assert concentration_hhi(model_portfolio("防御示例")) == pytest.approx(0.36)
    assert concentration_hhi(model_portfolio("平衡示例")) == pytest.approx(0.315)
    assert concentration_hhi(model_portfolio("成长示例")) == pytest.approx(0.385)
    skewed = parse_weights({"cash": 0.5, "fixed_income": 0.3, "equity": 0.15, "gold": 0.05})
    assert concentration_hhi(skewed) == pytest.approx(0.365)
    for name in MODEL_PORTFOLIO_NAMES:
        assert 0.25 <= concentration_hhi(model_portfolio(name)) <= 1.0


def test_weight_differences():
    custom = parse_weights({"cash": 0.30, "fixed_income": 0.30, "equity": 0.30, "gold": 0.10})
    benchmark = model_portfolio("平衡示例")
    diff = weight_differences(custom, benchmark)
    assert diff == pytest.approx(
        {"cash": 0.15, "fixed_income": -0.10, "equity": -0.05, "gold": 0.0}
    )
    assert sum(diff.values()) == pytest.approx(0.0)
    assert weight_differences(benchmark, benchmark) == {asset: 0.0 for asset in ASSET_CLASSES}
