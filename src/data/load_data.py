"""数据加载：读取 data/sample 下的演示数据文件。

只负责读取与列检查，不做业务计算；字段级校验在 src/client/profile.py，
数据集级校验在 src/data/validate_data.py。
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from config.settings import DEMO_CLIENTS_PATH
from src.client.profile import CLIENT_FIELDS


def load_clients_csv(path: str | Path = DEMO_CLIENTS_PATH) -> pd.DataFrame:
    """读取虚构客户 CSV，返回按 CLIENT_FIELDS 排序列的 DataFrame。

    - 编码按 utf-8-sig 读取（兼容 Excel 另存时带 BOM 的情况）；
    - 缺少必需列时直接抛 ValueError，不做静默补列。
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"找不到客户数据文件：{path}")

    df = pd.read_csv(path, dtype={"client_id": str}, encoding="utf-8-sig")
    missing = [column for column in CLIENT_FIELDS if column not in df.columns]
    if missing:
        raise ValueError(f"客户数据缺少列：{', '.join(missing)}")
    return df[list(CLIENT_FIELDS)]


def get_client_record(df: pd.DataFrame, client_id: str) -> dict:
    """按客户编号取出一行，返回 dict；找不到时抛 KeyError。"""
    matches = df[df["client_id"].astype(str).str.strip() == str(client_id).strip()]
    if matches.empty:
        raise KeyError(f"未找到客户：{client_id}")
    return matches.iloc[0].to_dict()
