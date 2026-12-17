"""
pairs.py
--------
Statistical arbitrage: pairs trading (part of the Quant desk).

How it makes money: two companies driven by the same business (Coca-Cola and
PepsiCo, HDFC Bank and ICICI Bank) wander apart and come back together. When
the gap between them is unusually wide, buy the cheap one and short the
expensive one; close when the gap is back to normal. Market moves cancel out;
the profit is the gap closing. Many small, uncorrelated bets add up.

The statistics:
* Engle-Granger cointegration test: regress log price A on log price B
  (A = c + h B + gap); if the gap is mean-reverting (an augmented
  Dickey-Fuller test rejects a random walk), the pair is cointegrated.
  Critical values (two variables, with constant): 1% -3.90, 5% -3.34,
  10% -3.04 (MacKinnon).
* Half-life: how many days the gap takes to close halfway (from an AR(1)
  fit) - too slow ties up capital, too fast is noise.
* z-score: today's gap in standard deviations. Enter at |z| > 2, exit at 0,
  stop-loss at |z| > 4 (the relationship may have broken).

The backtest is walk-forward: pairs are chosen and parameters estimated on
one year of data, then traded on the following six months only - the honest
way to test, because a pair that looks perfect in hindsight often isn't.
"""

from __future__ import annotations

import math
from itertools import combinations

import numpy as np
import pandas as pd

from .. import universe as U
from . import stats as S

CRIT = [(-3.90, "1%"), (-3.34, "5%"), (-3.04, "10%")]
COSTS = {"US": 5.0, "IN": 12.0}


def engle_granger(a: np.ndarray, b: np.ndarray) -> dict:
    """Cointegration test of log prices a, b (same length, no NaN)."""
    X = np.column_stack([np.ones(len(b)), b])
    coef, *_ = np.linalg.lstsq(X, a, rcond=None)
    e = a - X @ coef
    de = np.diff(e)
    lag = de[:-1]
    y = de[1:]
    Z = np.column_stack([e[1:-1], lag])
    g, *_ = np.linalg.lstsq(Z, y, rcond=None)
    res = y - Z @ g
    s2 = res @ res / max(1, len(y) - 2)
    cov = s2 * np.linalg.pinv(Z.T @ Z)
    t = g[0] / math.sqrt(max(cov[0, 0], 1e-18))
    rho = 1 + g[0]
    rho1 = float(np.corrcoef(e[1:], e[:-1])[0, 1])
    hl = -math.log(2) / math.log(rho1) if 0 < rho1 < 1 else float("inf")
    level = next((lab for crit, lab in CRIT if t < crit), None)
    return {"t": float(t), "level": level, "hedge": float(coef[1]), "const": float(coef[0]),
            "mean": float(e.mean()), "std": float(e.std()), "half_life": float(hl), "rho": float(rho), "resid": e}


def candidates(market: str) -> list[tuple[str, str]]:
    by = {}
    for i in U.stocks(market):
        by.setdefault(i.sector, []).append(i.symbol)
    return [p for syms in by.values() for p in combinations(sorted(syms), 2)]


def scan(px: pd.DataFrame, market: str, lookback: int = 504) -> list[dict]:
    """Rank same-sector pairs by how strongly they are cointegrated now."""
    lp = np.log(px)
    out = []
    for a, b in candidates(market):
        if a not in lp.columns or b not in lp.columns:
            continue
        d = lp[[a, b]].dropna().iloc[-lookback:]
        if len(d) < lookback * 0.9:
            continue
        corr = float(d[a].diff().corr(d[b].diff()))
        if corr < 0.3:
            continue
        eg = engle_granger(d[a].to_numpy(), d[b].to_numpy())
        z = (eg["resid"][-1] - eg["mean"]) / eg["std"] if eg["std"] > 0 else 0.0
        out.append({"a": a, "b": b, "ta": U.short(a), "tb": U.short(b), "sector": U.BY_SYMBOL[a].sector,
                    "corr": corr, "t": eg["t"], "level": eg["level"], "hedge": eg["hedge"],
                    "half_life": eg["half_life"], "z": float(z), "signal": _signal_text(z, U.short(a), U.short(b))})
    out.sort(key=lambda r: r["t"])
    return out


