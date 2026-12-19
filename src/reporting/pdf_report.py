"""客户分析报告 PDF 生成（ReportLab）。

设计依据：第 5 周《报告设计稿》§1–§9（经审核修订）。
- 中文字体：优先注册 Windows 自带微软雅黑（msyh.ttc / msyhbd.ttc，subfontIndex=0），
  失败退回 simhei.ttf，再失败退回 ReportLab 内置 CID 字体 STSong-Light（source="cid"）；
  可用环境变量 REPORT_FONT_PATH / REPORT_FONT_BOLD_PATH 覆盖；
- 本模块只读 ReportContext 字段并用 f-string 格式化，不含任何指标公式或结果常量；
- 文件名：{client_id}_client_report_{YYYYMMDD_HHMMSS}.pdf；reports/ 不入库。
"""
from __future__ import annotations

import argparse
import math
import os
from dataclasses import replace
from datetime import datetime
from functools import partial
from io import BytesIO
from pathlib import Path
from typing import Any, Sequence

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.flowables import Flowable

from config.settings import DEMO_CLIENTS_PATH, REPORTS_DIR
from src.client.profile import parse_client
from src.client.questionnaire_config import SECTION_LABELS
from src.data.load_data import get_client_record, load_clients_csv
from src.data.synthetic_returns import ANNUAL_RETURNS, ANNUAL_VOLATILITIES
from src.portfolio.allocation import ASSET_CLASSES, ASSET_LABELS
from src.portfolio.metrics import PERIODS_PER_YEAR
from src.reporting.report_context import (
    DEMO_ANSWERS,
    ReportContext,
    build_report_context,
    portfolio_alias_map,
)
from src.reporting.report_texts import (
    ALIAS_NOTE,
    CHAPTER_TITLES,
    COVER_SUBTITLE,
    COVER_TITLE,
    FOOTER_LEFT,
    S1_EDUCATIONAL_STATEMENT,
    S3_DISCLAIMER_PARAGRAPHS,
    S6_ISOLATION_STATEMENT,
    S7_EXAMPLE_DISCLAIMER,
    S8_SUMMARY_LINE,
    S11_CALIBER_NOTE,
    amount_note,
    conflict_criterion_line,
    conflict_report_text,
    data_statement,
    method_limits,
    risk_notices,
    v0_note,
)

# ---------------------------------------------------------------------------
# 页面与配色
# ---------------------------------------------------------------------------

PAGE_SIZE = A4
LEFT_MARGIN = 18 * mm
RIGHT_MARGIN = 18 * mm
TOP_MARGIN = 17 * mm
BOTTOM_MARGIN = 20 * mm
CONTENT_WIDTH_MM = 174.0  # 210mm − 18mm × 2

NAVY = HexColor("#1F3A5F")
ACCENT = HexColor("#2E5C8A")
TEXT = HexColor("#1F2933")
MUTED = HexColor("#5B6775")
BORDER = HexColor("#B8C4D4")
LIGHT_BG = HexColor("#EEF2F7")
ROW_ALT = HexColor("#F7F9FC")
WARN_BG = HexColor("#FFF4E5")
WARN_BORDER = HexColor("#D98B1F")
ALERT_BG = HexColor("#FDECEC")
ALERT_BORDER = HexColor("#C0392B")

AUTHOR = "wealth-management-workbench（教学模拟演示）"

# ---------------------------------------------------------------------------
# 中文字体注册
# ---------------------------------------------------------------------------

FONT_FAMILY = "ReportCJK"
FONT_FAMILY_BOLD = "ReportCJK-Bold"
CID_FAMILY = "STSong-Light"

# (source, normal_path, bold_path)；路径可用环境变量 REPORT_FONT_PATH / REPORT_FONT_BOLD_PATH 覆盖
FONT_CANDIDATES: tuple[tuple[str, str, str | None], ...] = (
    ("msyh", "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyhbd.ttc"),
    ("simhei", "C:/Windows/Fonts/simhei.ttf", None),
)


def _env_font_candidate() -> tuple[str, str, str | None] | None:
    normal = os.environ.get("REPORT_FONT_PATH")
    if not normal:
        return None
    return ("env", normal, os.environ.get("REPORT_FONT_BOLD_PATH") or None)


def register_cjk_fonts() -> tuple[str, str]:
    """注册中文字体，返回 (family, source)。

    source 取值：msyh / simhei / env / cid。
    优先使用可嵌入的 TrueType 字体；全部不可用时退回 ReportLab 内置 CID 字体。
    """
    candidates: list[tuple[str, str, str | None]] = []
    env_candidate = _env_font_candidate()
    if env_candidate is not None:
        candidates.append(env_candidate)
    candidates.extend(FONT_CANDIDATES)

    for source, normal_path, bold_path in candidates:
        if not Path(normal_path).exists():
            continue
        try:
            pdfmetrics.registerFont(TTFont(FONT_FAMILY, normal_path, subfontIndex=0))
            bold_source = bold_path if bold_path and Path(bold_path).exists() else normal_path
            pdfmetrics.registerFont(TTFont(FONT_FAMILY_BOLD, bold_source, subfontIndex=0))
            registerFontFamily(
                FONT_FAMILY,
                normal=FONT_FAMILY,
                bold=FONT_FAMILY_BOLD,
                italic=FONT_FAMILY,
                boldItalic=FONT_FAMILY_BOLD,
            )
            return FONT_FAMILY, source
        except Exception:
            continue

    cid = UnicodeCIDFont(CID_FAMILY)
    pdfmetrics.registerFont(cid)
    registerFontFamily(
        CID_FAMILY,
        normal=CID_FAMILY,
        bold=CID_FAMILY,
        italic=CID_FAMILY,
        boldItalic=CID_FAMILY,
    )
    return CID_FAMILY, "cid"


