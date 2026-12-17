"""
trend.py
--------
Trend following (managed futures / "CTA") - part of the Quant desk.

How it makes money: markets trend - prices that have risen over the past
months tend to keep rising for a while, and falling ones keep falling,
because news is absorbed slowly, investors herd and big players adjust
positions gradually. A trend follower holds ~20 markets (stock indices,
government bonds, commodities, currencies), long the ones going up and short
the ones going down. Most trends are small and many signals fail; the money
comes from the few long trends - including crashes, where being short pays
("crisis alpha": trend funds made money in 2008 and 2022).

Method (time-series momentum, Moskowitz-Ooi-Pedersen 2012; Hurst-Ooi-
Pedersen 2017):
* signal per market = average of the signs of its 1-, 3- and 12-month
  returns: +1 (all up), +1/3, -1/3, -1 (all down);
* size each position inversely to its volatility, so a quiet bond market and
  a wild natural-gas market contribute similar risk;
* rebalance weekly, pay trading costs, and scale the whole book to a target
  volatility (10% a year) using its recent realised volatility.
"""

from __future__ import annotations


import numpy as np
import pandas as pd

from .. import universe as U
from . import stats as S

MARKETS = ["^GSPC", "^NDX", "^NSEI", "^N225", "^GDAXI", "^FTSE", "^HSI", "TLT", "IEF", "GLD", "SLV", "USO", "UNG",
           "DBA", "DBC", "EURUSD=X", "JPY=X", "GBPUSD=X", "AUDUSD=X", "INR=X"]
LOOKBACKS = {"1M": 21, "3M": 63, "12M": 252}
CRISES = [("2008 financial crisis", "2007-10-09", "2009-03-09"), ("2011 euro crisis", "2011-04-29", "2011-10-03"),
          ("2015-16 China slowdown", "2015-07-20", "2016-02-11"), ("Q4 2018 sell-off", "2018-09-20", "2018-12-24"),
          ("COVID crash", "2020-02-19", "2020-03-23"), ("2022 inflation bear market", "2022-01-03", "2022-10-12"),
          ("2025 tariff shock", "2025-02-19", "2025-04-08")]


def backtest(px: pd.DataFrame, target_vol: float = 0.10, cost_bps: float = 3.0) -> dict:
    cols = [c for c in MARKETS if c in px.columns]
    p = px[cols].ffill(limit=5)
    p = p[p.index >= p.dropna(how="all").index[0]]
    r = p.pct_change().fillna(0.0)
    lp = np.log(p)
    sig = sum(np.sign(lp - lp.shift(n)) for n in LOOKBACKS.values()) / len(LOOKBACKS)
    vol = S.ewma_vol(r.where(p.notna()), halflife=40)
    active = sig.notna() & vol.notna()
    n_active = active.sum(axis=1).replace(0, np.nan)
    raw = (sig * 0.40 / vol).where(active).div(n_active, axis=0).clip(-2, 2)
    fridays = raw.index.weekday == 4
    w = raw.copy()
    w.loc[~fridays] = np.nan                    # positions change once a week (on Fridays)
    w = w.ffill().fillna(0.0)
    contrib = w.shift(1).fillna(0) * r
    gross = contrib.sum(axis=1) - w.diff().abs().sum(axis=1) * cost_bps / 1e4
    lev = (target_vol / S.ewma_vol(gross, halflife=40)).shift(1).clip(0.2, 4.0)
    daily = (gross * lev).dropna()
    daily = daily[daily.index >= daily.index[0] + pd.Timedelta(days=400)]       # signals need a year of history
    contrib = contrib.mul(lev, axis=0).reindex(daily.index)
    monthly = (1 + daily).resample("ME").prod() - 1
    spx = px["^GSPC"].dropna() if "^GSPC" in px.columns else None
    mkt_m = S.monthly(spx).pct_change() if spx is not None else None
    # current positions (scaled to the book's leverage today)
    lev_now = float(lev.dropna().iloc[-1]) if lev.notna().any() else 1.0
    w_now = w.iloc[-1] * lev_now
    positions = []
    for c in cols:
        s = p[c].dropna()
        if len(s) < 260:
            continue
        inst = U.BY_SYMBOL[c]
        rets = {k: float(s.iloc[-1] / s.iloc[-1 - n] - 1) for k, n in LOOKBACKS.items()}
        last_year = contrib[c][contrib.index >= contrib.index[-1] - pd.Timedelta(days=365)].sum()
        positions.append({"symbol": c, "name": inst.name, "asset_class": inst.asset_class,
                          "signal": float(sig[c].iloc[-1]), "weight": float(w_now[c]),
                          "vol": float(vol[c].iloc[-1]), **{f"r{k}": v for k, v in rets.items()},
                          "contrib_1y": float(last_year)})
    classes = {}
    for c in cols:
        ac = U.BY_SYMBOL[c].asset_class
        classes.setdefault(ac, []).append(c)
    by_year = {}
    for ac, cs in classes.items():
        yr = contrib[cs].sum(axis=1).groupby(contrib.index.year).sum()
        by_year[ac] = {str(y): float(v) for y, v in yr.items()}
    crises = []
    for name, a, b in CRISES:
        seg = daily[(daily.index > a) & (daily.index <= b)]
        if len(seg) < 5:
            continue
        row = {"name": name, "from": a, "to": b, "trend": float((1 + seg).prod() - 1)}
        for sym in ("^GSPC", "^NSEI"):
            s = px[sym].dropna() if sym in px.columns else None
            if s is not None:
                aa, bb = s[s.index <= a], s[s.index <= b]
                row[sym] = float(bb.iloc[-1] / aa.iloc[-1] - 1) if len(aa) and len(bb) else None
        crises.append(row)
    net = {ac: float(w_now[cs].sum()) for ac, cs in classes.items()}
    spx_curve = None
    if mkt_m is not None:
        mm = mkt_m.copy()
        mm.index = mm.index.to_period("M").to_timestamp("M")
        mm = mm.groupby(level=0).sum().reindex(monthly.index).fillna(0.0)
        spx_curve = S.series_payload((1 + mm).cumprod(), 4)
    return {"daily": daily, "monthly": monthly, "perf": S.performance(monthly, "M"), "spx_curve": spx_curve,
            "spx_perf": S.performance(mm, "M") if mkt_m is not None else {},
            "alpha_beta": S.alpha_beta(monthly, mkt_m, "M") if mkt_m is not None else {},
            "curve": S.series_payload((1 + monthly).cumprod(), 4),
            "positions": positions, "by_year": by_year, "crises": crises, "net_by_class": net,
            "leverage_now": lev_now, "gross_now": float(w_now.abs().sum()), "target_vol": target_vol,
            "years": S.calendar_years(monthly)}