def _signal_text(z: float, a: str, b: str) -> str:
    if z > 2:
        return f"Gap wide: short {a}, buy {b}"
    if z < -2:
        return f"Gap wide: buy {a}, short {b}"
    return "No trade (gap normal)"


def _trade_pair(la: pd.Series, lb: pd.Series, eg: dict, ra: pd.Series, rb: pd.Series, cost: float,
                entry: float = 2.0, exit_: float = 0.0, stop: float = 4.0) -> tuple[pd.Series, list[dict]]:
    """Daily P&L (per $1 gross) of trading one pair with fixed parameters."""
    z = ((la - eg["const"] - eg["hedge"] * lb) - eg["mean"]) / eg["std"]
    h = abs(eg["hedge"])
    wa, wb = 1 / (1 + h), h / (1 + h)
    pos = 0
    blocked = False
    pnl = np.zeros(len(z))
    trades = []
    open_t = None
    acc = 0.0
    zs, ras, rbs = z.to_numpy(), ra.to_numpy(), rb.to_numpy()
    for t in range(len(zs)):
        if t > 0 and pos != 0:                       # yesterday's position earns today's return
            day = pos * (wa * ras[t] - wb * rbs[t])
            pnl[t] += day
            acc += day
        zt = zs[t]
        new = pos
        reason = None
        if pos == 0 and not blocked:
            if zt > entry:
                new = -1
            elif zt < -entry:
                new = 1
        elif pos == 1 and (zt >= exit_ or zt < -stop):
            new, reason = 0, "converged" if zt >= exit_ else "stop-loss"
        elif pos == -1 and (zt <= -exit_ or zt > stop):
            new, reason = 0, "converged" if zt <= -exit_ else "stop-loss"
        if new != pos:
            pnl[t] -= abs(new - pos) * cost
            acc -= abs(new - pos) * cost
            if pos == 0:
                open_t, acc = t, -cost
            else:
                trades.append({"open": z.index[open_t].strftime("%Y-%m-%d"), "close": z.index[t].strftime("%Y-%m-%d"),
                               "side": "long A / short B" if pos == 1 else "short A / long B",
                               "days": int(t - open_t), "pnl": float(acc), "exit": reason})
                if reason == "stop-loss":
                    blocked = True
            pos = new
    if pos != 0 and open_t is not None:
        trades.append({"open": z.index[open_t].strftime("%Y-%m-%d"), "close": z.index[-1].strftime("%Y-%m-%d"),
                       "side": "long A / short B" if pos == 1 else "short A / long B",
                       "days": int(len(zs) - 1 - open_t), "pnl": float(acc), "exit": "window end"})
    return pd.Series(pnl, index=z.index), trades