# ---------------------------------------------------------------------------
# 格式化工具（只做显示格式化，不含指标计算）
# ---------------------------------------------------------------------------


def fmt_amount(value: float) -> str:
    return f"{value:,.2f}"


def fmt_pct(value: float | None) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "—"
    return f"{value:.2%}"


def fmt_ratio(value: float | None) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "—"
    return f"{value:.3f}"


def fmt_pp(value: float) -> str:
    return "0.00" if abs(value) < 1e-12 else f"{value:+.2f}"


def fmt_shock(value: float) -> str:
    return "0.0%" if abs(value) < 1e-12 else f"{value:+.1%}"


def fmt_annual_risk_contribution(risk_contribution: float) -> str:
    """年化风险贡献（百分点）：与第 3 周页面显示口径一致（月度风险贡献 × √12）。"""
    return f"{risk_contribution * math.sqrt(PERIODS_PER_YEAR) * 100:.2f}"


def _esc(text: Any) -> str:
    """转义 Paragraph 标记字符。"""
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ---------------------------------------------------------------------------
# 样式
# ---------------------------------------------------------------------------


class _StyleBook:
    def __init__(self, family: str) -> None:
        self.family = family
        self._cell_cache: dict[tuple[Any, ...], ParagraphStyle] = {}
        self.cover_title = ParagraphStyle(
            "cover_title", fontName=family, fontSize=24, leading=34,
            alignment=TA_CENTER, textColor=NAVY, wordWrap="CJK", spaceAfter=6,
        )
        self.cover_sub = ParagraphStyle(
            "cover_sub", fontName=family, fontSize=15, leading=24,
            alignment=TA_CENTER, textColor=ACCENT, wordWrap="CJK",
        )
        self.h1 = ParagraphStyle(
            "h1", fontName=family, fontSize=15, leading=22, textColor=NAVY,
            spaceBefore=12, spaceAfter=6, wordWrap="CJK",
        )
        self.h2 = ParagraphStyle(
            "h2", fontName=family, fontSize=11, leading=17, textColor=ACCENT,
            spaceBefore=8, spaceAfter=4, wordWrap="CJK",
        )
        self.body = ParagraphStyle(
            "body", fontName=family, fontSize=10, leading=16.5, textColor=TEXT,
            wordWrap="CJK", spaceAfter=4,
        )
        self.bullet = ParagraphStyle(
            "bullet", parent=self.body, fontSize=9.5, leading=15, leftIndent=12, spaceAfter=2,
        )
        self.numbered = ParagraphStyle(
            "numbered", parent=self.body, fontSize=9.5, leading=15,
            leftIndent=16, firstLineIndent=-16, spaceAfter=3,
        )
        self.note = ParagraphStyle(
            "note", fontName=family, fontSize=8.8, leading=14, textColor=TEXT, wordWrap="CJK",
        )
        self.small = ParagraphStyle(
            "small", fontName=family, fontSize=8.2, leading=12.5, textColor=MUTED,
            wordWrap="CJK", spaceBefore=3,
        )

    def cell(self, align: str = "LEFT", bold: bool = False, color: Any = TEXT, size: float = 8.5) -> ParagraphStyle:
        key = (align, bold, color, size)
        if key not in self._cell_cache:
            self._cell_cache[key] = ParagraphStyle(
                f"cell_{len(self._cell_cache)}",
                fontName=self.family,
                fontSize=size,
                leading=size + 3.6,
                textColor=color,
                alignment={"LEFT": TA_LEFT, "RIGHT": TA_RIGHT, "CENTER": TA_CENTER}[align],
                wordWrap="CJK",
            )
        return self._cell_cache[key]


# ---------------------------------------------------------------------------
# 版式构件
# ---------------------------------------------------------------------------


def _chapter_heading(styles: _StyleBook, number: str, title: str) -> Paragraph:
    return Paragraph(_esc(f"{number}. {title}"), styles.h1)


def _info_table(
    styles: _StyleBook,
    rows: Sequence[tuple[str, str]],
    widths: tuple[float, float] = (52.0, 122.0),
) -> Table:
    data = [
        [Paragraph(_esc(label), styles.cell(bold=True)), Paragraph(_esc(value), styles.cell())]
        for label, value in rows
    ]
    table = Table(data, colWidths=[width * mm for width in widths])
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def _table(
    styles: _StyleBook,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    widths_mm: Sequence[float],
    aligns: Sequence[str] | None = None,
    size: float = 8.5,
    total_row: bool = False,
) -> Table:
    aligns = list(aligns) if aligns is not None else ["LEFT"] * len(headers)
    data: list[list[Paragraph]] = [
        [
            Paragraph(_esc(header), styles.cell(align="CENTER", bold=True, color=colors.white, size=size))
            for header in headers
        ]
    ]
    for row_index, row in enumerate(rows):
        is_total = total_row and row_index == len(rows) - 1
        data.append(
            [
                Paragraph(_esc(value), styles.cell(align=aligns[col], bold=is_total, size=size))
                for col, value in enumerate(row)
            ]
        )

    table = Table(data, colWidths=[width * mm for width in widths_mm], repeatRows=1)
    commands: list[tuple[Any, ...]] = [
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]
    for index in range(1, len(data)):
        if total_row and index == len(data) - 1:
            commands.append(("BACKGROUND", (0, index), (-1, index), LIGHT_BG))
        elif index % 2 == 0:
            commands.append(("BACKGROUND", (0, index), (-1, index), ROW_ALT))
    table.setStyle(TableStyle(commands))
    return table


