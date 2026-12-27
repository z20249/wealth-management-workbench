"""模拟月度收益数据：假设参数、生成器、读取器与 CSV 写入（synthetic data）。

设计依据：docs/METHODOLOGY.md §2（已确认的模拟收益生成口径）。
- 四类资产：cash / fixed_income / equity / gold；
- 方法：Cholesky 分解 + 多元正态；月度漂移 (1 + 年化收益)^(1/12) − 1；月度波动 年化波动 ÷ √12；
- 固定随机种子；生成一次后写入 data/sample/synthetic_monthly_returns.csv 并入库，运行时只读 CSV；
- 重新生成：python -m src.data.synthetic_returns（自动从 42 起筛选满足质量门槛的种子）。

本模块只负责“生成 / 读取数据”，不含任何组合指标计算（指标见 src/portfolio/metrics.py）。
"""
from __future__ import annotations

import argparse
import math
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from src.portfolio.allocation import ASSET_CLASSES
from src.portfolio.metrics import (
    PERIODS_PER_YEAR,
    annualized_return,
    annualized_volatility,
    max_drawdown,
    nav_series,
)

DEFAULT_RETURNS_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "sample" / "synthetic_monthly_returns.csv"
)

N_MONTHS = 60
START_PERIOD = "2021-01"

# ---------------------------------------------------------------------------
# 人为假设参数（教学演示用，不是市场预测；与 docs/METHODOLOGY.md §2.2 一致）
# ---------------------------------------------------------------------------

ANNUAL_RETURNS: dict[str, float] = {
    "cash": 0.020,
    "fixed_income": 0.040,
    "equity": 0.080,
    "gold": 0.060,
}
ANNUAL_VOLATILITIES: dict[str, float] = {
    "cash": 0.005,
    "fixed_income": 0.030,
    "equity": 0.180,
    "gold": 0.120,
}
# 顺序：cash, fixed_income, equity, gold（已通过正定性检查，最小特征值约 0.663）
CORRELATION_MATRIX: np.ndarray = np.array(
    [
        [1.00, 0.05, 0.00, 0.05],
        [0.05, 1.00, -0.20, 0.20],
        [0.00, -0.20, 1.00, 0.10],
        [0.05, 0.20, 0.10, 1.00],
    ],
    dtype=float,
)

# ---------------------------------------------------------------------------
# 种子筛选规则（docs/METHODOLOGY.md §2.4）
# ---------------------------------------------------------------------------

INITIAL_SEED = 42
EQUITY_MIN_MAX_DRAWDOWN = 0.20  # 权益类 60 个月最大回撤深度必须 ≥ 20%
MAX_RETURN_GAP = 0.02            # 任一资产实测年化收益与假设的偏差 ≤ 2 个百分点
VOL_GAP_REL_TOLERANCE = 0.25     # 实测年化波动偏差 ≤ 假设值的 25% + 0.1 个百分点
VOL_GAP_ABS_FLOOR = 0.001
MAX_SEED_ATTEMPTS = 500

# 最终选定的种子（由 select_seed() 得出：从 42 起第 22 个候选，即 seed=63；
# 写回此处后，入库 CSV 可用它逐值复现。筛选过程与实测偏差见 docs/METHODOLOGY.md §2.4）
SELECTED_SEED: int = 63

SYNTHETIC_MARKER = "# synthetic data"
RETURN_DECIMALS = 6  # 收益保留 6 位小数（0.0001% 精度），保证 CSV 可逐值复现

_DATE_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


# ---------------------------------------------------------------------------
# 生成
# ---------------------------------------------------------------------------


def monthly_drift(annual_return: float) -> float:
    """月度漂移 = (1 + 年化收益)^(1/12) − 1。"""
    return float((1.0 + annual_return) ** (1.0 / PERIODS_PER_YEAR) - 1.0)


def monthly_volatility(annual_volatility: float) -> float:
    """月度波动 = 年化波动 ÷ √12。"""
    return float(annual_volatility / math.sqrt(PERIODS_PER_YEAR))


def monthly_dates(start: str = START_PERIOD, n_months: int = N_MONTHS) -> list[str]:
    """连续月份标签列表，格式 YYYY-MM。"""
    if n_months <= 0:
        raise ValueError("n_months 必须为正整数")
    return [str(p) for p in pd.period_range(start=start, periods=n_months, freq="M")]


def covariance_matrix() -> np.ndarray:
    """月度收益的协方差矩阵：Σ = diag(σ_m) · Corr · diag(σ_m)。"""
    sigma = np.array([monthly_volatility(ANNUAL_VOLATILITIES[a]) for a in ASSET_CLASSES])
    return np.diag(sigma) @ CORRELATION_MATRIX @ np.diag(sigma)


