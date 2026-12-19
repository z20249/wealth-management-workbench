"""报告层测试：字体注册、PDF 生成、数字与核心函数一致、固定文案、V_0 口径、禁用词。

设计依据：第 5 周《报告设计稿》§9（含审核意见 9 条后的补充断言）。
"""
from __future__ import annotations

import math
import re
from datetime import datetime
from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest
from pypdf import PdfReader

from config.settings import DEMO_CLIENTS_PATH
from src.client.profile import parse_client
from src.client.questionnaire import score_questionnaire
from src.data.load_data import get_client_record, load_clients_csv
from src.data.synthetic_returns import (
    DEFAULT_RETURNS_PATH,
    SELECTED_SEED,
    load_synthetic_returns,
)
from src.portfolio.allocation import (
    ASSET_CLASSES,
    allocation_amounts,
    concentration_hhi,
    low_volatility_weight,
    model_portfolio,
    weight_differences,
)
from src.portfolio.metrics import DEFAULT_RISK_FREE_ANNUAL, evaluate_portfolio
from src.portfolio.stress_test import (
    DEFAULT_SCENARIOS,
    evaluate_scenario,
    scenario_comparison,
    scenario_spread,
)
from src.reporting import pdf_report, report_texts
from src.reporting.report_context import (
    DEMO_ANSWERS,
    build_report_context,
    portfolio_alias_map,
)

ROOT = Path(__file__).resolve().parent.parent
REPORTING_DIR = ROOT / "src" / "reporting"
GENERATED_AT = datetime(2026, 12, 19, 16, 0, 0)

ALL_B = {f"Q{i}": "B" for i in range(1, 11)}
ALL_D = {f"Q{i}": "D" for i in range(1, 11)}


def norm(text: str) -> str:
    """去掉全部空白，便于跨换行搜索。"""
    return "".join(str(text).split())


def extract_text(pdf_bytes: bytes) -> str:
    reader = PdfReader(BytesIO(pdf_bytes))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def load_client(client_id: str):
    df = load_clients_csv(DEMO_CLIENTS_PATH)
    return parse_client(get_client_record(df, client_id))


@pytest.fixture(scope="module")
def returns_df() -> pd.DataFrame:
    return load_synthetic_returns(DEFAULT_RETURNS_PATH)


@pytest.fixture(scope="module")
def context(returns_df):
    return build_report_context(
        client=load_client("DEMO-0001"),
        answers=DEMO_ANSWERS,
        portfolio_name="平衡示例",
        benchmark_name="防御示例",
        scenarios=DEFAULT_SCENARIOS,
        detail_scenario_name="多资产同时承压",
        total_amount=None,
        risk_free_annual=DEFAULT_RISK_FREE_ANNUAL,
        returns_df=returns_df,
        generated_at=GENERATED_AT,
    )


@pytest.fixture(scope="module")
def pdf_bytes(context) -> bytes:
    return pdf_report.build_report_bytes(context)


@pytest.fixture(scope="module")
def pdf_text(pdf_bytes) -> str:
    return extract_text(pdf_bytes)


# ---------------------------------------------------------------------------
# 1. 字体注册
# ---------------------------------------------------------------------------


def test_font_registration_prefers_msyh():
    family, source = pdf_report.register_cjk_fonts()
    assert (family, source) == ("ReportCJK", "msyh")


def test_font_registration_falls_back_to_cid(monkeypatch):
    monkeypatch.setattr(pdf_report, "FONT_CANDIDATES", ())
    monkeypatch.delenv("REPORT_FONT_PATH", raising=False)
    monkeypatch.delenv("REPORT_FONT_BOLD_PATH", raising=False)
    family, source = pdf_report.register_cjk_fonts()
    assert source == "cid"
    assert family == "STSong-Light"


# ---------------------------------------------------------------------------
# 2. 生成不报错、文件名与目录
# ---------------------------------------------------------------------------


def test_pdf_generation_basic(pdf_bytes):
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 20_000
    reader = PdfReader(BytesIO(pdf_bytes))
    assert len(reader.pages) >= 4


def test_write_report_creates_file_with_expected_name(context, tmp_path):
    out_dir = tmp_path / "nested" / "reports"
    path = pdf_report.write_report(
        context, output_dir=out_dir, generated_at=datetime(2026, 12, 19, 16, 0, 0)
    )
    assert path.name == "DEMO-0001_client_report_20261219_160000.pdf"
    assert path.exists()
    assert path.read_bytes().startswith(b"%PDF-")