def _note_box(
    text: str,
    styles: _StyleBook,
    bg: Any = WARN_BG,
    border: Any = WARN_BORDER,
    bold: bool = False,
    center: bool = False,
) -> Table:
    style = ParagraphStyle(
        f"note_box_{id(text)}_{bold}_{center}",
        parent=styles.note,
        fontName=styles.family,
        textColor=TEXT,
        alignment=TA_CENTER if center else TA_LEFT,
    )
    content = f"<b>{_esc(text)}</b>" if bold else _esc(text)
    table = Table([[Paragraph(content, style)]], colWidths=[CONTENT_WIDTH_MM * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), bg),
                ("BOX", (0, 0), (-1, -1), 0.6, border),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return table


def _bullets(items: Sequence[str], styles: _StyleBook) -> list[Paragraph]:
    return [Paragraph(_esc(f"• {item}"), styles.bullet) for item in items]


def _numbered(items: Sequence[str], styles: _StyleBook) -> list[Paragraph]:
    return [Paragraph(_esc(f"{i}. {item}"), styles.numbered) for i, item in enumerate(items, start=1)]


# ---------------------------------------------------------------------------
# 页脚（两遍式：第二遍回填总页数）
# ---------------------------------------------------------------------------


class _NumberedCanvas(canvas.Canvas):
    def __init__(self, *args: Any, footer_font: str = "Helvetica", **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, Any]] = []
        self._footer_font = footer_font

    def showPage(self) -> None:  # noqa: N802 (reportlab 接口名)
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        page_count = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(page_count)
            super().showPage()
        super().save()

    def _draw_footer(self, page_count: int) -> None:
        width, _ = self._pagesize
        self.saveState()
        self.setStrokeColor(BORDER)
        self.setLineWidth(0.4)
        self.line(LEFT_MARGIN, 13.5 * mm, width - RIGHT_MARGIN, 13.5 * mm)
        self.setFont(self._footer_font, 7.5)
        self.setFillColor(MUTED)
        self.drawString(LEFT_MARGIN, 10 * mm, FOOTER_LEFT)
        self.drawRightString(
            width - RIGHT_MARGIN,
            10 * mm,
            f"第 {self._pageNumber} 页 / 共 {page_count} 页",
        )
        self.restoreState()


# ---------------------------------------------------------------------------
# 各章节
# ---------------------------------------------------------------------------


def _cover(ctx: ReportContext, styles: _StyleBook) -> list[Flowable]:
    story: list[Flowable] = [Spacer(1, 20 * mm)]
    story.append(Paragraph(_esc(COVER_TITLE), styles.cover_title))
    story.append(Paragraph(_esc(COVER_SUBTITLE), styles.cover_sub))
    story.append(Spacer(1, 4 * mm))
    story.append(HRFlowable(width="100%", thickness=1.0, color=ACCENT, spaceBefore=2, spaceAfter=10))

    report_id = f"RPT-{ctx.client.client_id}-{ctx.generated_at:%Y%m%d-%H%M%S}"
    rows = [
        ("报告编号", report_id),
        ("客户编号", ctx.client.client_id),
        ("生成时间", ctx.generated_at.strftime("%Y-%m-%d %H:%M:%S")),
        ("数据性质", "虚构客户 + 模拟月度收益（synthetic data）"),
        ("报告基准金额 V_0", f"¥{fmt_amount(ctx.total_amount)}"),
        ("无风险利率", f"{ctx.risk_free_annual:.2%}/年"),
    ]
    story.append(_info_table(styles, rows, widths=(44.0, 130.0)))
    story.append(Spacer(1, 10 * mm))
    story.append(_note_box(S1_EDUCATIONAL_STATEMENT, styles, bg=ALERT_BG, border=ALERT_BORDER))
    story.append(Spacer(1, 4 * mm))
    story.append(
        _note_box(
            data_statement(ctx.seed, ctx.n_months, ctx.start_period, ctx.end_period),
            styles,
            bg=LIGHT_BG,
            border=BORDER,
        )
    )
    story.append(PageBreak())
    return story


def _chapter_summary(ctx: ReportContext, styles: _StyleBook) -> list[Flowable]:
    m = ctx.evaluation.metrics
    q = ctx.questionnaire
    if q.conflict_required:
        codes = "、".join(notice.code for notice in q.conflict_notices)
        conflict_value = f"需要进一步核实（判据：{codes}）"
    else:
        conflict_value = "未触发冲突"

    rows = [
        ("客户编号", ctx.client.client_id),
        ("年龄区间 / 投资目标", f"{ctx.client.age_group} / {ctx.client.investment_goal}"),
        ("教学模拟风险倾向示意分组", q.display_name),
        ("报告示例组合", ctx.portfolio_alias),
        ("报告基准金额 V_0", f"¥{fmt_amount(ctx.total_amount)}"),
        ("模拟期内累计收益率", fmt_pct(m.cumulative_return)),
        ("年化收益率", fmt_pct(m.annualized_return)),
        ("年化波动率", fmt_pct(m.annualized_volatility)),
        ("最大回撤", fmt_pct(m.max_drawdown)),
        ("Sharpe Ratio", fmt_ratio(m.sharpe_ratio)),
        ("最差压力情景", f"{ctx.worst_scenario_name}（{fmt_pct(ctx.worst_scenario_return)}）"),
        ("冲突核实结论", conflict_value),
        ("复核提示", f"{len(q.review_notices)} 条"),
    ]
    return [
        KeepTogether(
            [
                _chapter_heading(styles, "0", "报告摘要"),
                Paragraph(
                    _esc("本章为一页速览；全部数字与后续章节、页面使用同一套核心函数与同一组输入的计算结果。"),
                    styles.body,
                ),
                _info_table(styles, rows),
                Spacer(1, 5 * mm),
                _note_box(S8_SUMMARY_LINE, styles, bg=WARN_BG, border=WARN_BORDER, bold=True, center=True),
            ]
        )
    ]


