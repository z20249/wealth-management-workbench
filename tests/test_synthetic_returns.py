"""模拟收益数据测试：可复现、入库 CSV 一致、质量门槛与读取校验。"""
import numpy as np
import pandas as pd
import pytest

from src.data import synthetic_returns as sr
from src.portfolio.allocation import ASSET_CLASSES
from src.portfolio.metrics import max_drawdown, nav_series


def test_parameters_are_well_formed():
    assert list(sr.ANNUAL_RETURNS) == list(ASSET_CLASSES)
    assert list(sr.ANNUAL_VOLATILITIES) == list(ASSET_CLASSES)
    assert sr.CORRELATION_MATRIX.shape == (4, 4)
    assert np.allclose(sr.CORRELATION_MATRIX, sr.CORRELATION_MATRIX.T)
    assert np.allclose(np.diag(sr.CORRELATION_MATRIX), 1.0)
    assert np.linalg.eigvalsh(sr.CORRELATION_MATRIX).min() > 0
    assert sr.N_MONTHS == 60 and sr.START_PERIOD == "2021-01"


def test_monthly_conversion_formulas():
    assert sr.monthly_drift(0.08) == pytest.approx(1.08 ** (1 / 12) - 1)
    assert sr.monthly_volatility(0.18) == pytest.approx(0.18 / np.sqrt(12))
    cov = sr.covariance_matrix()
    sigma = np.sqrt(np.diag(cov))
    expected = [sr.monthly_volatility(sr.ANNUAL_VOLATILITIES[a]) for a in ASSET_CLASSES]
    assert np.allclose(sigma, expected)


def test_generate_is_deterministic_and_seed_sensitive():
    first = sr.generate_synthetic_returns(seed=sr.SELECTED_SEED)
    second = sr.generate_synthetic_returns(seed=sr.SELECTED_SEED)
    pd.testing.assert_frame_equal(first, second)

    other = sr.generate_synthetic_returns(seed=sr.SELECTED_SEED + 1)
    assert not first.equals(other)


def test_generate_shape_dates_and_columns():
    df = sr.generate_synthetic_returns(seed=sr.SELECTED_SEED)
    assert df.shape == (60, 4)
    assert list(df.columns) == list(ASSET_CLASSES)
    assert df.index.name == "date"
    assert df.index[0] == "2021-01" and df.index[-1] == "2025-12"
    assert df.index.tolist() == sr.monthly_dates()
    assert np.isfinite(df.to_numpy()).all()
    assert (df.to_numpy() > -1).all()


@pytest.mark.parametrize("bad_seed", [None, True, False, -1, 1.5, "63"])
def test_generate_rejects_invalid_seed(bad_seed):
    """第 6 周审计修复：seed=None/布尔/负数/非整数不得静默生成不可复现或错误的序列。"""
    with pytest.raises(ValueError, match="随机种子"):
        sr.generate_synthetic_returns(seed=bad_seed)


def test_generate_accepts_numpy_integer_seed():
    expected = sr.generate_synthetic_returns(seed=7)
    actual = sr.generate_synthetic_returns(seed=np.int64(7))
    pd.testing.assert_frame_equal(actual, expected, check_exact=True)


def test_committed_csv_matches_regeneration_exactly():
    loaded = sr.load_synthetic_returns()
    regenerated = sr.generate_synthetic_returns(seed=sr.SELECTED_SEED)
    pd.testing.assert_frame_equal(loaded, regenerated, check_exact=True)


def test_committed_csv_meets_design_gates():
    df = sr.load_synthetic_returns()
    stats = sr.realised_statistics(df)

    assert sr.passes_quality_gates(stats)
    equity = stats.loc[stats["asset"] == "equity"].iloc[0]
    assert equity["realised_max_drawdown"] <= -sr.EQUITY_MIN_MAX_DRAWDOWN
    assert max_drawdown(nav_series(df["equity"].to_numpy())) <= -0.20

    # 补充 A：权益实测年化不得明显偏离 8%，现金波动不得明显偏离 0.5%
    assert abs(equity["realised_annual_return"] - 0.08) <= 0.02
    cash = stats.loc[stats["asset"] == "cash"].iloc[0]
    assert abs(cash["realised_annual_volatility"] - 0.005) <= 0.0025
    assert (stats["return_gap"].abs() <= sr.MAX_RETURN_GAP).all()


