# data/sample —— 合成数据（synthetic data）

本目录所有数据均为**虚构演示数据**，由脚本或手工设定生成，不含任何真实客户信息、真实账户或真实市场行情。

| 文件 | 说明 | 是否入库 |
|---|---|---|
| `demo_clients.csv` | 8 位虚构演示客户（DEMO-0001 ~ DEMO-0008），用于客户画像模块 | 是 |
| `synthetic_monthly_returns.csv` | 四类资产的模拟月度收益率（固定随机种子生成，第 3 周加入） | 是 |

字段定义、允许取值与校验规则见 [`docs/DATA_DICTIONARY.md`](../../docs/DATA_DICTIONARY.md)。