def _chapter_profile(ctx: ReportContext, styles: _StyleBook) -> list[Flowable]:
    c = ctx.client
    metrics = ctx.profile_metrics
    coverage = metrics["emergency_fund_coverage_months"]
    cash_ratio = metrics["cash_asset_ratio"]

    basic_rows = [
        ("客户编号", c.client_id),
        ("年龄区间", c.age_group),
        ("投资期限", c.investment_horizon),
        ("流动性需求", c.liquidity_need),
        ("投资目标", c.investment_goal),
        ("投资经验", c.investment_experience),
        ("税后月收入（元）", fmt_amount(c.monthly_income)),
        ("每月必要支出（元）", fmt_amount(c.monthly_expenses)),
        ("可投资金融资产（元）", fmt_amount(c.investable_assets)),
        ("应急备用金（元）", fmt_amount(c.emergency_fund)),
        ("总负债（元）", fmt_amount(c.total_liabilities)),
    ]
    metric_rows = [
        ("月度结余（元）", fmt_amount(metrics["monthly_surplus"])),
        ("应急资金覆盖月数", "—" if coverage is None else f"{coverage:.1f} 个月"),
        ("现金类资产占比", "—" if cash_ratio is None else fmt_pct(cash_ratio)),
        ("金融净资产（元）", fmt_amount(metrics["net_financial_assets"])),
    ]

    story: list[Flowable] = [
        _chapter_heading(styles, "1", "客户画像"),
        KeepTogether([Paragraph(_esc("1.1 基本信息"), styles.h2), _info_table(styles, basic_rows)]),
        KeepTogether(
            [
                Paragraph(_esc("1.2 画像指标（核心函数 profile_metrics 返回值）"), styles.h2),
                _info_table(styles, metric_rows),
                Paragraph(
                    _esc(
                        "口径假设：应急备用金视为可投资金融资产中的现金类部分；"
                        "若客户实际将备用金单独存放，现金类占比会不同。"
                    ),
                    styles.small,
                ),
            ]
        ),
        KeepTogether(
            [
                Paragraph(_esc("1.3 画像预警（核心函数 profile_warnings 返回值）"), styles.h2),
                *(
                    _bullets(ctx.profile_warnings, styles)
                    if ctx.profile_warnings
                    else [Paragraph(_esc("未触发画像预警。"), styles.body)]
                ),
            ]
        ),
    ]
    return story


def _chapter_questionnaire(ctx: ReportContext, styles: _StyleBook) -> list[Flowable]:
    q = ctx.questionnaire
    overview = [
        ("风险倾向示意分组", q.display_name),
        ("意愿分", f"{q.willingness_score} / 16（{q.willingness_label}）"),
        ("约束分", f"{q.constraint_score} / 16（{q.constraint_label}）"),
        ("冲突判定", "需要进一步核实" if q.conflict_required else "未触发冲突"),
        ("复核提示", f"{len(q.review_notices)} 条"),
    ]

    story: list[Flowable] = [
        KeepTogether(
            [
                _chapter_heading(styles, "2", "风险测评结果（教学模拟问卷）"),
                _note_box(S1_EDUCATIONAL_STATEMENT, styles, bg=LIGHT_BG, border=BORDER),
                Spacer(1, 2 * mm),
                Paragraph(_esc("2.1 结果概览"), styles.h2),
                _info_table(styles, overview),
            ]
        ),
        Paragraph(_esc("2.2 冲突与复核提示"), styles.h2),
    ]

    if q.conflict_notices:
        for notice in q.conflict_notices:
            story.append(
                Paragraph(
                    _esc(
                        f"【需要进一步核实】{conflict_report_text(notice.code)} "
                        f"{conflict_criterion_line(notice.code)}"
                    ),
                    styles.body,
                )
            )
    else:
        story.append(Paragraph(_esc("未触发冲突核实规则。"), styles.body))

    if q.review_notices:
        story.append(Paragraph(_esc("复核提示（建议复核，不改变分组）："), styles.body))
        story.extend(_bullets([f"【{n.code}】{n.message}" for n in q.review_notices], styles))
    else:
        story.append(Paragraph(_esc("未触发一致性复核提示。"), styles.body))

    story.append(Paragraph(_esc("2.3 逐题明细（逐题可追溯）"), styles.h2))
    detail_rows = [
        [
            item.question_id,
            item.title,
            SECTION_LABELS[item.section],
            item.option_label,
            item.option_text,
            str(item.score),
            "是" if item.scored else "否",
        ]
        for item in q.detail
    ]
    story.append(
        _table(
            styles,
            ["题号", "维度", "计分归属", "所选", "选项文字", "得分", "计入总分"],
            detail_rows,
            [10, 34, 30, 9, 64, 9, 18],
            aligns=["CENTER", "LEFT", "LEFT", "CENTER", "LEFT", "CENTER", "CENTER"],
            size=8.0,
        )
    )
    story.append(
        Paragraph(
            _esc(
                "计分规则简述：意愿分 = Q1–Q4 相加（4–16 分）；约束分 = Q6、Q7、Q9、Q10 相加（4–16 分）；"
                "Q5 为一致性锚点、Q8 为行为准备度，均不计分；风险倾向分组只看意愿分。"
                "冲突判定：硬规则 R1（Q6=A 且 Q9∈{A,B}）或意愿分组与约束分组相差 2 组及以上，"
                "任一命中即触发冲突核实提示。"
            ),
            styles.small,
        )
    )
    story.append(Spacer(1, 3 * mm))
    story.append(_note_box(S6_ISOLATION_STATEMENT, styles, bg=WARN_BG, border=WARN_BORDER))
    return story


