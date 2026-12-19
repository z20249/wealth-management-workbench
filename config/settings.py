"""项目级常量与路径配置。

只放项目元信息、目录路径与文件位置，不包含业务规则或计算逻辑。
业务规则（字段可选取值、阈值、示例组合权重、压力情景等）放在 src/ 对应模块。
"""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = PROJECT_ROOT / "data"
SAMPLE_DATA_DIR = DATA_DIR / "sample"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
REPORTS_DIR = PROJECT_ROOT / "reports"

DEMO_CLIENTS_PATH = SAMPLE_DATA_DIR / "demo_clients.csv"

APP_TITLE = "智能财富管理与资产配置系统"
APP_SUBTITLE = "Personal Wealth Management & Asset Allocation Workbench"
VERSION = "0.2.0"

DISCLAIMER = (
    "本项目为教育与作品集演示系统，所有客户信息与收益数据均为虚构或模拟数据；"
    "不构成投资建议，不用于真实客户适当性判断、产品销售或交易决策。"
)