def test_committed_csv_header_marks_synthetic_and_seed():
    first_line = sr.DEFAULT_RETURNS_PATH.read_text(encoding="utf-8").splitlines()[0]
    assert first_line.startswith("# synthetic data")
    assert f"seed={sr.SELECTED_SEED}" in first_line
    assert "NOT real market data" in first_line


def test_select_seed_returns_first_passing_seed():
    selection = sr.select_seed()
    assert selection.seed == sr.SELECTED_SEED
    assert selection.attempts == sr.SELECTED_SEED - sr.INITIAL_SEED + 1
    assert selection.equity_max_drawdown <= -sr.EQUITY_MIN_MAX_DRAWDOWN
    assert sr.passes_quality_gates(selection.stats)

    # 之前的每个种子都不满足质量门槛，确实是“第一个通过”的种子
    for seed in range(sr.INITIAL_SEED, sr.SELECTED_SEED):
        stats = sr.realised_statistics(sr.generate_synthetic_returns(seed=seed))
        assert not sr.passes_quality_gates(stats)


def test_write_and_load_roundtrip(tmp_path):
    df = sr.generate_synthetic_returns(seed=7)
    out = tmp_path / "returns.csv"
    sr.write_returns_csv(df, out, seed=7)
    loaded = sr.load_synthetic_returns(out)
    pd.testing.assert_frame_equal(loaded, df, check_exact=True)


def test_load_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        sr.load_synthetic_returns(tmp_path / "not_exists.csv")


def test_load_rejects_file_without_synthetic_marker(tmp_path):
    df = sr.generate_synthetic_returns(seed=7)
    path = tmp_path / "real_data.csv"
    df.reset_index().to_csv(path, index=False)
    with pytest.raises(ValueError, match="synthetic data"):
        sr.load_synthetic_returns(path)


def test_load_rejects_missing_columns(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("# synthetic data | test\ndate,cash,equity\n2021-01,0.01,0.02\n", encoding="utf-8")
    with pytest.raises(ValueError, match="缺少列"):
        sr.load_synthetic_returns(path)


def test_load_rejects_bad_dates_gaps_and_duplicates(tmp_path):
    df = sr.generate_synthetic_returns(seed=7).reset_index()

    bad_format = tmp_path / "bad_format.csv"
    body = df.to_csv(index=False, float_format="%.6f").replace("2021-01", "2021/01", 1)
    bad_format.write_text("# synthetic data | test\n" + body, encoding="utf-8")
    with pytest.raises(ValueError, match="日期格式错误"):
        sr.load_synthetic_returns(bad_format)

    gap = tmp_path / "gap.csv"
    gap.write_text(
        "# synthetic data | test\n" + df.drop(index=5).to_csv(index=False, float_format="%.6f"),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="不连续"):
        sr.load_synthetic_returns(gap)

    duplicate = tmp_path / "duplicate.csv"
    dup_df = pd.concat([df.iloc[:2], df.iloc[:2]])
    duplicate.write_text(
        "# synthetic data | test\n" + dup_df.to_csv(index=False, float_format="%.6f"),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="重复月份"):
        sr.load_synthetic_returns(duplicate)


def test_load_rejects_missing_values(tmp_path):
    df = sr.generate_synthetic_returns(seed=7).reset_index()
    df.loc[3, "gold"] = np.nan
    path = tmp_path / "nan.csv"
    path.write_text("# synthetic data | test\n" + df.to_csv(index=False), encoding="utf-8")
    with pytest.raises(ValueError, match="缺失或非有限值"):
        sr.load_synthetic_returns(path)
