"""客户画像模块单元测试：输入校验、计算函数、除零/负数边界与预警规则。"""
from dataclasses import FrozenInstanceError

import pytest

from src.client.profile import (
    HIGH_COVERAGE_MONTHS,
    LOW_COVERAGE_MONTHS,
    ClientValidationError,
    asset_structure,
    cash_asset_ratio,
    emergency_fund_coverage_months,
    monthly_surplus,
    net_financial_assets,
    parse_client,
    profile_metrics,
    profile_warnings,
    validate_client_input,
)

VALID = {
    "client_id": "DEMO-TEST-01",
    "age_group": "30–39岁",
    "monthly_income": 20000,
    "monthly_expenses": 8000,
    "investable_assets": 500000,
    "emergency_fund": 50000,
    "total_liabilities": 0,
    "investment_horizon": "3–5年",
    "liquidity_need": "中",
    "investment_goal": "稳健增值",
    "investment_experience": "有一定经验",
}


def make_client(**overrides):
    return parse_client({**VALID, **overrides})


# ---------------------------------------------------------------------------
# 计算函数
# ---------------------------------------------------------------------------


def test_monthly_surplus_basic():
    assert monthly_surplus(20000, 8000) == 12000


def test_monthly_surplus_can_be_negative():
    # 支出高于收入是合法输入，结余为负由预警提示，而不是校验报错
    assert monthly_surplus(6000, 9000) == -3000


def test_monthly_surplus_rejects_negative_input():
    with pytest.raises(ValueError, match="不得为负数"):
        monthly_surplus(-1, 8000)
    with pytest.raises(ValueError, match="不得为负数"):
        monthly_surplus(20000, -1)


def test_coverage_months_basic():
    assert emergency_fund_coverage_months(50000, 8000) == pytest.approx(6.25)


def test_coverage_zero_expenses_returns_none():
    assert emergency_fund_coverage_months(50000, 0) is None


def test_coverage_zero_emergency_fund_is_zero():
    assert emergency_fund_coverage_months(0, 8000) == 0.0


def test_coverage_rejects_negative_input():
    with pytest.raises(ValueError, match="不得为负数"):
        emergency_fund_coverage_months(-1, 8000)


def test_cash_asset_ratio_basic():
    assert cash_asset_ratio(50000, 500000) == pytest.approx(0.10)


def test_cash_asset_ratio_zero_assets_returns_none():
    assert cash_asset_ratio(0, 0) is None
    assert cash_asset_ratio(50000, 0) is None


def test_net_financial_assets_positive_and_negative():
    assert net_financial_assets(500000, 150000) == 350000
    assert net_financial_assets(100000, 150000) == -50000


def test_asset_structure_splits_investable_assets():
    assert asset_structure(500000, 50000) == {
        "cash_equivalent": 50000,
        "other_investable": 450000,
    }


def test_asset_structure_rejects_emergency_above_assets():
    with pytest.raises(ValueError, match="不得大于"):
        asset_structure(100000, 100001)


# ---------------------------------------------------------------------------
# 输入校验
# ---------------------------------------------------------------------------


def test_validate_accepts_valid_record():
    assert validate_client_input(VALID) == []


def test_validate_accepts_numeric_strings_from_csv():
    record = {**VALID, "monthly_income": "20000", "total_liabilities": "0"}
    assert validate_client_input(record) == []


def test_validate_reports_every_missing_field():
    errors = validate_client_input({})
    assert len(errors) == 11
    assert all(message.startswith("缺少必填字段") for message in errors)


def test_validate_treats_nan_as_missing():
    errors = validate_client_input({**VALID, "monthly_income": float("nan")})
    assert len(errors) == 1
    assert "缺少必填字段：税后月收入" in errors[0]


def test_validate_rejects_negative_amounts():
    errors = validate_client_input({**VALID, "monthly_expenses": -1})
    assert any("每月必要支出不得为负数" in message for message in errors)

    errors = validate_client_input({**VALID, "emergency_fund": -0.01})
    assert any("应急备用金不得为负数" in message for message in errors)


