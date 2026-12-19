"""数据加载与数据集校验测试：示例 CSV 可读、可复现，坏数据能被拦下。"""
import pytest

from config.settings import DEMO_CLIENTS_PATH
from src.client.profile import CLIENT_FIELDS
from src.data.load_data import get_client_record, load_clients_csv
from src.data.validate_data import validate_clients_dataframe


def test_demo_clients_csv_loads_with_expected_schema():
    df = load_clients_csv(DEMO_CLIENTS_PATH)
    assert list(df.columns) == list(CLIENT_FIELDS)
    assert len(df) == 8
    assert df["client_id"].is_unique
    assert df["client_id"].str.match(r"^DEMO-\d{4}$").all()


def test_all_demo_clients_pass_validation():
    df = load_clients_csv()
    assert validate_clients_dataframe(df) == {}


def test_get_client_record_returns_row_and_rejects_unknown_id():
    df = load_clients_csv()
    record = get_client_record(df, "DEMO-0001")
    assert record["monthly_income"] == 20000
    assert record["investment_goal"] == "稳健增值"

    with pytest.raises(KeyError):
        get_client_record(df, "DEMO-9999")


def test_load_clients_csv_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError, match="找不到客户数据文件"):
        load_clients_csv(tmp_path / "not_exists.csv")


def test_load_clients_csv_missing_column(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("client_id,monthly_income\nDEMO-1,100\n", encoding="utf-8")
    with pytest.raises(ValueError, match="客户数据缺少列"):
        load_clients_csv(path)


def test_validate_dataframe_flags_bad_row():
    df = load_clients_csv()
    bad = df.copy()
    bad.loc[0, "monthly_income"] = -1

    issues = validate_clients_dataframe(bad)
    assert list(issues) == ["DEMO-0001"]
    assert any("不得为负数" in message for message in issues["DEMO-0001"])


def test_validate_dataframe_flags_duplicate_ids():
    df = load_clients_csv().iloc[:2].copy()
    df.loc[1, "client_id"] = df.loc[0, "client_id"]

    issues = validate_clients_dataframe(df)
    assert any("客户编号重复" in message for message in issues[df.loc[0, "client_id"]])
