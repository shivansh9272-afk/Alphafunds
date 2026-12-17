"""Legendary Trades: the catalogue, the replay arithmetic and the what-if controls."""

import math

import numpy as np
import pandas as pd
import pytest

from backend import universe as U
from backend.config import HISTORY_START
from backend.models import trades as T


def test_catalogue_is_consistent():
    ids = [t.id for t in T.CATALOGUE]
    assert len(ids) == len(set(ids)) >= 12
    assert {t.region for t in T.CATALOGUE} == {"Global", "India"}
    for t in T.CATALOGUE:
        assert t.entry < t.exit and t.entry >= HISTORY_START, t.id
        assert all(leg.symbol in U.BY_SYMBOL and leg.side in (-1, 1) for leg in t.legs), t.id
        assert t.structure in ("linear", "options", "trend")
        assert t.thesis and t.reported and t.lesson and t.events, t.id
        if t.structure != "trend":
            assert math.isclose(sum(leg.weight for leg in t.legs), 1.0), t.id


def test_trade_only_stocks_stay_out_of_the_desks():
    us = {i.symbol for i in U.stocks("US")}
    assert "GME" not in us and "DHI" not in us and "ADANIENT.NS" in U.symbols()


def test_black_scholes_vector_matches_desk():
    from backend.models.options import bs
    for call in (True, False):
        v = T.bs_vec(100, 95, 0.5, 0.03, 0.25, call)
        assert abs(float(v) - bs(100, 95, 0.5, 0.03, 0.25, "call" if call else "put")["price"]) < 1e-5
    assert float(T.bs_vec(80, 100, 0.0, 0.03, 0.2, False)) == pytest.approx(20)


def _toy_px(path: list[float], sym: str = "^GSPC") -> pd.DataFrame:
    idx = pd.bdate_range("2020-01-01", periods=len(path))
    return pd.DataFrame({sym: path, "^VIX": 20.0, "^IRX": 2.0}, index=idx)


def test_linear_short_and_flip_and_stop():
    px = _toy_px([100.0] * 5 + list(np.linspace(100, 60, 20)) + [60.0] * 5)
    trade = T.Trade(id="toy", title="t", fund="f", manager="m", period="p", region="Global", style="Macro",
                    entry=px.index[2].strftime("%Y-%m-%d"), exit=px.index[26].strftime("%Y-%m-%d"),
                    legs=(T.Leg("^GSPC", -1, 1.0),), structure="linear", size=1.0)
    mk = T.Market(px, trade)
    r = T.run(trade, mk)
    assert r["fund_return"] == pytest.approx(0.40 - 2 * T.TRADING_COST, abs=1e-9)
    flipped = T.run(trade, mk, {"flip": True})
    assert flipped["fund_return"] == pytest.approx(-0.40 - 2 * T.TRADING_COST, abs=1e-9)
    stopped = T.run(trade, mk, {"flip": True, "stop": 0.10})
    assert stopped["stopped"] and -0.15 < stopped["fund_return"] <= -0.10
    half = T.run(trade, mk, {"size": 0.5})
    assert half["fund_return"] == pytest.approx(0.5 * 0.40 - 2 * T.TRADING_COST * 0.5, abs=1e-9)


def test_options_lose_at_most_the_premium():
    px = _toy_px(list(np.linspace(100, 130, 60)))
    trade = T.Trade(id="toy", title="t", fund="f", manager="m", period="p", region="Global", style="Volatility",
                    entry=px.index[1].strftime("%Y-%m-%d"), exit=px.index[50].strftime("%Y-%m-%d"),
                    legs=(T.Leg("^GSPC", -1, 1.0),), structure="options", budget=0.02, otm=0.1, tenor_days=42)
    r = T.run(trade, T.Market(px, trade))
    assert r["fund_return"] == pytest.approx(-0.02, abs=1e-6)      # puts expired worthless: the premium is lost
    assert r["max_dd"] >= -0.0201


def test_inverse_quoted_currency():
    # long USD/INR from 50 to 62.5: a dollar fund earns 1 - 50/62.5 = 20%
    assert T._leg_return(np.array([62.5]), 50.0, "INR=X")[0] == pytest.approx(0.2)
    assert T._leg_return(np.array([62.5]), 50.0, "GBPUSD=X")[0] == pytest.approx(0.25)


def test_every_trade_replays_on_simulated_market(px):
    rows = T.summary(px)
    assert len(rows) == len(T.CATALOGUE) and not any("error" in r for r in rows)
    by = {r["id"]: r for r in rows}
    # the simulated market passes through the real levels, so the famous winners win
    for tid in ("paulson-subprime", "tepper-banks", "soros-yen", "ackman-covid", "universa-2020", "senvest-gme", "hindenburg-adani"):
        assert by[tid]["fund_return"] > 0, tid
    assert by["universa-2020"]["multiple"] > 20 and by["ackman-covid"]["multiple"] > 10


def test_replay_payload_and_timing(px):
    d = T.replay(px, "paulson-gold")
    assert d["curve"]["dates"][0] == d["result"]["entry_date"] and len(d["curve"]["pnl"]) == len(d["curve"]["dates"])
    assert d["timing"]["entry"] and d["timing"]["exit"] and 0 <= d["timing"]["share_profitable"] <= 1
    later = T.replay(px, "paulson-gold", {"exit_shift": 450}, with_timing=False)
    assert later["result"]["exit_date"] > d["result"]["exit_date"]
    assert later["result"]["fund_return"] < d["result"]["fund_return"]       # holding gold into 2013 gave back gains
    opt = T.replay(px, "tepper-banks", {"structure": "options", "budget": 0.02}, with_timing=False)
    assert all(leg["option"] == "call" for leg in opt["result"]["legs"])
    with pytest.raises(ValueError):
        T.replay(px, "no-such-trade")


def test_trades_api(client):
    r = client.get("/api/trades")
    assert r.status_code == 200 and len(r.json()) == len(T.CATALOGUE)
    d = client.get("/api/trades/odey-brexit", params={"exit_shift": 70, "size": 2, "stop": 0.2})
    assert d.status_code == 200, d.text
    j = d.json()
    assert j["result"]["params"]["size"] == 2 and j["events"] and j["context"]["series"]
    assert client.get("/api/trades/odey-brexit", params={"structure": "bogus"}).status_code == 422
    assert client.get("/api/trades/nope").status_code == 400
