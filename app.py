"""Streamlit 入口：智能财富管理与资产配置系统（首页）。

项目介绍、分析流程导航与当前进度；本文件不含任何业务计算，
业务计算分别在各 src/ 模块中实现，页面在 pages/ 目录中。
"""
import streamlit as st

from config.settings import APP_SUBTITLE, APP_TITLE, DISCLAIMER, VERSION

st.set_page_config(page_title=APP_TITLE, layout="wide")

st.title(APP_TITLE)
st.caption(f"{APP_SUBTITLE} ｜ v{VERSION} ｜ 第 6 周：测试、文档与作品集发布（已完成）")

st.markdown(
    """
    面向券商营业部财富顾问、银行财富管理与金融机构客户经营场景的
    **教学演示系统**：从客户画像出发，完成教学模拟风险测评、示例资产配置、
    组合风险收益分析、情景压力测试，并导出客户分析报告（PDF）。

    本项目**不是**股票行情看板，也**不是**自动荐股或“输入年龄和收入 → AI 推荐基金”的工具。
    所有客户信息均为虚构演示数据，收益数据为固定随机种子生成的模拟月度收益（synthetic data）；
    风险测评为教学模拟问卷，不输出 C1–C5 / R1–R5 正式评级，不构成投资建议。
    """
)

st.subheader("分析流程与页面导航")

steps = [
    (
        "1. 客户画像",
        "收入、支出、可投资资产、期限与流动性需求；画像指标与预警提示",
        "pages/1_Client_Profile.py",
        "进入客户画像页面",
    ),
    (
        "2. 风险测评",
        "教学模拟问卷（10 题，意愿分 + 约束分），输出示意分组与冲突 / 复核提示",
        "pages/2_Risk_Assessment.py",
        "进入风险测评页面",
    ),
    (
        "3. 资产配置",
        "四类资产示例组合与自定义权重校验；配置图、净值曲线、回撤、相关性与风险贡献",
        "pages/3_Asset_Allocation.py",
        "进入资产配置页面",
    ),
    (
        "4. 压力测试",
        "三组演示情景可编辑；冲击前后金额、逐资产损益贡献与多组合对比",
        "pages/4_Stress_Test.py",
        "进入压力测试页面",
    ),
    (
        "5. 客户报告",
        "汇总画像、测评、配置、指标与压力测试结果，生成可下载 PDF 报告",
        "pages/5_Client_Report.py",
        "进入客户报告页面",
    ),
    (
        "6. 方法与边界",
        "口径见 docs/METHODOLOGY.md；风险问卷设计见 docs/RISK_QUESTIONNAIRE.md；免责声明见 docs/DISCLAIMER.md",
        None,
        None,
    ),
]

cols = st.columns(3)
for index, (title, description, page, link_label) in enumerate(steps):
    with cols[index % 3]:
        with st.container(border=True):
            st.markdown(f"**{title}**")
            st.caption(description)
            if page is not None and link_label is not None:
                st.page_link(page, label=link_label)

st.divider()

st.subheader("技术栈与数据")
tech_left, tech_mid, tech_right = st.columns(3)
with tech_left:
    st.markdown("**技术栈**")
    st.caption("Python 3.13 · Streamlit · pandas / NumPy · Plotly · ReportLab · pytest")
with tech_mid:
    st.markdown("**数据**")
    st.caption(
        "demo_clients.csv（8 位虚构客户）+ synthetic_monthly_returns.csv"
        "（seed=63，60 个月模拟月度收益，首行注释标注 synthetic data）"
    )
with tech_right:
    st.markdown("**边界**")
    st.caption(
        "教学模拟演示：不构成投资建议，也不构成任何产品适当性匹配结论；"
        "不用于真实客户适当性判断、产品销售或交易决策"
    )

st.divider()

st.subheader("当前进度")
st.progress(1.0, text="第 6 周：测试、文档与作品集发布（已完成）")

st.markdown(
    """
    | 阶段 | 内容 | 状态 |
    |---|---|---|
    | 第 0 阶段 | 环境与仓库准备 | 已完成 |
    | 第 1 周 | 模拟数据与客户画像 | 已完成 |
    | 第 2 周 | 风险问卷与规则解释 | 已完成 |
    | 第 3 周 | 资产配置与组合指标 | 已完成 |
    | 第 4 周 | 情景压力测试与对比 | 已完成 |
    | 第 5 周 | 报告导出与界面完善 | 已完成 |
    | 第 6 周 | 测试、文档与作品集发布 | 已完成 |
    """
)

st.info(DISCLAIMER)