def test_report_filename_format():
    assert (
        pdf_report.report_filename("DEMO-0001", datetime(2026, 12, 19, 16, 0, 0))
        == "DEMO-0001_client_report_20261219_160000.pdf"
    )


# ---------------------------------------------------------------------------
# 3. 中文字体不缺失
# ---------------------------------------------------------------------------


def test_embedded_cjk_font_and_keywords(pdf_bytes, pdf_text):
    text = norm(pdf_text)
    for keyword in ("客户画像", "教学模拟", "免责声明", "关键风险提示", "情景压力测试"):
        assert keyword in text

    reader = PdfReader(BytesIO(pdf_bytes))
    embedded = False
    base_names: list[str] = []
    for page in reader.pages:
        resources = page.get("/Resources")
        fonts = resources.get("/Font", {}) if resources is not None else {}
        for key in fonts:
            font = fonts[key].get_object()
            base_names.append(str(font.get("/BaseFont", "")))
            descriptor = font.get("/FontDescriptor")
            if descriptor is not None and "/FontFile2" in descriptor.get_object():
                embedded = True
    assert embedded, "PDF 中未找到嵌入的 TrueType 子集（/FontFile2）"
    assert any("MicrosoftYaHei" in name for name in base_names)


# ---------------------------------------------------------------------------
# 4. 上下文同源（不重算）
# ---------------------------------------------------------------------------


def test_context_is_same_source(context, returns_df):
    client = load_client("DEMO-0001")
    assert context.questionnaire == score_questionnaire(DEMO_ANSWERS, client=client)

    weights = model_portfolio("平衡示例")
    expected_eval = evaluate_portfolio(returns_df, weights, risk_free_annual=DEFAULT_RISK_FREE_ANNUAL)
    assert context.evaluation.metrics == expected_eval.metrics
    assert context.evaluation.risk_contribution.portfolio_volatility_monthly == pytest.approx(
        expected_eval.risk_contribution.portfolio_volatility_monthly
    )
    pd.testing.assert_frame_equal(context.evaluation.correlation, expected_eval.correlation)
    pd.testing.assert_frame_equal(
        context.evaluation.risk_contribution.table, expected_eval.risk_contribution.table
    )

    assert context.allocation_amounts == allocation_amounts(weights, context.total_amount)
    assert context.weight_differences == weight_differences(weights, model_portfolio("防御示例"))
    assert context.hhi == concentration_hhi(weights)
    assert context.low_volatility_weight == low_volatility_weight(weights)

    aliases = portfolio_alias_map()
    expected_comparison = scenario_comparison(
        {alias: model_portfolio(name) for alias, name in aliases.items()}, DEFAULT_SCENARIOS
    )
    pd.testing.assert_frame_equal(context.stress_comparison, expected_comparison)
    pd.testing.assert_series_equal(context.stress_spread, scenario_spread(expected_comparison))

    for scenario in DEFAULT_SCENARIOS:
        for alias, name in aliases.items():
            expected = evaluate_scenario(model_portfolio(name), scenario, context.total_amount)
            stored = context.stress_results[(scenario.name, alias)]
            assert stored.portfolio_return == expected.portfolio_return
            assert stored.pre_amount == expected.pre_amount
            assert stored.post_amount == expected.post_amount
            assert stored.pnl_amount == expected.pnl_amount
            assert stored.warnings == expected.warnings
            pd.testing.assert_frame_equal(stored.table, expected.table)


# ---------------------------------------------------------------------------
# 5. 报告数字与核心函数一致
# ---------------------------------------------------------------------------


