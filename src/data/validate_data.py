"""数据集级校验：逐行复用字段校验，并检查客户编号是否重复。"""
from __future__ import annotations

import pandas as pd

from src.client.profile import validate_client_input


def validate_clients_dataframe(df: pd.DataFrame) -> dict[str, list[str]]:
    """校验整张客户表。

    返回 {客户编号: [错误信息, ...]}；全部通过时返回空字典。
    重复的客户编号会在对应编号下追加“客户编号重复”提示。
    """
    issues: dict[str, list[str]] = {}

    ids = df["client_id"].astype(str).str.strip()
    duplicated_ids = sorted(set(ids[ids.duplicated(keep=False)]))
    for client_id in duplicated_ids:
        issues.setdefault(client_id, []).append(f"客户编号重复：{client_id}")

    for index, row in df.iterrows():
        record = row.to_dict()
        raw_id = record.get("client_id")
        client_id = "" if raw_id is None else str(raw_id).strip()
        key = client_id or f"row-{index}"
        errors = validate_client_input(record)
        if errors:
            issues.setdefault(key, []).extend(errors)

    return issues
