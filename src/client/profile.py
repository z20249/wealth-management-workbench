"""客户画像模块：字段校验与基础财务指标计算。

设计原则：
- 全部为纯函数，不依赖 Streamlit，便于单元测试与页面复用；
- 金额单位统一为人民币元，百分比内部用 0–1 小数，界面显示时再格式化；
- 缺失字段一律显式报错，不做静默默认；
- 除数为 0 的场景返回 None，由调用方显示为“无法计算”。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

# 分类字段的允许取值（教学示例分类，不是正式适当性分类）
AGE_GROUPS = ("18–24岁", "25–29岁", "30–39岁", "40–49岁", "50–59岁", "60岁及以上")
INVESTMENT_HORIZONS = ("1年内", "1–3年", "3–5年", "5年以上")
LIQUIDITY_NEEDS = ("低", "中", "高")
INVESTMENT_GOALS = ("资产保值", "稳健增值", "平衡增长", "积极成长")
EXPERIENCE_LEVELS = ("无经验", "有一定经验", "经验丰富")

# 客户字段顺序（与 data/sample/demo_clients.csv 的列顺序一致）
CLIENT_FIELDS = (
    "client_id",
    "age_group",
    "monthly_income",
    "monthly_expenses",
    "investable_assets",
    "emergency_fund",
    "total_liabilities",
    "investment_horizon",
    "liquidity_need",
    "investment_goal",
    "investment_experience",
)

CATEGORY_FIELDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "age_group": ("年龄区间", AGE_GROUPS),
    "investment_horizon": ("投资期限", INVESTMENT_HORIZONS),
    "liquidity_need": ("流动性需求", LIQUIDITY_NEEDS),
    "investment_goal": ("投资目标", INVESTMENT_GOALS),
    "investment_experience": ("投资经验", EXPERIENCE_LEVELS),
}

AMOUNT_FIELDS: dict[str, str] = {
    "monthly_income": "税后月收入",
    "monthly_expenses": "每月必要支出",
    "investable_assets": "可投资金融资产",
    "emergency_fund": "应急备用金",
    "total_liabilities": "总负债",
}

# 演示用预警阈值：教学设定，不是行业标准，也不构成建议
LOW_COVERAGE_MONTHS = 3.0
HIGH_COVERAGE_MONTHS = 12.0


class ClientValidationError(ValueError):
    """客户字段校验失败；errors 保存全部错误信息（中文）。"""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__("；".join(self.errors))


@dataclass(frozen=True)
class ClientProfile:
    """校验通过的虚构客户档案。"""

    client_id: str
    age_group: str
    monthly_income: float
    monthly_expenses: float
    investable_assets: float
    emergency_fund: float
    total_liabilities: float
    investment_horizon: str
    liquidity_need: str
    investment_goal: str
    investment_experience: str


# ---------------------------------------------------------------------------
# 内部工具
# ---------------------------------------------------------------------------


def _is_missing(value: Any) -> bool:
    """None、NaN、空字符串都视为缺失。"""
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


def _parse_amount(field: str, raw: Any) -> tuple[float | None, str | None]:
    """解析金额字段：必须存在、可转为有限数字、且不为负。"""
    label = AMOUNT_FIELDS[field]
    if _is_missing(raw):
        return None, f"缺少必填字段：{label}（{field}）"
    if isinstance(raw, bool):
        return None, f"{label}必须为数字，当前值：{raw!r}"
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, f"{label}必须为数字，当前值：{raw!r}"
    if not math.isfinite(value):
        return None, f"{label}必须为有限数字，当前值：{raw!r}"
    if value < 0:
        return None, f"{label}不得为负数，当前值：{value:,.2f}"
    return value, None


def _parse_category(field: str, raw: Any) -> tuple[str | None, str | None]:
    """解析分类字段：必须存在且落在允许取值内。"""
    label, allowed = CATEGORY_FIELDS[field]
    if _is_missing(raw):
        return None, f"缺少必填字段：{label}（{field}）"
    text = str(raw).strip()
    if text not in allowed:
        return None, f"{label}取值无效：{text!r}，可选值：{' / '.join(allowed)}"
    return text, None


def _require_amount(label: str, value: Any) -> float:
    """计算函数的防御性入参检查：非数字、非有限、负数一律抛 ValueError。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label}必须为数字，当前值：{value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{label}必须为有限数字，当前值：{value!r}")
    if number < 0:
        raise ValueError(f"{label}不得为负数，当前值：{number:,.2f}")
    return number


# ---------------------------------------------------------------------------
# 校验与解析
# ---------------------------------------------------------------------------


def validate_client_input(data: Mapping[str, Any]) -> list[str]:
    """校验一位客户的输入，返回全部错误信息；返回空列表表示通过。"""
    if not isinstance(data, Mapping):
        return ["客户数据必须为字典（键值对）"]

    errors: list[str] = []

    raw_id = data.get("client_id")
    if _is_missing(raw_id) or str(raw_id).strip() == "":
        errors.append("缺少必填字段：客户编号（client_id）")

    amounts: dict[str, float | None] = {}
    for field in AMOUNT_FIELDS:
        value, error = _parse_amount(field, data.get(field))
        amounts[field] = value
        if error:
            errors.append(error)

    for field in CATEGORY_FIELDS:
        _, error = _parse_category(field, data.get(field))
        if error:
            errors.append(error)

    emergency = amounts["emergency_fund"]
    investable = amounts["investable_assets"]
    if emergency is not None and investable is not None and emergency > investable:
        errors.append(
            f"应急备用金（{emergency:,.2f}）不得大于可投资金融资产（{investable:,.2f}）"
        )

    return errors


def parse_client(data: Mapping[str, Any]) -> ClientProfile:
    """校验并构造 ClientProfile；校验失败抛出 ClientValidationError。"""
    errors = validate_client_input(data)
    if errors:
        raise ClientValidationError(errors)

    amounts = {field: float(data[field]) for field in AMOUNT_FIELDS}
    categories = {field: str(data[field]).strip() for field in CATEGORY_FIELDS}
    return ClientProfile(
        client_id=str(data["client_id"]).strip(),
        **amounts,
        **categories,
    )


# ---------------------------------------------------------------------------
# 计算函数
# ---------------------------------------------------------------------------


def monthly_surplus(monthly_income: float, monthly_expenses: float) -> float:
    """月度结余 = 税后月收入 − 每月必要支出。结果可为负（月度赤字）。"""
    income = _require_amount("税后月收入", monthly_income)
    expenses = _require_amount("每月必要支出", monthly_expenses)
    return income - expenses


def emergency_fund_coverage_months(
    emergency_fund: float, monthly_expenses: float
) -> float | None:
    """应急资金覆盖月数 = 应急备用金 ÷ 每月必要支出；月支出为 0 时返回 None。"""
    fund = _require_amount("应急备用金", emergency_fund)
    expenses = _require_amount("每月必要支出", monthly_expenses)
    if expenses == 0:
        return None
    return fund / expenses


def cash_asset_ratio(emergency_fund: float, investable_assets: float) -> float | None:
    """现金类资产占比 = 应急备用金 ÷ 可投资金融资产；可投资资产为 0 时返回 None。

    演示口径：应急备用金视为可投资金融资产中的现金类部分（见 docs/METHODOLOGY.md）。
    """
    fund = _require_amount("应急备用金", emergency_fund)
    assets = _require_amount("可投资金融资产", investable_assets)
    if assets == 0:
        return None
    return fund / assets


def net_financial_assets(investable_assets: float, total_liabilities: float) -> float:
    """金融净资产（演示口径）= 可投资金融资产 − 总负债。结果可为负。"""
    assets = _require_amount("可投资金融资产", investable_assets)
    liabilities = _require_amount("总负债", total_liabilities)
    return assets - liabilities


def asset_structure(investable_assets: float, emergency_fund: float) -> dict[str, float]:
    """资产结构拆分：现金类（应急备用金）与其他可投资金融资产。"""
    assets = _require_amount("可投资金融资产", investable_assets)
    fund = _require_amount("应急备用金", emergency_fund)
    if fund > assets:
        raise ValueError("应急备用金不得大于可投资金融资产")
    return {
        "cash_equivalent": fund,
        "other_investable": assets - fund,
    }


def profile_metrics(client: ClientProfile) -> dict[str, Any]:
    """汇总一位客户的全部画像指标，供页面与测试共用。"""
    return {
        "monthly_surplus": monthly_surplus(client.monthly_income, client.monthly_expenses),
        "emergency_fund_coverage_months": emergency_fund_coverage_months(
            client.emergency_fund, client.monthly_expenses
        ),
        "cash_asset_ratio": cash_asset_ratio(client.emergency_fund, client.investable_assets),
        "net_financial_assets": net_financial_assets(
            client.investable_assets, client.total_liabilities
        ),
        "asset_structure": asset_structure(client.investable_assets, client.emergency_fund),
    }


def profile_warnings(client: ClientProfile) -> list[str]:
    """不阻断计算、但需要在页面提示的风险信号（规则见 docs/METHODOLOGY.md）。"""
    metrics = profile_metrics(client)
    warnings: list[str] = []

    surplus = metrics["monthly_surplus"]
    if surplus < 0:
        warnings.append(
            f"月度结余为负（{surplus:,.0f} 元）：每月必要支出高于税后收入，需先核查现金流。"
        )

    coverage = metrics["emergency_fund_coverage_months"]
    if coverage is not None:
        if coverage < LOW_COVERAGE_MONTHS:
            warnings.append(
                f"应急备用金仅覆盖 {coverage:.1f} 个月必要支出，"
                f"低于演示阈值 {LOW_COVERAGE_MONTHS:.0f} 个月。"
            )
        elif coverage > HIGH_COVERAGE_MONTHS:
            warnings.append(
                f"应急备用金覆盖 {coverage:.1f} 个月必要支出，"
                f"高于演示阈值 {HIGH_COVERAGE_MONTHS:.0f} 个月，现金类资产占比偏高。"
            )

    if client.investable_assets == 0:
        warnings.append("可投资金融资产为 0：现金类资产占比与资产结构无法计算。")

    net = metrics["net_financial_assets"]
    if net < 0:
        warnings.append(f"总负债高于可投资金融资产，金融净资产为负（{net:,.0f} 元）。")

    return warnings