def backtest(px: pd.DataFrame, market: str, formation: int = 252, trading: int = 126, top: int = 10) -> dict:
    """Walk-forward pairs trading: pick pairs on a year, trade the next half-year."""
    cost = COSTS[market] / 1e4
    lp = np.log(px)
    sr = px.pct_change()
    pairs = [(a, b) for a, b in candidates(market) if a in px.columns and b in px.columns]
    days = px.dropna(how="all").index
    daily = pd.Series(0.0, index=days)
    trades = []
    windows = []
    lp = lp.reindex(days)
    arr = lp.to_numpy()
    col = {c: i for i, c in enumerate(lp.columns)}
    start = formation
    while start + 20 < len(days):
        t_idx = days[start:start + trading]
        F = arr[start - formation:start]
        ok = ~np.isnan(F).any(axis=0)                     # stocks with a full year of prices
        keep = np.flatnonzero(ok)
        R = np.diff(F[:, keep], axis=0)
        C = np.corrcoef(R.T) if len(keep) > 1 else np.zeros((len(keep), len(keep)))
        pos = {j: k for k, j in enumerate(keep)}
        picks = []
        for a, b in pairs:
            ia, ib = col[a], col[b]
            if not (ok[ia] and ok[ib]) or C[pos[ia], pos[ib]] < 0.5:   # same-sector AND moving together
                continue
            eg = engle_granger(F[:, ia], F[:, ib])
            if eg["t"] < -3.34 and 2 <= eg["half_life"] <= 60:
                picks.append((eg["t"], a, b, eg))
        picks.sort(key=lambda x: x[0])
        picks = picks[:top]
        for _, a, b, eg in picks:
            seg = lp.loc[t_idx, [a, b]].ffill()
            if seg.isna().any().any():
                continue
            pnl, tr = _trade_pair(seg[a], seg[b], eg, sr.loc[t_idx, a].fillna(0), sr.loc[t_idx, b].fillna(0), cost)
            daily.loc[t_idx] += pnl.to_numpy() / top
            for x in tr:
                x.update(a=U.short(a), b=U.short(b))
            trades += tr
        windows.append({"from": t_idx[0].strftime("%Y-%m-%d"), "to": t_idx[-1].strftime("%Y-%m-%d"), "pairs": len(picks),
                        "names": [f"{U.short(a)}/{U.short(b)}" for _, a, b, _ in picks[:5]]})
        start += trading
    daily = daily[daily.index >= days[formation]]
    monthly = (1 + daily).resample("ME").prod() - 1
    pnl = np.array([t["pnl"] for t in trades]) if trades else np.array([])
    return {"daily": daily, "monthly": monthly, "perf": S.performance(monthly, "M"),
            "trades": trades[-60:], "n_trades": len(trades),
            "win_rate": float((pnl > 0).mean()) if len(pnl) else None,
            "avg_days": float(np.mean([t["days"] for t in trades])) if trades else None,
            "avg_pnl": float(pnl.mean()) if len(pnl) else None,
            "stops": int(sum(1 for t in trades if t["exit"] == "stop-loss")),
            "windows": windows[-12:], "n_windows": len(windows), "top": top}


def detail(px: pd.DataFrame, a: str, b: str, lookback: int = 504, market: str = "US") -> dict:
    """One pair over the last two years: prices, gap z-score, signals (in-sample illustration)."""
    d = np.log(px[[a, b]]).dropna().iloc[-lookback:]
    if len(d) < 120:
        raise ValueError("not enough common history for this pair")
    eg = engle_granger(d[a].to_numpy(), d[b].to_numpy())
    z = (pd.Series(eg["resid"], index=d.index) - eg["mean"]) / eg["std"]
    sr = px[[a, b]].pct_change().reindex(d.index).fillna(0)
    pnl, trades = _trade_pair(d[a], d[b], eg, sr[a], sr[b], COSTS[market] / 1e4)
    norm = np.exp(d - d.iloc[0]) * 100
    return {"a": a, "b": b, "ta": U.short(a), "tb": U.short(b), "name_a": U.name(a), "name_b": U.name(b),
            "test": {k: v for k, v in eg.items() if k != "resid"}, "z_now": float(z.iloc[-1]),
            "signal": _signal_text(float(z.iloc[-1]), U.short(a), U.short(b)),
            "dates": [x.strftime("%Y-%m-%d") for x in d.index],
            "norm_a": [round(float(v), 3) for v in norm[a]], "norm_b": [round(float(v), 3) for v in norm[b]],
            "z": [round(float(v), 3) for v in z], "pnl": S.series_payload((1 + pnl).cumprod(), 4),
            "trades": trades, "corr": float(d[a].diff().corr(d[b].diff()))}