def _chapter_assets(ctx: ReportContext, styles: _StyleBook) -> list[Flowable]:
    c = ctx.client
    metrics = ctx.profile_metrics
    structure = metrics["asset_structure"]
    cash_ratio = metrics["cash_asset_ratio"]

    rows = [
        [
            "应急备用金（现金类）",
            fmt_amount(c.emergency_fund),
            "画像输入字段；演示口径下视为可投资金融资产中的现金类部分",
        ],
        [
            "其他可投资金融资产",
            fmt_amount(structure["other_investable"]),
            "核心函数 asset_structure 返回值（可投资金融资产 − 应急备用金）",
        ],
        [
            "可投资金融资产合计",
            fmt_amount(c.investable_assets),
            "画像输入字段；= 上述两项之和",
        ],
        ["总负债", fmt_amount(c.total_liabilities), "画像输入字段"],
        [
            "金融净资产",
            fmt_amount(metrics["net_financial_assets"]),
            "核心函数 net_financial_assets 返回值（可投资金融资产 − 总负债）",
        ],
    ]
    ratio_text = "—" if cash_ratio is None else fmt_pct(cash_ratio)
    return [
        KeepTogether(
            [
                _chapter_heading(styles, "3", "当前资产结构"),
                Paragraph(
                    _esc("以下金额取自客户画像输入字段与核心函数返回值，报告层不做额外除法或减法。"),
                    styles.body,
                ),
                _table(
                    styles,
                    ["项目", "金额（元）", "口径来源"],
                    rows,
                    [46, 34, 94],
                    aligns=["LEFT", "RIGHT", "LEFT"],
                ),
                Spacer(1, 2 * mm),
                Paragraph(
                    _esc(f"现金类资产占比（核心函数 cash_asset_ratio 返回值）：{ratio_text}"),
                    styles.body,
                ),
            ]
        )
    ]


def _chapter_allocation(ctx: ReportContext, styles: _StyleBook) -> list[Flowable]:
    amounts = ctx.allocation_amounts
    diffs = ctx.weight_differences
    weights = ctx.portfolio_weights.as_dict()

    rows: list[list[str]] = []
    for asset in ASSET_CLASSES:
        diff = diffs[asset]
        rows.append(
            [
                ASSET_LABELS[asset],
                f"{weights[asset]:.1%}",
                fmt_amount(amounts[asset]),
                "0.0" if abs(diff) < 1e-12 else f"{diff * 100:+.1f}",
            ]
        )
    rows.append(["合计", "100.0%", fmt_amount(ctx.total_amount), "—"])

    return [
        KeepTogether(
            [
                _chapter_heading(styles, "4", "示例资产配置（教学示例）"),
                _note_box(S6_ISOLATION_STATEMENT, styles, bg=WARN_BG, border=WARN_BORDER),
                Spacer(1, 2 * mm),
                Paragraph(_esc(S7_EXAMPLE_DISCLAIMER), styles.body),
                Paragraph(
                    _esc(f"4.1 {ctx.portfolio_alias} 权重与金额（对比基准：{ctx.benchmark_alias}）"),
                    styles.h2,
                ),
                _table(
                    styles,
                    ["资产类别", "权重", "金额（元）", "相对基准差异（百分点）"],
                    rows,
                    [54, 28, 46, 46],
                    aligns=["LEFT", "RIGHT", "RIGHT", "RIGHT"],
                    total_row=True,
                ),
                Paragraph(_esc(amount_note(ctx.total_amount)), styles.small),
            ]
        ),
        Spacer(1, 2 * mm),
        Paragraph(
            _esc(
                f"低波动资产占比（现金及货币类 + 固收类）：{fmt_pct(ctx.low_volatility_weight)}；"
                f"集中度 HHI：{ctx.hhi:.3f}。"
            ),
            styles.body,
        ),
        Paragraph(_esc(ALIAS_NOTE), styles.small),
        Paragraph(
            _esc(
                v0_note(
                    ctx.total_amount,
                    ctx.client.investable_assets,
                    ctx.client.emergency_fund,
                    ctx.default_total_amount,
                    ctx.manual_adjusted,
                )
            ),
            styles.small,
        ),
    ]


