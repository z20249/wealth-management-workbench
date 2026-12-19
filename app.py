"""Streamlit 入口：智能财富管理与资产配置系统（首页）。

第 0 阶段只提供最小可运行首页，用于验证环境与页面骨架，
不包含任何业务计算。各业务模块将在后续阶段逐步加入 pages/ 目录。
"""
import streamlit as st

from config.settings import APP_SUBTITLE, APP_TITLE, DISCLAIMER, VERSION

st.set_page_config(page_title=APP_TITLE, layout="wide")

st.title(APP_TITLE)
st.caption(f"{APP_SUBTITLE} ｜ v{VERSION} ｜ 第 2 周：风险问卷与规则解释（已完成）")

st.markdown(
    """
    面向券商营业部财富顾问、银行财富管理与金融机构客户经营场景的
    **教学演示系统**：从客户画像出发，完成风险测评、示例资产配置、
    组合风险收益分析、情景压力测试，并导出客户分析报告。

    本项目不是股票行情看板，也不是自动荐股工具。
    """
)

st.subheader("分析流程")

steps = [
    ("1. 客户画像", "收入、支出、可投资资产、期限与流动性需求"),
    ("2. 风险测评", "教学模拟问卷，输出风险倾向分组与冲突提示"),
    ("3. 资产配置", "四类资产的示例组合与自定义权重校验"),
    ("4. 组合分析", "收益、波动率、最大回撤、Sharpe、相关性与风险贡献"),
    ("5. 压力测试", "假设冲击下的组合价值变化与损益贡献"),
    ("6. 客户报告", "汇总画像、测评、配置、指标与压力测试结果"),
]

cols = st.columns(3)
for i, (title, desc) in enumerate(steps):
    with cols[i % 3]:
        with st.container(border=True):
            st.markdown(f"**{title}**")
            st.caption(desc)

st.divider()

st.subheader("当前进度")
st.progress(0.35, text="第 2 周：风险问卷与规则解释（已完成）")

st.markdown(
    """
    | 阶段 | 内容 | 状态 |
    |---|---|---|
    | 第 0 阶段 | 环境与仓库准备 | 已完成 |
    | 第 1 周 | 模拟数据与客户画像 | 已完成 |
    | 第 2 周 | 风险问卷与规则解释 | 已完成 |
    | 第 3 周 | 资产配置与组合指标 | 待开发 |
    | 第 4 周 | 情景压力测试与对比 | 待开发 |
    | 第 5 周 | 报告导出与界面完善 | 待开发 |
    | 第 6 周 | 测试、文档与作品集发布 | 待开发 |
    """
)

st.info(DISCLAIMER)