def test_validate_rejects_emergency_above_investable_assets():
    errors = validate_client_input({**VALID, "emergency_fund": 600000})
    assert any("不得大于可投资金融资产" in message for message in errors)


def test_validate_rejects_invalid_category():
    errors = validate_client_input({**VALID, "liquidity_need": "很高"})
    assert len(errors) == 1
    assert "流动性需求取值无效" in errors[0]
    assert "低 / 中 / 高" in errors[0]


def test_validate_rejects_non_numeric_and_bool_amounts():
    errors = validate_client_input({**VALID, "monthly_income": "abc"})
    assert any("税后月收入必须为数字" in message for message in errors)

    errors = validate_client_input({**VALID, "monthly_income": True})
    assert any("税后月收入必须为数字" in message for message in errors)


def test_validate_rejects_non_mapping_input():
    assert validate_client_input(["not", "a", "dict"]) == ["客户数据必须为字典（键值对）"]


# ---------------------------------------------------------------------------
# parse_client
# ---------------------------------------------------------------------------


def test_parse_client_returns_frozen_profile():
    client = make_client()
    assert client.client_id == "DEMO-TEST-01"
    assert isinstance(client.monthly_income, float)
    with pytest.raises(FrozenInstanceError):
        client.monthly_income = 1  # type: ignore[misc]


def test_parse_client_raises_with_all_errors():
    with pytest.raises(ClientValidationError) as exc_info:
        parse_client({**VALID, "monthly_expenses": -1, "liquidity_need": "很高"})
    assert isinstance(exc_info.value, ValueError)
    assert len(exc_info.value.errors) == 2


# ---------------------------------------------------------------------------
# 指标汇总与预警
# ---------------------------------------------------------------------------


def test_profile_metrics_zero_denominators_return_none():
    client = make_client(monthly_expenses=0, investable_assets=0, emergency_fund=0)
    metrics = profile_metrics(client)
    assert metrics["monthly_surplus"] == 20000
    assert metrics["emergency_fund_coverage_months"] is None
    assert metrics["cash_asset_ratio"] is None
    assert metrics["net_financial_assets"] == 0


def test_profile_metrics_matches_individual_functions():
    client = make_client()
    metrics = profile_metrics(client)
    assert metrics["monthly_surplus"] == 12000
    assert metrics["emergency_fund_coverage_months"] == pytest.approx(6.25)
    assert metrics["cash_asset_ratio"] == pytest.approx(0.10)
    assert metrics["net_financial_assets"] == 500000
    assert metrics["asset_structure"] == {"cash_equivalent": 50000, "other_investable": 450000}


def test_profile_warnings_clean_client_has_no_warning():
    assert profile_warnings(make_client()) == []


def test_profile_warnings_negative_surplus():
    warnings = profile_warnings(make_client(monthly_income=6000, monthly_expenses=9000))
    assert any("月度结余为负" in message for message in warnings)


def test_profile_warnings_low_coverage():
    client = make_client(emergency_fund=5000, monthly_expenses=8000)
    warnings = profile_warnings(client)
    assert any("低于演示阈值" in message for message in warnings)
    assert LOW_COVERAGE_MONTHS == 3.0


def test_profile_warnings_high_coverage():
    client = make_client(emergency_fund=120000, monthly_expenses=8000)
    warnings = profile_warnings(client)
    assert any("高于演示阈值" in message for message in warnings)
    assert HIGH_COVERAGE_MONTHS == 12.0


def test_profile_warnings_negative_net_assets():
    client = make_client(investable_assets=100000, emergency_fund=30000, total_liabilities=150000)
    warnings = profile_warnings(client)
    assert any("金融净资产为负" in message for message in warnings)


def test_profile_warnings_zero_investable_assets():
    client = make_client(investable_assets=0, emergency_fund=0)
    warnings = profile_warnings(client)
    assert any("可投资金融资产为 0" in message for message in warnings)
