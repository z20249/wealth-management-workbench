# 智能财富管理与资产配置系统

**Personal Wealth Management & Asset Allocation Workbench**

基于 Python + Streamlit 的财富管理场景演示系统：从客户画像出发，完成教学模拟风险测评、示例资产配置、组合风险收益分析、情景压力测试与客户报告导出。

> **当前状态：第 0 阶段（环境与仓库准备）已完成。** 业务模块尚未开发，`app.py` 仅包含最小可运行首页。

---

## 项目定位

模拟券商营业部财富管理服务场景：客户提供基本财务情况、投资目标、投资期限、流动性需求和风险偏好；系统生成客户画像、教学性风险测评结果、资产结构分析、示例资产配置、历史风险收益分析、情景压力测试和可下载报告。

**这不是**股票行情看板，也**不是**自动荐股或"输入年龄收入→AI 推荐基金"的工具。

分析链路：

```text
客户画像 → 风险测评 → 资产配置 → 组合风险收益分析 → 情景压力测试 → 客户报告
```

## 功能规划

| 模块 | 内容 | 状态 |
|---|---|---|
| 客户信息与财务画像 | 收入、支出、可投资资产、应急备用金；月度结余、应急资金覆盖月数、资产结构 | 待开发（第 1 周） |
| 风险测评（教学模拟版） | 8–10 道选择题、选项计分、风险倾向分组、与期限/流动性冲突提示 | 待开发（第 2 周） |
| 示例资产配置 | 现金及货币类 / 固收类 / 权益类 / 黄金类；三套示例组合 + 自定义权重校验 | 待开发（第 3 周） |
| 组合风险收益分析 | 累计收益、年化收益、年化波动率、最大回撤、Sharpe、相关性、风险贡献、HHI | 待开发（第 3 周） |
| 情景压力测试 | 默认演示情景 + 用户自定义冲击；金额变化与损益贡献 | 待开发（第 4 周） |
| 客户报告导出 | PDF/HTML 报告，含口径说明与免责声明 | 待开发（第 5 周） |

## 技术栈

| 技术 | 用途 |
|---|---|
| Python 3.13 | 主开发语言 |
| Streamlit | Web 交互页面 |
| Pandas / NumPy | 数据处理与数值计算 |
| Plotly | 交互图表 |
| pytest | 单元测试 |
| Git / GitHub | 版本管理 |

第二阶段视进度再引入：SQLite / SQLAlchemy（演示记录存储）、ReportLab 或 fpdf2（PDF 报告）、AkShare 等公开数据接口（仅作扩展实验，且明确标记为历史数据分析）。

## 目录结构

```text
wealth-management-workbench/
├── app.py                     # Streamlit 入口（首页）
├── README.md
├── requirements.txt
├── .gitignore
├── LICENSE                    # MIT
├── config/
│   └── settings.py            # 项目元信息与路径常量
├── data/
│   ├── sample/                # 虚构客户与模拟收益数据（后续生成）
│   └── processed/             # 本地处理产物（不入库）
├── docs/
│   ├── DATA_DICTIONARY.md     # 数据字典
│   ├── METHODOLOGY.md         # 指标口径说明
│   ├── RISK_QUESTIONNAIRE.md  # 问卷与计分规则
│   └── DISCLAIMER.md          # 免责声明
├── src/
│   ├── data/                  # 数据加载与校验
│   ├── client/                # 客户画像、风险问卷
│   ├── portfolio/             # 资产配置、指标、风险、压力测试
│   ├── reporting/             # 报告导出
│   └── visualization/         # 图表
├── pages/                     # Streamlit 多页面
├── tests/                     # pytest 单元测试
└── reports/                   # 导出的报告（不入库）
```

> 除 `app.py`、`config/settings.py`、`requirements.txt`、`README.md`、`LICENSE`、`.gitignore` 外，其余目录目前仅含 `.gitkeep` 占位，将在对应周次填充。

## 本地运行

```bash
# 1. 创建并激活虚拟环境（Windows）
python -m venv .venv
.venv\Scripts\activate

# 2. 安装依赖
pip install -r requirements.txt

# 3. 启动应用
streamlit run app.py
```

浏览器会自动打开 `http://localhost:8501`。验证环境可运行 Streamlit 官方示例：

```bash
streamlit hello
```

运行测试（当前尚无测试用例，第 1 周起逐步补充）：

```bash
pytest
```

## 数据说明

- 第一阶段**全部使用虚构客户与固定随机种子的模拟月度收益数据**，保证离线可运行、结果可复现；
- 模拟数据文件会明确标注 `synthetic data`；
- 不收集、不上传任何真实客户信息、银行流水或受限数据源内容；
- 后续如接入公开市场数据，会单独标记为"历史数据分析"，不与模拟收益混用。

## 核心计算口径（待补充）

以下口径将在第 3 周写入 `docs/METHODOLOGY.md`：

- 月度收益按 12 期年化，日度收益按 252 个交易日年化，不同频率不混用；
- Sharpe Ratio 的无风险利率、收益频率与年化口径保持一致；
- 最大回撤按净值序列的峰值到谷值计算；
- 压力测试采用简单加权冲击：组合情景收益 = Σ(资产权重 × 资产冲击)；
- HHI 仅反映权重集中程度，不等于完整风险水平。

## 免责声明

本项目为**教育与作品集演示系统**，不是实际金融机构客户系统：

- 不构成投资、法律或税务建议；
- 不生成具体证券买卖指令，不承诺收益或风险降低；
- 示例组合与压力情景参数均为人为假设，不是对任何人的配置建议或市场预测；
- 风险测评为教学模拟问卷，**不是**证券公司正式客户风险承受能力测评，不输出 C1–C5 / R1–R5 评级，不得用于真实客户适当性判断、产品销售或交易决策；
- 正式客户风险测评、产品适当性管理和投资顾问服务应遵循适用法律法规及机构制度，由具备相应资格和权限的人员开展。

## 参考项目

本项目在功能拆分与工程结构上参考了以下开源仓库的设计思路，**未复制其代码**：

- [private-banking-portfolio-analyser](https://github.com/vpaditya22/private-banking-portfolio-analyser)
- [WREN — Wealth Risk Engine](https://github.com/PixelAndPotion/wren)
- [portfolio-optimization-dashboard](https://github.com/marcoprataviera/portfolio-optimization-dashboard)

## License

[MIT](LICENSE)
