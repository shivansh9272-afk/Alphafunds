"""Quant desk: cointegration, pairs trading, trend following."""

import numpy as np
import pandas as pd
import pytest

from backend import universe as U
from backend.models import pairs, trend


def test_engle_granger_detects_cointegration():
    rng = np.random.default_rng(3)
    a = np.cumsum(rng.normal(0, 0.01, 1000)) + 4
    gap = np.zeros(1000)
    for t in range(1, 1000):
        gap[t] = 0.9 * gap[t - 1] + rng.normal(0, 0.01)
    b = 0.8 * a + 1 + gap
    eg = pairs.engle_granger(b, a)
    assert eg["t"] < -3.9 and eg["level"] == "1%"
    assert eg["hedge"] == pytest.approx(0.8, abs=0.05) and eg["half_life"] == pytest.approx(np.log(2) / -np.log(0.9), rel=0.35)
    c = np.cumsum(rng.normal(0, 0.01, 1000)) + 4
    assert pairs.engle_granger(c, a)["t"] > -3.34                     # unrelated random walks: no


def test_scan_finds_the_planted_pairs(px):
    stocks = px[[i.symbol for i in U.stocks("US")]]
    scan = pairs.scan(stocks, "US")
    top = {(r["a"], r["b"]) for r in scan[:12]}
    assert ("KO", "PEP") in top or ("CVX", "XOM") in top or ("HD", "LOW") in top
    assert all(r["sector"] == U.BY_SYMBOL[r["b"]].sector for r in scan)


def test_walk_forward_backtest(px):
    bt = pairs.backtest(px[[i.symbol for i in U.stocks("IN")]], "IN")
    assert bt["n_trades"] > 20 and 0 <= bt["win_rate"] <= 1
    assert np.isfinite(bt["monthly"]).all() and bt["n_windows"] > 20
    assert {"open", "close", "pnl", "exit"} <= set(bt["trades"][0])


def test_trend_book(px):
    t = trend.backtest(px)
    assert len(t["positions"]) == len(trend.MARKETS)
    assert all(round(p["signal"] * 3) in (-3, -1, 1, 3) for p in t["positions"])
    vol = t["daily"].std() * np.sqrt(252)
    assert 0.07 < vol < 0.14                                         # close to the 10% target
    assert {c["name"] for c in t["crises"]} >= {"2008 financial crisis", "COVID crash"}


def test_trend_goes_long_a_steady_uptrend():
    idx = pd.bdate_range("2015-01-01", periods=900)
    rng = np.random.default_rng(1)
    up = pd.Series(100 * np.exp(np.cumsum(0.001 + rng.normal(0, 0.008, 900))), index=idx)
    down = pd.Series(100 * np.exp(np.cumsum(-0.001 + rng.normal(0, 0.008, 900))), index=idx)
    t = trend.backtest(pd.DataFrame({"^GSPC": up, "TLT": down}))
    pos = {p["symbol"]: p for p in t["positions"]}
    assert pos["^GSPC"]["weight"] > 0 > pos["TLT"]["weight"]
    assert t["perf"]["cagr"] > 0


def test_markets_with_different_holidays_still_form_pairs(engine, px):
    """With real data the panel has rows for every market's trading days; a US
    holiday on which India traded must not knock US stocks out of the pair search."""
    us = engine.stocks_px("US")
    assert not us.isna().any(axis=1).all()
    holes = px[[c for c in us.columns]].copy()
    holes.iloc[::50] = float("nan")                      # simulate scattered holidays in the union calendar
    bt = pairs.backtest(holes.ffill(limit=5), "US")
    assert bt["n_trades"] > 0
