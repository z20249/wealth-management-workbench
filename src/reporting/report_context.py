"""报告上下文：调用第 1–4 周核心函数，组装报告所需的全部数据。

原则（第 5 周《报告设计稿》§4）：
- 本模块只做“调用核心函数 + 存字段”，不写公式、不做除法或减法、不硬编码结果数字；
- 第 5 周页面预览与 PDF 报告使用同一个 ReportContext 对象；
- 示例组合在报告内使用中性代号“示例组合 A / B / C”（按权益类权重升序编号），
  代号与权重均来自 model_portfolio；报告层不读取问卷的模拟配置参考档位字段。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping, Sequence

import pandas as pd

from src.client.profile import ClientProfile, profile_metrics, profile_warnings
from src.client.questionnaire import QuestionnaireResult, score_questionnaire
from src.data.synthetic_returns import (
    DEFAULT_RETURNS_PATH,
    SELECTED_SEED,
    load_synthetic_returns,
)
from src.portfolio.allocation import (
    MODEL_PORTFOLIOS,
    PortfolioWeights,
    allocation_amounts,
    concentration_hhi,
    low_volatility_weight,
    model_portfolio,
    weight_differences,
)
from src.portfolio.metrics import (
    DEFAULT_RISK_FREE_ANNUAL,
    PortfolioEvaluation,
    evaluate_portfolio,
)
from src.portfolio.stress_test import (
    DEFAULT_SCENARIOS,
    Scenario,
    StressResult,
    evaluate_scenario,
    scenario_comparison,
    scenario_spread,
)

# 手动调整 V_0 的判定容差（元）：|V_0 − 默认口径| > 0.005 视为手动调整
V0_TOLERANCE = 0.005

DEFAULT_PORTFOLIO_NAME = "平衡示例"
DEFAULT_BENCHMARK_NAME = "防御示例"
PORTFOLIO_ALIAS_LETTERS = "ABC"

# 教学演示作答：对应第 2 周页面“场景 2｜半年后买房、意愿偏高（触发 R1 与分差冲突）”
DEMO_ANSWERS: dict[str, str] = {
    "Q1": "C", "Q2": "C", "Q3": "C", "Q4": "C", "Q5": "C",
    "Q6": "A", "Q7": "B", "Q8": "C", "Q9": "B", "Q10": "C",
}


def portfolio_alias_map() -> dict[str, str]:
    """中性代号 → 第 3 周页面示例组合名（按权益类权重升序编号 A/B/C）。

    返回如 {"示例组合 A": "防御示例", "示例组合 B": "平衡示例", "示例组合 C": "成长示例"}；
    权重来自 model_portfolio，不在报告层另设常量。
    """
    ordered = sorted(MODEL_PORTFOLIOS, key=lambda name: model_portfolio(name).equity)
    return {
        f"示例组合 {letter}": name
        for letter, name in zip(PORTFOLIO_ALIAS_LETTERS, ordered)
    }


def alias_for(portfolio_name: str) -> str:
    """示例组合名 → 报告中性代号；未知名称抛 KeyError。"""
    for alias, name in portfolio_alias_map().items():
        if name == portfolio_name:
            return alias
    raise KeyError(f"未知示例组合：{portfolio_name}")


def _validate_total_amount(total_amount: Any) -> float:
    if isinstance(total_amount, bool) or not isinstance(total_amount, (int, float)):
        raise ValueError(f"报告基准金额 V_0 必须为数字，当前值：{total_amount!r}")
    value = float(total_amount)
    if not (value == value) or value in (float("inf"), float("-inf")):
        raise ValueError(f"报告基准金额 V_0 必须为有限数字，当前值：{total_amount!r}")
    if value < 0:
        raise ValueError(f"报告基准金额 V_0 不得为负数，当前值：{value:,.2f}")
    return value


@dataclass(frozen=True, eq=False)
class ReportContext:
    """报告所需全部数据的只读快照（字段全部来自核心函数返回值或输入本身）。"""

    generated_at: datetime
    client: ClientProfile
    profile_metrics: dict[str, Any]
    profile_warnings: tuple[str, ...]
    questionnaire: QuestionnaireResult

    portfolio_alias: str
    benchmark_alias: str
    portfolio_weights: PortfolioWeights
    benchmark_weights: PortfolioWeights

    scenarios: tuple[Scenario, ...]
    detail_scenario_name: str
    total_amount: float
    default_total_amount: float
    manual_adjusted: bool
    risk_free_annual: float

    seed: int
    n_months: int
    start_period: str
    end_period: str

    evaluation: PortfolioEvaluation
    model_evaluations: dict[str, PortfolioEvaluation]
    model_weights: dict[str, PortfolioWeights]
    model_hhi: dict[str, float]

    allocation_amounts: dict[str, float]
    weight_differences: dict[str, float]
    hhi: float
    low_volatility_weight: float

    stress_comparison: pd.DataFrame
    stress_spread: pd.Series
    stress_results: dict[tuple[str, str], StressResult]
    detail_result: StressResult
    worst_scenario_name: str
    worst_scenario_return: float


def build_report_context(
    client: ClientProfile,
    answers: Mapping[str, Any],
    portfolio_name: str = DEFAULT_PORTFOLIO_NAME,
    benchmark_name: str = DEFAULT_BENCHMARK_NAME,
    scenarios: Sequence[Scenario] | None = None,
    detail_scenario_name: str | None = None,
    total_amount: float | None = None,
    risk_free_annual: float = DEFAULT_RISK_FREE_ANNUAL,
    returns_df: pd.DataFrame | None = None,
    generated_at: datetime | None = None,
) -> ReportContext:
    """组装报告上下文：只调用第 1–4 周核心函数并保存返回值。

    参数
    ----
    client                : 已校验的 ClientProfile（第 1 周）。
    answers               : 10 题答案 {题号: 选项字母}（第 2 周）。
    portfolio_name        : 报告组合（三套示例组合之一，默认“平衡示例”）。
    benchmark_name        : 第 4 章对比基准示例组合（默认“防御示例”）。
    scenarios             : 压力情景序列（默认第 4 周三组演示情景）。
    detail_scenario_name  : 第 6 章逐资产明细所用情景（默认第一个情景）。
    total_amount          : 报告基准金额 V_0；None 时取画像“其他可投资金融资产”。
    risk_free_annual      : 无风险利率（年化小数）。
    returns_df            : 模拟月度收益表；None 时读取入库 CSV。
    generated_at          : 报告生成时间；None 时取当前时间。
    """
    if not isinstance(client, ClientProfile):
        raise ValueError("client 必须为已校验的 ClientProfile")

    scenario_tuple = tuple(DEFAULT_SCENARIOS if scenarios is None else scenarios)
    if not scenario_tuple:
        raise ValueError("scenarios 不能为空")
    scenario_names = [scenario.name for scenario in scenario_tuple]
    if len(set(scenario_names)) != len(scenario_names):
        raise ValueError("情景名称不能重复")
    if not all(isinstance(scenario, Scenario) for scenario in scenario_tuple):
        raise ValueError("scenarios 中的元素必须为 Scenario")

    detail_name = scenario_tuple[0].name if detail_scenario_name is None else detail_scenario_name
    if detail_name not in scenario_names:
        raise ValueError(f"detail_scenario_name 不在情景列表中：{detail_name}")

    metrics = profile_metrics(client)
    default_v0 = float(metrics["asset_structure"]["other_investable"])
    v0 = default_v0 if total_amount is None else _validate_total_amount(total_amount)
    manual_adjusted = abs(v0 - default_v0) > V0_TOLERANCE

    questionnaire = score_questionnaire(answers, client=client)

    weights = model_portfolio(portfolio_name)
    benchmark = model_portfolio(benchmark_name)

    data = load_synthetic_returns(DEFAULT_RETURNS_PATH) if returns_df is None else returns_df

    evaluation = evaluate_portfolio(data, weights, risk_free_annual=risk_free_annual)

    alias_map = portfolio_alias_map()
    model_weights = {alias: model_portfolio(name) for alias, name in alias_map.items()}
    model_evaluations = {
        alias: evaluate_portfolio(data, w, risk_free_annual=risk_free_annual)
        for alias, w in model_weights.items()
    }
    model_hhi = {alias: concentration_hhi(w) for alias, w in model_weights.items()}

    comparison = scenario_comparison(model_weights, scenario_tuple)
    spread = scenario_spread(comparison)
    stress_results = {
        (scenario.name, alias): evaluate_scenario(w, scenario, v0)
        for scenario in scenario_tuple
        for alias, w in model_weights.items()
    }

    portfolio_alias = alias_for(portfolio_name)
    detail_result = stress_results[(detail_name, portfolio_alias)]
    portfolio_column = comparison[portfolio_alias]
    worst_name = str(portfolio_column.idxmin())
    worst_return = float(portfolio_column.min())

    return ReportContext(
        generated_at=generated_at if generated_at is not None else datetime.now(),
        client=client,
        profile_metrics=metrics,
        profile_warnings=tuple(profile_warnings(client)),
        questionnaire=questionnaire,
        portfolio_alias=portfolio_alias,
        benchmark_alias=alias_for(benchmark_name),
        portfolio_weights=weights,
        benchmark_weights=benchmark,
        scenarios=scenario_tuple,
        detail_scenario_name=detail_name,
        total_amount=v0,
        default_total_amount=default_v0,
        manual_adjusted=manual_adjusted,
        risk_free_annual=float(risk_free_annual),
        seed=SELECTED_SEED,
        n_months=len(data),
        start_period=str(data.index[0]),
        end_period=str(data.index[-1]),
        evaluation=evaluation,
        model_evaluations=model_evaluations,
        model_weights=model_weights,
        model_hhi=model_hhi,
        allocation_amounts=allocation_amounts(weights, v0),
        weight_differences=weight_differences(weights, benchmark),
        hhi=concentration_hhi(weights),
        low_volatility_weight=low_volatility_weight(weights),
        stress_comparison=comparison,
        stress_spread=spread,
        stress_results=stress_results,
        detail_result=detail_result,
        worst_scenario_name=worst_name,
        worst_scenario_return=worst_return,
    )