def generate_synthetic_returns(
    seed: int = INITIAL_SEED,
    n_months: int = N_MONTHS,
    start: str = START_PERIOD,
) -> pd.DataFrame:
    """生成模拟月度收益表：index 为月份标签（YYYY-MM），列为四类资产的月度简单收益。

    步骤：r = μ_m + L·z，L = cholesky(Σ)，z ~ N(0, I)，由 numpy.random.default_rng(seed) 生成。
    收益四舍五入到 6 位小数，保证写入 CSV 后可逐值复现。
    种子必须为非负整数（拒绝 None、布尔、负数、小数与字符串），避免无意中使用系统熵导致不可复现。
    """
    if isinstance(seed, bool) or not isinstance(seed, (int, np.integer)):
        raise ValueError(f"随机种子必须为非负整数，当前值：{seed!r}")
    seed = int(seed)
    if seed < 0:
        raise ValueError(f"随机种子必须为非负整数，当前值：{seed!r}")

    mu = np.array([monthly_drift(ANNUAL_RETURNS[a]) for a in ASSET_CLASSES])
    chol = np.linalg.cholesky(covariance_matrix())
    rng = np.random.default_rng(seed)
    z = rng.standard_normal((n_months, len(ASSET_CLASSES)))
    returns = mu + z @ chol.T
    returns = np.round(returns, RETURN_DECIMALS)

    index = pd.Index(monthly_dates(start, n_months), name="date")
    return pd.DataFrame(returns, index=index, columns=list(ASSET_CLASSES))


# ---------------------------------------------------------------------------
# 质量评估与种子筛选
# ---------------------------------------------------------------------------


def realised_statistics(returns_df: pd.DataFrame) -> pd.DataFrame:
    """四类资产“假设值 vs 实测值”对照表（用于 seed 披露与测试断言）。

    列：asset, assumed_annual_return, realised_annual_return, return_gap,
        assumed_annual_volatility, realised_annual_volatility, volatility_gap,
        realised_max_drawdown
    """
    rows: list[dict[str, float | str]] = []
    for asset in ASSET_CLASSES:
        series = returns_df[asset].to_numpy(dtype=float)
        realised_ret = annualized_return(series)
        realised_vol = annualized_volatility(series)
        if realised_vol is None:  # 正常数据（60 个月）不会发生，防御性处理
            realised_vol = float("nan")
        rows.append(
            {
                "asset": asset,
                "assumed_annual_return": ANNUAL_RETURNS[asset],
                "realised_annual_return": realised_ret,
                "return_gap": realised_ret - ANNUAL_RETURNS[asset],
                "assumed_annual_volatility": ANNUAL_VOLATILITIES[asset],
                "realised_annual_volatility": realised_vol,
                "volatility_gap": realised_vol - ANNUAL_VOLATILITIES[asset],
                "realised_max_drawdown": max_drawdown(nav_series(series)),
            }
        )
    return pd.DataFrame(rows)


def passes_quality_gates(stats: pd.DataFrame) -> bool:
    """检查实测统计是否满足质量门槛（防止挑 seed 挑过头）。

    1) 权益类 60 个月最大回撤深度 ≥ 20%；
    2) 四类资产实测年化收益与假设偏差均 ≤ 2 个百分点；
    3) 四类资产实测年化波动与假设偏差均 ≤ 假设值的 25% + 0.1 个百分点。
    """
    equity = stats.loc[stats["asset"] == "equity"].iloc[0]
    if float(equity["realised_max_drawdown"]) > -EQUITY_MIN_MAX_DRAWDOWN:
        return False
    if bool((stats["return_gap"].abs() > MAX_RETURN_GAP).any()):
        return False
    vol_limit = VOL_GAP_REL_TOLERANCE * stats["assumed_annual_volatility"] + VOL_GAP_ABS_FLOOR
    if bool((stats["volatility_gap"].abs() > vol_limit).any()):
        return False
    return True


@dataclass(frozen=True, eq=False)
class SeedSelection:
    """种子筛选结果。"""

    seed: int
    attempts: int
    equity_max_drawdown: float
    stats: pd.DataFrame


def select_seed(
    start_seed: int = INITIAL_SEED,
    n_months: int = N_MONTHS,
    start: str = START_PERIOD,
    max_attempts: int = MAX_SEED_ATTEMPTS,
) -> SeedSelection:
    """从 start_seed 起依次尝试，返回第一个同时满足质量门槛与权益回撤要求的种子。"""
    for offset in range(max_attempts):
        seed = start_seed + offset
        df = generate_synthetic_returns(seed=seed, n_months=n_months, start=start)
        stats = realised_statistics(df)
        if passes_quality_gates(stats):
            equity_mdd = float(stats.loc[stats["asset"] == "equity", "realised_max_drawdown"].iloc[0])
            return SeedSelection(seed=seed, attempts=offset + 1, equity_max_drawdown=equity_mdd, stats=stats)
    raise RuntimeError(f"在 {max_attempts} 个种子内未找到满足质量门槛的模拟数据")


