# data/sample —— 合成数据（synthetic data）

本目录所有数据均为**虚构演示数据**，由脚本或手工设定生成，不含任何真实客户信息、真实账户或真实市场行情。

| 文件 | 说明 | 是否入库 |
|---|---|---|
| `demo_clients.csv` | 8 位虚构演示客户（DEMO-0001 ~ DEMO-0008），用于客户画像模块 | 是 |
| `synthetic_monthly_returns.csv` | 四类资产 60 个月模拟月度收益率（2021-01 ~ 2025-12，seed=63，Cholesky + 多元正态生成）；首行 `#` 注释标注 `synthetic data` 与 seed | 是 |

- `synthetic_monthly_returns.csv` 由 `python -m src.data.synthetic_returns` 生成；运行时只读 CSV，不现场生成；
- 首行不以 `# synthetic data` 开头的文件会被读取器拒绝加载，避免把真实数据误当模拟数据；
- 假设参数、seed 筛选门槛与实测偏差披露见 [`docs/METHODOLOGY.md`](../../docs/METHODOLOGY.md) §2；
- 字段定义、允许取值与校验规则见 [`docs/DATA_DICTIONARY.md`](../../docs/DATA_DICTIONARY.md)。
