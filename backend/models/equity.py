"""
equity.py
---------
The Long/Short Equity desk.

How it makes money: every month, rank the stocks by "factors" that have
historically predicted next month's relative returns; buy the best-ranked,
sell short the worst-ranked, in equal dollar amounts. The market's ups and
downs cancel out (the book is "market neutral"); what is left is the spread
between winners and losers - alpha. A small spread, earned with leverage
across many stocks and many months, is the business model.

Factors (all computable from prices, so they can be tested honestly on
history - see README for why value/quality need paid point-in-time data):

* momentum   12-month return excluding the latest month (winners keep winning)
* value      5-year reversal proxy: the return from 5 to 1 years ago, inverted
             (long-run losers tend to be cheap and recover)
* low_vol    lower daily volatility over the past year (calm stocks have
             historically given better risk-adjusted returns)
* reversal   last month's return, inverted (very short-term overreaction)

Each month the factor values are turned into cross-sectional z-scores
(optionally within each sector, so the book doesn't simply bet on sectors),
combined with the user's weights, and the top / bottom fraction becomes the
long / short book. Costs, short-borrow fees and turnover are charged.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .. import universe as U
from . import stats as S

FACTORS = {
    "momentum": "Momentum: 12-month winners minus losers (skipping the last month)",
    "value": "Value (proxy): long-run losers - 5-to-1-year reversal",
    "low_vol": "Low volatility: calm stocks over jumpy ones",
    "reversal": "Short-term reversal: last month's losers bounce",
}
DEFAULT_WEIGHTS = {"momentum": 0.5, "value": 0.2, "low_vol": 0.3, "reversal": 0.0}
COSTS = {"US": 5.0, "IN": 12.0}          # one-way trading cost, basis points
BORROW = {"US": 0.005, "IN": 0.02}        # yearly fee for borrowing shares to short


def _z(df: pd.DataFrame, groups: pd.Series | None = None) -> pd.DataFrame:
    """Cross-sectional z-score each row (month), winsorised at +-3."""
    x = df.copy()
    if groups is not None:
        for g in groups.unique():
            cols = groups.index[groups == g]
            cols = [c for c in cols if c in x.columns]
            if len(cols) >= 3:
                x[cols] = x[cols].sub(x[cols].mean(axis=1), axis=0)
    z = x.sub(x.mean(axis=1), axis=0).div(x.std(axis=1).replace(0, np.nan), axis=0)
    return z.clip(-3, 3)


def factor_panels(daily: pd.DataFrame, sector_neutral: bool = False) -> dict[str, pd.DataFrame]:
    """Month-end z-scores of each factor (months x stocks)."""
    m = S.monthly(daily)
    sectors = pd.Series({c: U.BY_SYMBOL[c].sector for c in daily.columns}) if sector_neutral else None
    raw = {
        "momentum": m.shift(1) / m.shift(12) - 1,
        "value": -(m.shift(12) / m.shift(60) - 1),
        "low_vol": -S.monthly(np.log(daily).diff().rolling(252, min_periods=200).std()),
        "reversal": -(m / m.shift(1) - 1),
    }
    return {k: _z(v.where(m.notna()), sectors) for k, v in raw.items()}


def _composite(panels: dict, weights: dict) -> pd.DataFrame:
    num = None
    den = None
    for k, w in weights.items():
        if w == 0 or k not in panels:
            continue
        z = panels[k]
        num = z.fillna(0) * w if num is None else num + z.fillna(0) * w
        d = z.notna() * abs(w)
        den = d if den is None else den + d
    if num is None:
        raise ValueError("give at least one factor a weight")
    score = num / den.replace(0, np.nan)
    return score


def backtest(daily: pd.DataFrame, index: pd.Series, market: str, weights: dict | None = None,
             quantile: float = 0.2, sector_neutral: bool = True, beta_neutral: bool = True,
             cost_bps: float | None = None) -> dict:
    """Monthly long/short book: returns, statistics, factor research and today's book."""
    weights = {k: float(v) for k, v in (weights or DEFAULT_WEIGHTS).items() if k in FACTORS}
    quantile = float(min(0.4, max(0.05, quantile)))
    cost = (COSTS[market] if cost_bps is None else float(cost_bps)) / 1e4
    borrow = BORROW[market]
    panels = factor_panels(daily, sector_neutral)
    score = _composite(panels, weights)
    m = S.monthly(daily)
    fwd = (m.shift(-1) / m - 1)                       # next month's simple return (known only afterwards)
    d_ret = np.log(daily).diff()
    idx_ret = np.log(index).diff().reindex(d_ret.index)
    # 1-year betas at each month end (for beta-neutral books and the exposure report)
    cov = d_ret.rolling(252, min_periods=150).cov(idx_ret)
    var = idx_ret.rolling(252, min_periods=150).var()
    betas = S.monthly(cov.div(var, axis=0))

    book_r, long_r, short_r, turns, net, gross_beta, short_g = [], [], [], [], [], [], []
    prev = pd.Series(dtype=float)
    dates = []
    holdings = {}
    for t in score.index:
        s = score.loc[t].dropna()
        valid = s.index[fwd.loc[t, s.index].notna()] if t in fwd.index else []
        if len(s) < 15:
            continue
        k = max(2, int(round(len(s) * quantile)))
        order = s.sort_values()
        longs, shorts = order.index[-k:], order.index[:k]
        w = pd.Series(0.0, index=s.index)
        w[longs] = 1.0 / k
        w[shorts] = -1.0 / k
        b = betas.loc[t].reindex(s.index) if t in betas.index else pd.Series(np.nan, index=s.index)
        if beta_neutral:
            bl = (w[longs] * b[longs]).sum(skipna=True)
            bs = (-w[shorts] * b[shorts]).sum(skipna=True)
            if bl > 0 and bs > 0:
                w[shorts] *= float(np.clip(bl / bs, 0.5, 2.0))
        holdings[t] = w
        if not len(valid) or t == score.index[-1]:
            continue
        r_next = fwd.loc[t, w.index].fillna(0)
        turn = float(w.sub(prev.reindex(w.index).fillna(0)).abs().sum() + prev.drop(w.index, errors="ignore").abs().sum())
        gross_short = float(-w[w < 0].sum())
        lr = float((w[w > 0] * r_next[w > 0]).sum())
        sr = float((w[w < 0] * r_next[w < 0]).sum())
        book_r.append(lr + sr - turn * cost - gross_short * borrow / 12)
        long_r.append(float(r_next[longs].mean()))
        short_r.append(float(r_next[shorts].mean()))
        turns.append(turn)
        short_g.append(gross_short)
        net.append(float(w.sum()))
        gross_beta.append(float((w * b.fillna(1.0)).sum()))
        dates.append(t)
        prev = w
    if len(dates) < 24:
        raise ValueError("not enough history for a long/short backtest")
    # label each month's return with the month it was earned in
    lab = pd.DatetimeIndex([fwd.index[fwd.index.get_loc(d) + 1] for d in dates])
    book = pd.Series(book_r, index=lab)
    mkt_m = S.monthly(index).pct_change().reindex(lab)
    longs_m, shorts_m = pd.Series(long_r, index=lab), pd.Series(short_r, index=lab)

    # factor research: spreads and information coefficients
    research = {}
    for f, z in panels.items():
        spread, ics = [], []
        for t in z.index:
            zz = z.loc[t].dropna()
            if len(zz) < 15 or t not in fwd.index:
                continue
            rr = fwd.loc[t, zz.index]
            ok = rr.notna()
            if ok.sum() < 15:
                continue
            zz, rr = zz[ok], rr[ok]
            k = max(2, int(round(len(zz) * 0.2)))
            o = zz.sort_values()
            spread.append((fwd.index[fwd.index.get_loc(t) + 1], float(rr[o.index[-k:]].mean() - rr[o.index[:k]].mean())))
            ics.append(float(zz.rank().corr(rr.rank())))
        sp = pd.Series(dict(spread)).sort_index()
        ic = np.array(ics)
        research[f] = {
            "label": FACTORS[f], "weight": weights.get(f, 0.0),
            "ic_mean": float(ic.mean()) if len(ic) else None,
            "ic_t": float(ic.mean() / ic.std() * math.sqrt(len(ic))) if len(ic) > 2 and ic.std() > 0 else None,
            "ic_hit": float((ic > 0).mean()) if len(ic) else None,
            "spread": S.performance(sp, "M"), "curve": S.series_payload((1 + sp).cumprod(), 4),
        }

    perf = S.performance(book, "M")
    ab = S.alpha_beta(book, mkt_m, "M")
    # where the money came from: longs vs the market, the market vs shorts
    excess_long = float((longs_m - mkt_m).mean() * 12)
    excess_short = float((mkt_m - shorts_m).mean() * 12)
    cur_t = max(holdings)
    w_now = holdings[cur_t]
    s_now = score.loc[cur_t]
    b_now = betas.loc[cur_t].reindex(w_now.index) if cur_t in betas.index else pd.Series(np.nan, index=w_now.index)
    last_px = daily.ffill().iloc[-1]
    m1 = (m.iloc[-1] / m.iloc[-2] - 1) if len(m) > 2 else pd.Series(dtype=float)

    def pos(sym):
        inst = U.BY_SYMBOL[sym]
        return {"symbol": sym, "ticker": U.short(sym), "name": inst.name, "sector": inst.sector,
                "weight": float(w_now[sym]), "score": float(s_now.get(sym, np.nan)),
                "beta": float(b_now.get(sym, np.nan)), "price": float(last_px.get(sym, np.nan)),
                "m1": float(m1.get(sym, np.nan)),
                "z": {f: float(panels[f].loc[cur_t].get(sym, np.nan)) for f in panels}}
    longs_now = [pos(s) for s in w_now[w_now > 0].sort_values(ascending=False).index]
    shorts_now = [pos(s) for s in w_now[w_now < 0].sort_values().index]
    sec = {}
    for sym, wt in w_now[w_now != 0].items():
        sec.setdefault(U.BY_SYMBOL[sym].sector, 0.0)
        sec[U.BY_SYMBOL[sym].sector] += float(wt)
    return {
        "market": market, "weights": weights, "quantile": quantile, "sector_neutral": sector_neutral,
        "beta_neutral": beta_neutral, "cost_bps": cost * 1e4, "borrow": borrow,
        "monthly": book, "market_monthly": mkt_m,
        "perf": perf, "market_perf": S.performance(mkt_m.dropna(), "M"), "alpha_beta": ab,
        "curves": {"book": S.series_payload((1 + book).cumprod(), 4),
                   "market": S.series_payload((1 + mkt_m.fillna(0)).cumprod(), 4),
                   "longs": S.series_payload((1 + longs_m).cumprod(), 4),
                   "shorts": S.series_payload((1 + shorts_m).cumprod(), 4)},
        "years": S.calendar_years(book), "market_years": S.calendar_years(mkt_m.dropna()),
        "decomposition": {"long_vs_market": excess_long, "market_vs_short": excess_short,
                          "costs": float(np.mean(turns) * cost * 12), "borrow": float(np.mean(short_g) * borrow),
                          "avg_turnover": float(np.mean(turns)), "avg_net": float(np.mean(net)),
                          "avg_beta": float(np.mean(gross_beta))},
        "research": research,
        "book": {"as_of": daily.index[-1].strftime("%Y-%m-%d"), "longs": longs_now, "shorts": shorts_now,
                 "gross": float(w_now.abs().sum()), "net": float(w_now.sum()),
                 "beta": float((w_now * b_now.fillna(1.0)).sum()),
                 "sectors": dict(sorted(sec.items(), key=lambda kv: kv[1]))},
        "universe": int(daily.shape[1]),
    }