def test_report_numbers_match_core_functions(context, pdf_text):
    text = norm(pdf_text)
    metrics = context.profile_metrics
    q = context.questionnaire
    m = context.evaluation.metrics

    expected: list[str] = [
        f"{metrics['monthly_surplus']:,.2f}",
        f"{metrics['emergency_fund_coverage_months']:.1f}个月",
        f"{metrics['cash_asset_ratio']:.2%}",
        f"{metrics['net_financial_assets']:,.2f}",
        q.display_name,
        f"{q.willingness_score}/16",
        f"{q.constraint_score}/16",
        f"{m.cumulative_return:.2%}",
        f"{m.annualized_return:.2%}",
        f"{m.annualized_volatility:.2%}",
        f"{m.max_drawdown:.2%}",
        f"{m.sharpe_ratio:.3f}",
        f"{context.hhi:.3f}",
        f"{context.low_volatility_weight:.2%}",
    ]

    # 逐题明细：题号、维度、选项文字、得分可追溯
    for item in q.detail:
        expected.append(norm(item.question_id + item.title))
        expected.append(norm(item.option_text))

    # 相关性矩阵
    for a in ASSET_CLASSES:
        for b in ASSET_CLASSES:
            expected.append(f"{float(context.evaluation.correlation.loc[a, b]):.3f}")

    # 风险贡献
    for _, item in context.evaluation.risk_contribution.table.iterrows():
        expected.append(f"{float(item['risk_share']):.2%}")
        expected.append(f"{float(item['risk_contribution']) * math.sqrt(12) * 100:.2f}")

    # 压力测试：情景 × 组合收益率、最大差异、金额明细
    for scenario_name in context.stress_comparison.index:
        for alias in context.stress_comparison.columns:
            expected.append(f"{float(context.stress_comparison.loc[scenario_name, alias]):.2%}")
    for scenario_name in context.stress_spread.index:
        expected.append(f"{float(context.stress_spread.loc[scenario_name]) * 100:.2f}")

    detail = context.detail_result
    for _, item in detail.table.iterrows():
        contribution = float(item["return_contribution"]) * 100
        expected.extend(
            [
                f"{float(item['pre_amount']):,.2f}",
                f"{float(item['post_amount']):,.2f}",
                f"{float(item['pnl_amount']):,.2f}",
                "0.00" if abs(contribution) < 1e-12 else f"{contribution:+.2f}",
            ]
        )
    expected.extend(
        [
            f"{detail.pre_amount:,.2f}",
            f"{detail.post_amount:,.2f}",
            f"{detail.pnl_amount:,.2f}",
            f"{detail.portfolio_return:.2%}",
        ]
    )

    for value in expected:
        assert norm(value) in text, f"报告文本中缺少期望数字/文本：{value!r}"


# ---------------------------------------------------------------------------
# 6. 无硬编码、换输入数字随之变化
# ---------------------------------------------------------------------------