def _chapter_metrics(ctx: ReportContext, styles: _StyleBook) -> list[Flowable]:
    m = ctx.evaluation.metrics
    metric_rows = [
        ["累计收益率", fmt_pct(m.cumulative_return), "Π(1 + 月度收益) − 1，观察期累计"],
        ["年化收益率", fmt_pct(m.annualized_return), "几何年化：(1 + 累计收益)^(12 / N) − 1"],
        ["年化波动率", fmt_pct(m.annualized_volatility), "月度样本标准差（ddof=1）× √12"],
        ["最大回撤", fmt_pct(m.max_drawdown), "含期初 1.00：min(NAV / 历史峰值 − 1)，≤ 0"],
        [
            "Sharpe Ratio",
            fmt_ratio(m.sharpe_ratio),
            f"月度超额收益均值 ÷ 标准差（ddof=1）× √12；无风险利率 {ctx.risk_free_annual:.2%}/年 折算为月度",
        ],
        ["HHI 集中度", f"{ctx.hhi:.3f}", "Σ 权重²，只反映权重集中程度，不等于风险水平"],
        ["现金及低波动资产占比", fmt_pct(ctx.low_volatility_weight), "现金及货币类权重 + 固收类权重"],
    ]

    comparison_rows: list[list[str]] = []
    for alias in portfolio_alias_map():
        evaluation = ctx.model_evaluations[alias]
        em = evaluation.metrics
        label = alias + ("（报告组合）" if alias == ctx.portfolio_alias else "")
        comparison_rows.append(
            [
                label,
                fmt_pct(em.cumulative_return),
                fmt_pct(em.annualized_return),
                fmt_pct(em.annualized_volatility),
                fmt_pct(em.max_drawdown),
                fmt_ratio(em.sharpe_ratio),
                f"{ctx.model_hhi[alias]:.3f}",
            ]
        )

    correlation = ctx.evaluation.correlation
    corr_headers = ["资产类别"] + [ASSET_LABELS[asset] for asset in ASSET_CLASSES]
    corr_rows = [
        [ASSET_LABELS[a]] + [f"{float(correlation.loc[a, b]):.3f}" for b in ASSET_CLASSES]
        for a in ASSET_CLASSES
    ]

    risk_rows: list[list[str]] = []
    for _, item in ctx.evaluation.risk_contribution.table.iterrows():
        share = item["risk_share"]
        undefined = bool(pd.isna(share))
        risk_rows.append(
            [
                ASSET_LABELS[item["asset"]],
                f"{float(item['weight']):.1%}",
                "—" if undefined else fmt_pct(float(share)),
                "—" if undefined else fmt_annual_risk_contribution(float(item["risk_contribution"])),
            ]
        )

    return [
        KeepTogether(
            [
                _chapter_heading(styles, "5", "组合风险收益指标（模拟结果）"),
                Paragraph(
                    _esc(
                        f"5.1 {ctx.portfolio_alias} 指标（模拟期 {ctx.start_period} 至 {ctx.end_period}，"
                        f"共 {ctx.n_months} 个月，无风险利率 {ctx.risk_free_annual:.2%}/年）"
                    ),
                    styles.h2,
                ),
                _table(styles, ["指标", "数值", "口径"], metric_rows, [44, 30, 100], aligns=["LEFT", "RIGHT", "LEFT"]),
            ]
        ),
        KeepTogether(
            [
                Paragraph(_esc("5.2 三套示例组合指标对比"), styles.h2),
                _table(
                    styles,
                    ["组合", "累计收益率", "年化收益率", "年化波动率", "最大回撤", "Sharpe Ratio", "HHI 集中度"],
                    comparison_rows,
                    [40, 23, 23, 23, 21, 26, 18],
                    aligns=["LEFT", "RIGHT", "RIGHT", "RIGHT", "RIGHT", "RIGHT", "RIGHT"],
                    size=8.0,
                ),
                Paragraph(
                    _esc(f"同一段模拟收益、同一无风险利率（{ctx.risk_free_annual:.2%}/年）；Sharpe 的无风险利率、收益频率与年化口径保持一致。"),
                    styles.small,
                ),
            ]
        ),
        KeepTogether(
            [
                Paragraph(_esc(f"5.3 相关性矩阵（{ctx.n_months} 个月 Pearson，不年化）"), styles.h2),
                _table(
                    styles,
                    corr_headers,
                    corr_rows,
                    [46, 32, 32, 32, 32],
                    aligns=["LEFT", "RIGHT", "RIGHT", "RIGHT", "RIGHT"],
                ),
            ]
        ),
        KeepTogether(
            [
                Paragraph(_esc("5.4 资产风险贡献（基于月度样本协方差矩阵，ddof=1）"), styles.h2),
                _table(
                    styles,
                    ["资产类别", "权重", "风险贡献占比", "年化风险贡献（百分点）"],
                    risk_rows,
                    [54, 30, 44, 46],
                    aligns=["LEFT", "RIGHT", "RIGHT", "RIGHT"],
                ),
                Paragraph(
                    _esc("风险贡献占比合计 100%；年化风险贡献合计等于组合年化波动率；仅使用二阶矩（协方差），不含尾部风险。"),
                    styles.small,
                ),
            ]
        ),
    ]


