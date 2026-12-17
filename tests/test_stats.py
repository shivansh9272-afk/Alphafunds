"""Shared statistics: regression, performance numbers, alpha/beta, JSON cleaning."""

import math

import numpy as np
import pandas as pd
import pytest

from backend.models import stats as S


def test_ols_recovers_coefficients_and_r2():
    rng = np.random.default_rng(1)
    x = rng.normal(size=(2000, 2))
    y = 0.5 + 1.5 * x[:, 0] - 0.7 * x[:, 1] + rng.normal(0, 0.5, 2000)
    res = S.ols(y, x, hac_lags=4)
    assert res["coef"] == pytest.approx([0.5, 1.5, -0.7], abs=0.05)
    assert all(np.isfinite(res["se"])) and res["t"][1] > 50
    assert 0.85 < res["r2"] < 0.95


def test_performance_of_a_steady_series():
    idx = pd.date_range("2010-01-31", periods=60, freq="ME")
    r = pd.Series(0.01, index=idx)
    p = S.performance(r, "M")
    assert p["cagr"] == pytest.approx(1.01 ** 12 - 1)
    assert p["max_dd"] == 0 and p["hit_rate"] == 1 and p["total"] == pytest.approx(1.01 ** 60 - 1)


def test_drawdown_and_recovery_dates():
    idx = pd.date_range("2020-01-31", periods=6, freq="ME")
    r = pd.Series([0.10, -0.20, -0.10, 0.20, 0.20, 0.0], index=idx)
    p = S.performance(r, "M")
    assert p["max_dd"] == pytest.approx(0.8 * 0.9 - 1)
    assert p["dd_peak"] == "2020-01-31" and p["dd_trough"] == "2020-03-31" and p["dd_recovered"] == "2020-05-31"


def test_alpha_beta():
    rng = np.random.default_rng(2)
    idx = pd.date_range("2005-01-31", periods=240, freq="ME")
    m = pd.Series(rng.normal(0.007, 0.04, 240), index=idx)
    r = 0.002 + 0.3 * m + pd.Series(rng.normal(0, 0.01, 240), index=idx)
    ab = S.alpha_beta(r, m, "M")
    assert ab["beta"] == pytest.approx(0.3, abs=0.05) and ab["alpha"] == pytest.approx(0.024, abs=0.015)


def test_weekly_labels_the_last_partial_week_with_its_date():
    idx = pd.bdate_range("2026-09-28", "2026-10-07")         # ends on a Wednesday
    w = S.weekly(pd.Series(range(len(idx)), index=idx, dtype=float))
    assert w.index[-1] == pd.Timestamp("2026-10-07") and w.iloc[-1] == len(idx) - 1


def test_clean_makes_json_safe():
    out = S.clean({"a": float("nan"), "b": np.float64(1.23456789), "c": [np.int64(3), math.inf], "d": pd.Timestamp("2020-01-02")})
    assert out == {"a": None, "b": 1.234568, "c": [3, None], "d": "2020-01-02"}