def test_no_hardcoded_example_numbers_in_report_source():
    forbidden_literals = ("14.70", "23,000", "12,000", "477,000", "19.50", "6.909", "25.01", "0.594")
    for path in sorted(REPORTING_DIR.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        assert "simulated_allocation_level" not in source, path.name
        for literal in forbidden_literals:
            assert literal not in source, (path.name, literal)


def test_report_reflects_changed_inputs(returns_df, pdf_text):
    ctx2 = build_report_context(
        client=load_client("DEMO-0003"),
        answers=ALL_B,
        portfolio_name="成长示例",
        benchmark_name="平衡示例",
        detail_scenario_name="权益市场明显下跌",
        total_amount=300_000.0,
        risk_free_annual=0.03,
        returns_df=returns_df,
        generated_at=datetime(2026, 12, 19, 16, 5, 0),
    )
    text2 = norm(extract_text(pdf_report.build_report_bytes(ctx2)))
    m2 = ctx2.evaluation.metrics

    assert "DEMO-0003" in text2
    assert f"{m2.cumulative_return:.2%}" in text2
    assert f"{m2.annualized_return:.2%}" in text2
    assert f"{m2.max_drawdown:.2%}" in text2
    assert "3.00%/年" in text2
    assert "已偏离默认口径" in text2
    assert "¥300,000.00" in text2
    assert ctx2.total_amount == 300_000.0 and ctx2.manual_adjusted is True
    assert ctx2.default_total_amount == 1_000_000.0

    # 不同输入必须得到不同结果（防止把示例结果写死）
    ctx1_m = evaluate_portfolio(returns_df, model_portfolio("平衡示例")).metrics
    assert m2.cumulative_return != ctx1_m.cumulative_return
    assert norm(f"{m2.cumulative_return:.2%}") not in norm(pdf_text) or m2.cumulative_return != ctx1_m.cumulative_return


# ---------------------------------------------------------------------------
# 7. 冲突路径
# ---------------------------------------------------------------------------


def test_conflict_path_in_report(pdf_text):
    text = norm(pdf_text)
    assert "需要进一步核实" in text
    assert "判据代码：R1（与第2周页面规则一致）" in text
    assert "判据代码：W_MINUS_C（与第2周页面规则一致）" in text
    assert "需要进一步核实（判据：R1、W_MINUS_C）" in text
    # 冲突时不给配置结论
    assert "本报告不据此给出任何配置结论" in text


def test_clean_path_in_report(returns_df):
    ctx = build_report_context(
        client=load_client("DEMO-0002"),
        answers=ALL_D,
        portfolio_name="平衡示例",
        benchmark_name="防御示例",
        detail_scenario_name="温和回撤",
        total_amount=None,
        risk_free_annual=DEFAULT_RISK_FREE_ANNUAL,
        returns_df=returns_df,
        generated_at=GENERATED_AT,
    )
    text = norm(extract_text(pdf_report.build_report_bytes(ctx)))
    assert ctx.questionnaire.conflict_required is False
    assert "需要进一步核实" not in text
    assert "未触发冲突" in text
    assert "教学模拟·高风险倾向" in text


# ---------------------------------------------------------------------------
# 8. 固定文案、章节顺序、页脚
# ---------------------------------------------------------------------------


def test_fixed_texts_and_chapter_order(pdf_text):
    text = norm(pdf_text)
    for code in ("R1", "W_MINUS_C", "C_MINUS_W"):
        assert code in report_texts.CONFLICT_NOTICE_TEXTS

    # 章节标题按 0 → 9 顺序出现
    positions = []
    for number, title in report_texts.CHAPTER_TITLES:
        needle = norm(f"{number}. {title}")
        index = text.find(needle)
        assert index >= 0, f"缺少章节标题：{number}. {title}"
        positions.append(index)
    assert positions == sorted(positions)

    # S1 / S6 / S7 / S8 / S11 / ALIAS_NOTE
    assert norm(report_texts.S1_EDUCATIONAL_STATEMENT) in text
    assert text.count(norm(report_texts.S6_ISOLATION_STATEMENT)) >= 2
    assert norm(report_texts.S7_EXAMPLE_DISCLAIMER) in text
    assert norm(report_texts.S8_SUMMARY_LINE) in text
    assert norm(report_texts.S11_CALIBER_NOTE) in text
    assert norm(report_texts.ALIAS_NOTE) in text

    # S3 全文
    for paragraph in report_texts.S3_DISCLAIMER_PARAGRAPHS:
        assert norm(paragraph) in text

    # S4 六条关键开头
    for phrase in (
        "客户画像：演示口径",
        "风险问卷：教学模拟问卷",
        "模拟收益：四类资产年化收益",
        "组合指标：每月末按目标权重再平衡",
        "压力测试：单期加权冲击",
        "报告与页面使用同一套计算结果",
    ):
        assert norm(phrase) in text

    # S5 扩为 8 条：新增三条与配套阅读句
    for phrase in (
        "费用与摩擦",
        "模型与数据局限",
        "产品层面风险",
        "以上提示与第8章方法说明与局限配套阅读",
    ):
        assert norm(phrase) in text

    # 页脚
    assert norm(report_texts.FOOTER_LEFT) in text
    assert re.search(r"第\d+页/共\d+页", text)


def test_embedded_parameters_match_core(context, pdf_text, returns_df):
    text = norm(pdf_text)
    assert norm(f"seed={SELECTED_SEED}") in text
    assert norm(f"{len(returns_df)}个月") in text
    assert norm(f"{context.start_period}至{context.end_period}") in text
    assert "无风险利率2.00%几何折算为月度" in text
    assert "金额按报告基准金额V_0=¥450,000.00计算" in text
    # S5 第 4 条嵌入最大回撤数值
    assert norm(f"模拟期内最大回撤为{context.evaluation.metrics.max_drawdown:.2%}") in text
    # S5 第 1 条嵌入 seed
    assert norm(f"syntheticdata（seed={SELECTED_SEED}）") in text


# ---------------------------------------------------------------------------
# 9. 禁用词与中性代号
# ---------------------------------------------------------------------------


BANNED_WORDS = (
    "保证收益", "保本", "稳赚", "必赚", "零风险", "无风险套利", "一定能",
    "最佳配置", "最优组合", "推荐买入", "建议购买", "适合购买", "承诺收益", "稳赢",
    "荐股", "跟投", "带单", "目标价", "抄底", "逃顶",
    "稳健型", "平衡型", "进取型", "保守型", "激进型", "成长型",
    "档位", "封顶", "模拟配置参考", "配置参考档位",
    "防御示例", "平衡示例", "成长示例",
)


def test_banned_words_absent(pdf_text):
    text = norm(pdf_text)
    # 中性代号说明句按设计必须出现“防御/平衡/成长示例”（页面名称），检查其余文本时剔除该句
    body = text.replace(norm(report_texts.ALIAS_NOTE), "")
    assert norm(report_texts.ALIAS_NOTE) not in body

    for word in BANNED_WORDS:
        if word == "承诺收益":
            for match in re.finditer("承诺收益", body):
                assert body[match.start() - 1] == "不", "出现正向的“承诺收益”"
        else:
            assert word not in body, f"报告出现禁用词：{word}"


def test_neutral_aliases(pdf_text):
    alias_map = portfolio_alias_map()
    assert alias_map == {
        "示例组合 A": "防御示例",
        "示例组合 B": "平衡示例",
        "示例组合 C": "成长示例",
    }
    assert model_portfolio(alias_map["示例组合 A"]).equity == pytest.approx(0.10)
    assert model_portfolio(alias_map["示例组合 B"]).equity == pytest.approx(0.35)
    assert model_portfolio(alias_map["示例组合 C"]).equity == pytest.approx(0.55)

    text = norm(pdf_text)
    for alias in alias_map:
        assert norm(alias) in text
    body = text.replace(norm(report_texts.ALIAS_NOTE), "")
    for raw_name in ("防御示例", "平衡示例", "成长示例"):
        assert raw_name not in body


# ---------------------------------------------------------------------------
# 10. V_0 口径与边界
# ---------------------------------------------------------------------------


def test_v0_default_caliber(context, pdf_text):
    text = norm(pdf_text)
    assert context.total_amount == pytest.approx(450_000.0)
    assert context.default_total_amount == pytest.approx(450_000.0)
    assert context.manual_adjusted is False

    assert norm("报告基准金额 V_0 = ¥450,000.00") in text
    assert norm("默认口径 = 可投资金融资产 ¥500,000.00 − 应急备用金 ¥50,000.00 = ¥450,000.00") in text
    assert "应急备用金不纳入示例配置与压力测试金额" in text
    assert "权重与收益率不受影响" in text
    assert "已偏离默认口径" not in text


def test_v0_manual_adjustment(returns_df):
    ctx = build_report_context(
        client=load_client("DEMO-0001"),
        answers=DEMO_ANSWERS,
        portfolio_name="平衡示例",
        benchmark_name="防御示例",
        total_amount=500_000.0,
        returns_df=returns_df,
        generated_at=GENERATED_AT,
    )
    text = norm(extract_text(pdf_report.build_report_bytes(ctx)))
    assert ctx.manual_adjusted is True
    assert ctx.default_total_amount == pytest.approx(450_000.0)
    assert "当前V_0为手动调整值，已偏离默认口径¥450,000.00" in text
    assert "¥500,000.00" in text


def test_zero_default_v0_client(returns_df):
    ctx = build_report_context(
        client=load_client("DEMO-0008"),
        answers=DEMO_ANSWERS,
        portfolio_name="平衡示例",
        benchmark_name="防御示例",
        total_amount=None,
        returns_df=returns_df,
        generated_at=GENERATED_AT,
    )
    assert ctx.default_total_amount == 0.0
    assert ctx.total_amount == 0.0
    assert ctx.manual_adjusted is False

    text = norm(extract_text(pdf_report.build_report_bytes(ctx)))
    assert "¥0.00" in text
    assert norm("报告基准金额 V_0 = ¥0.00") in text
    # 金额全 0 但收益率照算
    assert f"{ctx.evaluation.metrics.cumulative_return:.2%}" in text
    assert f"{ctx.detail_result.portfolio_return:.2%}" in text
    assert f"{ctx.detail_result.pnl_amount:,.2f}" == "0.00"


def test_chapter3_cash_ratio_only(context, pdf_text):
    text = norm(pdf_text)
    assert f"{context.profile_metrics['cash_asset_ratio']:.2%}" in text
    assert "其他可投资金融资产" in text
    assert "其他可投资资产占比" not in text