def _chapter_stress(ctx: ReportContext, styles: _StyleBook) -> list[Flowable]:
    comparison = ctx.stress_comparison
    spread = ctx.stress_spread
    aliases = list(comparison.columns)

    comparison_rows: list[list[str]] = []
    for scenario_name in comparison.index:
        row = [str(scenario_name)]
        for alias in aliases:
            row.append(fmt_pct(float(comparison.loc[scenario_name, alias])))
        row.append(f"{float(spread.loc[scenario_name]) * 100:.2f}")
        comparison_rows.append(row)

    amount_rows: list[list[str]] = []
    for scenario in ctx.scenarios:
        result = ctx.stress_results[(scenario.name, ctx.portfolio_alias)]
        amount_rows.append(
            [
                scenario.name,
                fmt_amount(result.pre_amount),
                fmt_amount(result.post_amount),
                fmt_amount(result.pnl_amount),
                fmt_pct(result.portfolio_return),
            ]
        )

    detail = ctx.detail_result
    detail_rows: list[list[str]] = []
    for _, item in detail.table.iterrows():
        detail_rows.append(
            [
                ASSET_LABELS[item["asset"]],
                f"{float(item['weight']):.1%}",
                fmt_shock(float(item["shock"])),
                fmt_amount(float(item["pre_amount"])),
                fmt_amount(float(item["post_amount"])),
                fmt_amount(float(item["pnl_amount"])),
                fmt_pp(float(item["return_contribution"]) * 100.0),
            ]
        )
    detail_rows.append(
        [
            "合计",
            "100.0%",
            "—",
            fmt_amount(detail.pre_amount),
            fmt_amount(detail.post_amount),
            fmt_amount(detail.pnl_amount),
            fmt_pp(detail.portfolio_return * 100.0),
        ]
    )

    warnings: list[str] = []
    for result in ctx.stress_results.values():
        for message in result.warnings:
            if message not in warnings:
                warnings.append(message)

    story: list[Flowable] = [
        KeepTogether(
            [
                _chapter_heading(styles, "6", "情景压力测试（模拟结果）"),
                Paragraph(_esc("6.1 三情景 × 三组合情景收益率对比"), styles.h2),
                _table(
                    styles,
                    ["情景"] + aliases + ["最大差异（百分点）"],
                    comparison_rows,
                    [44, 30, 30, 30, 40],
                    aligns=["LEFT", "RIGHT", "RIGHT", "RIGHT", "RIGHT"],
                ),
                Paragraph(_esc(amount_note(ctx.total_amount)), styles.small),
            ]
        ),
        KeepTogether(
            [
                Paragraph(_esc(f"6.2 {ctx.portfolio_alias} 三情景金额汇总"), styles.h2),
                _table(
                    styles,
                    ["情景", "冲击前金额（元）", "冲击后金额（元）", "损益金额（元）", "情景收益率"],
                    amount_rows,
                    [46, 32, 32, 32, 32],
                    aligns=["LEFT", "RIGHT", "RIGHT", "RIGHT", "RIGHT"],
                ),
            ]
        ),
        KeepTogether(
            [
                Paragraph(_esc(f"6.3 主情景逐资产明细：{ctx.detail_scenario_name} × {ctx.portfolio_alias}"), styles.h2),
                _table(
                    styles,
                    ["资产类别", "权重", "假设冲击", "冲击前金额（元）", "冲击后金额（元）", "损益金额（元）", "收益率贡献（百分点）"],
                    detail_rows,
                    [32, 14, 18, 27, 27, 27, 29],
                    aligns=["LEFT", "RIGHT", "RIGHT", "RIGHT", "RIGHT", "RIGHT", "RIGHT"],
                    size=8.0,
                    total_row=True,
                ),
            ]
        ),
        KeepTogether(
            [
                Paragraph(_esc("6.4 极端值警告"), styles.h2),
                *(
                    _bullets(warnings, styles)
                    if warnings
                    else [Paragraph(_esc("未触发极端值警告。"), styles.body)]
                ),
                Paragraph(_esc(S11_CALIBER_NOTE), styles.body),
            ]
        ),
    ]
    return story


def _chapter_risks(ctx: ReportContext, styles: _StyleBook) -> list[Flowable]:
    q = ctx.questionnaire
    m = ctx.evaluation.metrics
    codes = "、".join(notice.code for notice in q.conflict_notices)

    story: list[Flowable] = [
        KeepTogether(
            [
                _chapter_heading(styles, "7", "关键风险提示"),
                Paragraph(_esc("7.1 本次分析触发的动态提示"), styles.h2),
                *(
                    [
                        Paragraph(
                            _esc(
                                f"问卷结果与客观约束存在冲突（判据：{codes}），需要进一步核实；"
                                "本报告不据此给出任何配置结论。"
                            ),
                            styles.body,
                        )
                    ]
                    if q.conflict_required
                    else [Paragraph(_esc("问卷未触发冲突核实规则。"), styles.body)]
                ),
                Paragraph(_esc(f"复核提示：{len(q.review_notices)} 条（详见第 2 章）。"), styles.body),
                *(
                    [
                        Paragraph(_esc("画像预警（来自第 1 章核心函数 profile_warnings）："), styles.body),
                        *_bullets(ctx.profile_warnings, styles),
                    ]
                    if ctx.profile_warnings
                    else [Paragraph(_esc("画像未触发预警。"), styles.body)]
                ),
                Paragraph(
                    _esc(
                        f"组合层面：模拟期内最大回撤为 {fmt_pct(m.max_drawdown)}，未来可能出现更大回撤；"
                        f"最差压力情景为“{ctx.worst_scenario_name}”，{ctx.portfolio_alias} 情景收益率为 "
                        f"{fmt_pct(ctx.worst_scenario_return)}。"
                    ),
                    styles.body,
                ),
            ]
        ),
    ]
    story.append(Paragraph(_esc("7.2 通用风险提示"), styles.h2))
    story.extend(_numbered(risk_notices(ctx.seed, m.max_drawdown), styles))
    story.append(Paragraph(_esc("以上提示与第 8 章方法说明与局限配套阅读。"), styles.small))
    return story


