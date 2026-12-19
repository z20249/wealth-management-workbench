"""项目级常量与路径配置。

第 0 阶段只放项目元信息和目录路径，不包含任何业务参数或计算逻辑。
业务参数（资产类别、示例组合权重、压力情景等）在后续阶段按模块加入。
"""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = PROJECT_ROOT / "data"
SAMPLE_DATA_DIR = DATA_DIR / "sample"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
REPORTS_DIR = PROJECT_ROOT / "reports"

APP_TITLE = "智能财富管理与资产配置系统"
APP_SUBTITLE = "Personal Wealth Management & Asset Allocation Workbench"
VERSION = "0.1.0"

DISCLAIMER = (
    "本项目为教育与作品集演示系统，所有客户信息与收益数据均为虚构或模拟数据；"
    "不构成投资建议，不用于真实客户适当性判断、产品销售或交易决策。"
)
