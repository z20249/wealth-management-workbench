# 智能财富管理与资产配置系统

**Personal Wealth Management & Asset Allocation Workbench**

基于 Python + Streamlit 的财富管理场景演示系统：从客户画像出发，完成教学模拟风险测评、示例资产配置、组合风险收益分析、情景压力测试与客户报告导出。

> **当前状态：第 1 周完成（模拟数据与客户画像）。** 首页与「客户画像」页面可运行；风险测评、资产配置、组合分析、压力测试、报告模块待开发。

---

## 项目定位

模拟券商营业部财富管理服务场景：客户提供基本财务情况、投资目标、投资期限、流动性需求和风险偏好；系统生成客户画像、教学性风险测评结果、资产结构分析、示例资产配置、历史风险收益分析、情景压力测试和可下载报告。

**这不是**股票行情看板，也**不是**自动荐股或"输入年龄收入→AI 推荐基金"的工具。

分析链路：

```text
客户画像 → 风险测评 → 资产配置 → 组合风险收益分析 → 情景压力测试 → 客户报告
```

## 功能进度

| 模块 | 内容 | 状态 |
|---|---|---|
| 客户信息与财务画像 | 8 位虚构客户；11 个字段校验；月度结余、应急资金覆盖月数、现金类资产占比、金融净资产、资产结构图、预警提示 | **已完成（第 1 周）** |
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
├── app.py                          # Streamlit 首页
├── README.md
├── requirements.txt                # 锁定版本
├── pytest.ini                      # pytest 配置（pythonpath = .）
├── .gitignore
├── LICENSE                         # MIT
├── config/
│   └── settings.py                 # 项目元信息、路径常量、免责声明文本
├── data/
│   ├── sample/
│   │   ├── README.md               # synthetic data 说明
│   │   └── demo_clients.csv        # 8 位虚构客户（DEMO-0001 ~ DEMO-0008）
│   └── processed/                  # 本地处理产物（不入库）
├── docs/
│   ├── DATA_DICTIONARY.md          # 字段、允许取值、校验规则
│   ├── METHODOLOGY.md              # 指标口径（客户画像已写；模拟收益生成口径已确认）
│   ├── DISCLAIMER.md               # 免责声明
│   ├── RISK_QUESTIONNAIRE.md       # 待第 2 周
│   └── （组合指标 / 压力测试口径在第 3、4 周补入 METHODOLOGY.md）
├── src/
│   ├── client/
│   │   └── profile.py              # 客户字段校验 + 画像指标计算（纯函数）
│   ├── data/
│   │   ├── load_data.py            # 读取 CSV、列检查
│   │   └── validate_data.py        # 整表校验（逐行校验 + 编号查重）
│   ├── portfolio/                  # 待第 3–4 周
│   ├── reporting/                  # 待第 5 周
│   └── visualization/              # 待第 3 周起
├── pages/
│   └── 1_Client_Profile.py         # 客户画像页（示例客户 / 手动输入）
├── tests/
│   ├── test_profile.py             # 31 个用例：校验、计算、边界、预警
│   └── test_load_data.py           # 7 个用例：CSV 读取与整表校验
└── reports/                        # 导出的报告（不入库）
```

## 本地运行

```bash
# 1. 创建并激活虚拟环境（Windows）
python -m venv .venv
.venv\Scripts\activate

# 2. 安装依赖（国内网络建议加镜像：-i https://mirrors.aliyun.com/pypi/simple/）
pip install -r requirements.txt

# 3. 启动应用
streamlit run app.py
```

浏览器会自动打开 `http://localhost:8501`，左侧导航进入「客户画像」。

运行测试：

```bash
pytest            # 当前 38 passed
```

## 客户画像模块说明（第 1 周）

- **示例客户模式**：从 `data/sample/demo_clients.csv` 选择 8 位虚构客户之一，页面展示 4 个核心指标、资产结构环形图、客户信息表与预警提示；
- **手动输入模式**：填写 11 个字段（带 * 必填），即时校验——缺失字段逐项报错、金额不得为负、应急备用金不得大于可投资金融资产、分类字段必须在白名单内；校验不通过不生成画像；
- **除零处理**：每月必要支出为 0 → 覆盖月数显示“—”；可投资金融资产为 0 → 现金类占比显示“—”；
- **预警不阻断计算**：月度结余为负、覆盖月数低于 3 个月或高于 12 个月（演示阈值）、金融净资产为负、可投资资产为 0。

计算口径详见 [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md)，字段与校验规则详见 [`docs/DATA_DICTIONARY.md`](docs/DATA_DICTIONARY.md)。

## 数据说明

- 第一阶段**全部使用虚构客户与固定随机种子的模拟月度收益数据**，保证离线可运行、结果可复现；
- 模拟数据文件在 `data/sample/README.md` 与数据字典中明确标注 `synthetic data`；
- 不收集、不上传任何真实客户信息、银行流水或受限数据源内容；
- 后续如接入公开市场数据，会单独标记为"历史数据分析"，不与模拟收益混用。

## 核心计算口径

已写入 [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md)：

- **客户画像（已实现）**：月度结余、应急资金覆盖月数、现金类资产占比、金融净资产、资产结构、预警阈值与除零约定；
- **模拟月度收益（已确认，第 3 周实现）**：4 类资产年化收益 / 波动假设 + 相关系数矩阵 → Cholesky 分解 → 固定种子生成 60 个月收益，生成一次后入库为 CSV；要求权益类出现 ≥ 20% 最大回撤并如实披露 seed 选择过程；
- 组合指标与压力测试口径在第 3、4 周补充。

## 免责声明

本项目为**教育与作品集演示系统**，不是实际金融机构客户系统：

- 不构成投资、法律或税务建议；
- 不生成具体证券买卖指令，不承诺收益或风险降低；
- 示例组合与压力情景参数均为人为假设，不是对任何人的配置建议或市场预测；
- 风险测评为教学模拟问卷，**不是**证券公司正式客户风险承受能力测评，不输出 C1–C5 / R1–R5 评级，不得用于真实客户适当性判断、产品销售或交易决策；
- 正式客户风险测评、产品适当性管理和投资顾问服务应遵循适用法律法规及机构制度，由具备相应资格和权限的人员开展。

完整版本见 [`docs/DISCLAIMER.md`](docs/DISCLAIMER.md)。

## 参考项目

本项目在功能拆分与工程结构上参考了以下开源仓库的设计思路，**未复制其代码**：

- [private-banking-portfolio-analyser](https://github.com/vpaditya22/private-banking-portfolio-analyser)
- [WREN — Wealth Risk Engine](https://github.com/PixelAndPotion/wren)
- [portfolio-optimization-dashboard](https://github.com/marcoprataviera/portfolio-optimization-dashboard)

## License

[MIT](LICENSE)