def _chapter_method(ctx: ReportContext, styles: _StyleBook) -> list[Flowable]:
    limits = method_limits(
        ctx.seed,
        ctx.n_months,
        ctx.start_period,
        ctx.end_period,
        ctx.risk_free_annual,
        ctx.total_amount,
    )
    rows = [
        [ASSET_LABELS[asset], fmt_pct(ANNUAL_RETURNS[asset]), fmt_pct(ANNUAL_VOLATILITIES[asset])]
        for asset in ASSET_CLASSES
    ]
    return [
        KeepTogether(
            [
                _chapter_heading(styles, "8", "方法说明与局限"),
                Paragraph(_esc("8.1 方法限制（6 条）"), styles.h2),
                *_numbered(limits, styles),
            ]
        ),
        KeepTogether(
            [
                Paragraph(_esc("8.2 模拟收益假设参数（人为设定，不是市场预测）"), styles.h2),
                _table(
                    styles,
                    ["资产类别", "假设年化收益率", "假设年化波动率"],
                    rows,
                    [70, 52, 52],
                    aligns=["LEFT", "RIGHT", "RIGHT"],
                ),
                Paragraph(
                    _esc("以上为生成模拟月度收益所用的人为假设参数；生成方法、seed 筛选门槛与实测偏差披露见 docs/METHODOLOGY.md §2。"),
                    styles.small,
                ),
            ]
        ),
    ]


def _chapter_disclaimer(ctx: ReportContext, styles: _StyleBook) -> list[Flowable]:
    story: list[Flowable] = [_chapter_heading(styles, "9", "免责声明")]
    for paragraph in S3_DISCLAIMER_PARAGRAPHS:
        story.append(Paragraph(_esc(paragraph), styles.body))
    story.append(Paragraph(_esc("数据声明"), styles.h2))
    story.append(
        Paragraph(
            _esc(data_statement(ctx.seed, ctx.n_months, ctx.start_period, ctx.end_period)),
            styles.body,
        )
    )
    return [KeepTogether(story)]


def _build_story(ctx: ReportContext, styles: _StyleBook) -> list[Flowable]:
    story: list[Flowable] = []
    story.extend(_cover(ctx, styles))
    story.extend(_chapter_summary(ctx, styles))
    story.extend(_chapter_profile(ctx, styles))
    story.extend(_chapter_questionnaire(ctx, styles))
    story.extend(_chapter_assets(ctx, styles))
    story.extend(_chapter_allocation(ctx, styles))
    story.extend(_chapter_metrics(ctx, styles))
    story.extend(_chapter_stress(ctx, styles))
    story.extend(_chapter_risks(ctx, styles))
    story.extend(_chapter_method(ctx, styles))
    story.extend(_chapter_disclaimer(ctx, styles))
    return story


# ---------------------------------------------------------------------------
# 对外入口
# ---------------------------------------------------------------------------


def report_filename(client_id: str, generated_at: datetime) -> str:
    """报告文件名：{client_id}_client_report_{YYYYMMDD_HHMMSS}.pdf。"""
    return f"{client_id}_client_report_{generated_at:%Y%m%d_%H%M%S}.pdf"


def build_report_bytes(context: ReportContext) -> bytes:
    """按 ReportContext 生成 PDF 字节（纯内存，不写文件）。"""
    if not isinstance(context, ReportContext):
        raise ValueError("context 必须为 ReportContext")
    family, _source = register_cjk_fonts()
    styles = _StyleBook(family)
    story = _build_story(context, styles)

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=PAGE_SIZE,
        leftMargin=LEFT_MARGIN,
        rightMargin=RIGHT_MARGIN,
        topMargin=TOP_MARGIN,
        bottomMargin=BOTTOM_MARGIN,
        title=f"{COVER_SUBTITLE} - {context.client.client_id}",
        author=AUTHOR,
        subject=COVER_SUBTITLE,
    )
    document.build(story, canvasmaker=partial(_NumberedCanvas, footer_font=family))
    return buffer.getvalue()


def write_report(
    context: ReportContext,
    output_dir: str | Path = REPORTS_DIR,
    generated_at: datetime | None = None,
) -> Path:
    """把报告写入 output_dir（默认 reports/），返回文件路径。"""
    if not isinstance(context, ReportContext):
        raise ValueError("context 必须为 ReportContext")
    if generated_at is not None:
        context = replace(context, generated_at=generated_at)
    data = build_report_bytes(context)
    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / report_filename(context.client.client_id, context.generated_at)
    path.write_bytes(data)
    return path


# ---------------------------------------------------------------------------
# 命令行入口：python -m src.reporting.pdf_report --demo
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="生成教学模拟客户分析报告（PDF）")
    parser.add_argument("--demo", action="store_true", help="用 DEMO-0001 与示例作答生成演示报告（默认行为）")
    parser.add_argument("--client", type=str, default="DEMO-0001", help="客户编号（demo_clients.csv 中）")
    parser.add_argument("--out-dir", type=Path, default=REPORTS_DIR, help="输出目录（默认 reports/）")
    args = parser.parse_args(argv)

    clients_df = load_clients_csv(DEMO_CLIENTS_PATH)
    client = parse_client(get_client_record(clients_df, args.client))
    context = build_report_context(client, DEMO_ANSWERS, detail_scenario_name="多资产同时承压")
    path = write_report(context, output_dir=args.out_dir)
    family, source = register_cjk_fonts()
    print(f"font: {family} (source={source})")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