# ---------------------------------------------------------------------------
# CSV 写入与读取
# ---------------------------------------------------------------------------


def write_returns_csv(
    returns_df: pd.DataFrame,
    path: str | Path = DEFAULT_RETURNS_PATH,
    seed: int = SELECTED_SEED,
) -> Path:
    """写入 CSV：首行注释标注 synthetic data 与 seed，其后为 date + 四类资产列。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        f"{SYNTHETIC_MARKER} | generated by src/data/synthetic_returns.py | seed={seed} | "
        f"{len(returns_df)} months | NOT real market data"
    )
    body = (
        returns_df.reset_index()
        .to_csv(index=False, float_format=f"%.{RETURN_DECIMALS}f", lineterminator="\n")
        .strip()
    )
    # 用 write_bytes 固定为 LF 换行，避免 Windows 文本模式把 \n 翻译成 \r\n
    path.write_bytes((header + "\n" + body + "\n").encode("utf-8"))
    return path


def load_synthetic_returns(path: str | Path = DEFAULT_RETURNS_PATH) -> pd.DataFrame:
    """读取模拟收益 CSV：返回以月份标签（YYYY-MM）为 index、四类资产为列的 DataFrame。

    - 文件不存在 → FileNotFoundError；
    - 首行不是 "# synthetic data ..." → ValueError（拒绝把非模拟数据当模拟数据用）；
    - 缺列、日期格式错误、月份不连续 / 重复、含缺失或非有限值 → ValueError。
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"找不到模拟收益数据文件：{path}")

    first_line = path.read_text(encoding="utf-8").splitlines()[0] if path.stat().st_size else ""
    if not first_line.startswith(SYNTHETIC_MARKER):
        raise ValueError("数据文件首行缺少 synthetic data 标注，拒绝按模拟数据加载")

    df = pd.read_csv(path, comment="#", dtype={"date": str})
    required = ["date", *ASSET_CLASSES]
    missing = [column for column in required if column not in df.columns]
    if missing:
        raise ValueError(f"模拟收益数据缺少列：{', '.join(missing)}")
    if len(df) == 0:
        raise ValueError("模拟收益数据不能为空")

    dates = df["date"].astype(str).str.strip()
    bad_dates = dates[~dates.str.match(_DATE_RE)]
    if not bad_dates.empty:
        raise ValueError(f"模拟收益数据日期格式错误（应为 YYYY-MM）：{bad_dates.iloc[0]!r}")

    periods = pd.PeriodIndex(dates, freq="M")
    if periods.has_duplicates:
        raise ValueError("模拟收益数据存在重复月份")
    expected = pd.period_range(start=periods[0], periods=len(periods), freq="M")
    if not periods.equals(expected):
        raise ValueError("模拟收益数据月份不连续或未按时间升序排列")

    values = df[list(ASSET_CLASSES)].apply(pd.to_numeric, errors="coerce")
    if values.isna().any().any() or not np.isfinite(values.to_numpy()).all():
        raise ValueError("模拟收益数据包含缺失或非有限值")
    if (values.to_numpy() <= -1.0).any():
        raise ValueError("模拟收益数据存在 ≤ -100% 的异常收益")

    values.index = pd.Index(dates.tolist(), name="date")
    return values.astype(float)


# ---------------------------------------------------------------------------
# 命令行入口：python -m src.data.synthetic_returns
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="生成四类资产的模拟月度收益 CSV（synthetic data）")
    parser.add_argument("--seed", type=int, default=None, help="指定种子；不指定则从 42 起自动筛选")
    parser.add_argument("--out", type=Path, default=DEFAULT_RETURNS_PATH)
    parser.add_argument("--n-months", type=int, default=N_MONTHS)
    parser.add_argument("--start", type=str, default=START_PERIOD)
    args = parser.parse_args(argv)

    if args.seed is None:
        selection = select_seed(n_months=args.n_months, start=args.start)
        seed, stats = selection.seed, selection.stats
        print(
            f"selected seed = {seed} (attempts={selection.attempts}, "
            f"equity max drawdown = {selection.equity_max_drawdown:.4%})"
        )
    else:
        seed = args.seed
        stats = realised_statistics(
            generate_synthetic_returns(seed=seed, n_months=args.n_months, start=args.start)
        )

    df = generate_synthetic_returns(seed=seed, n_months=args.n_months, start=args.start)
    out = write_returns_csv(df, args.out, seed=seed)
    print(f"wrote {len(df)} months -> {out}")
    with pd.option_context("display.width", 200):
        print(stats.to_string(index=False, float_format=lambda v: f"{v:.6f}"))


if __name__ == "__main__":
    main()
