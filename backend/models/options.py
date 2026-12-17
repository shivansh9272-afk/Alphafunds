"""
options.py
----------
The Options & Volatility desk.

How it makes money: an option is insurance. Like an insurer, the seller of
options collects a premium that is, on average, a little more than the
damage it pays out - because buyers (pension funds, banks, anyone hedging a
portfolio) pay up for protection. That gap is the "variance risk premium":
implied volatility (the price of options, measured by VIX for the S&P 500
and India VIX for the NIFTY 50) is usually higher than the volatility that
then happens.

The catch: the seller earns small amounts most months and loses big in
crashes (October 2008, February 2018, March 2020). A volatility desk lives
or dies by sizing, hedging and tail protection.

What is computed:
* Black-Scholes prices and Greeks (delta, gamma, vega, theta, rho);
* implied vs realised volatility and the variance risk premium over time;
* option-implied probabilities of big moves vs how often they happened;
* backtests (priced with each month's VIX - an approximation, since the
  full option price history is not free): selling a 1-month at-the-money
  straddle (naked and delta-hedged daily) and buying 10% out-of-the-money
  puts as crash insurance.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import stats as S

VOL_INDEX = {"US": ("^GSPC", "^VIX"), "IN": ("^NSEI", "^INDIAVIX")}
ATM_FACTOR = 0.92        # at-the-money implied vol is usually a bit below VIX (VIX includes the skew)
OTM_PUT_FACTOR = 1.25    # 10% out-of-the-money puts trade at a higher implied vol (the "skew")
IN_RATE = 0.065          # Indian short rate when no series is available


# ------------------------------------------------------------- Black-Scholes
def bs(S0: float, K: float, T: float, r: float, sigma: float, kind: str = "call", q: float = 0.0) -> dict:
    """Black-Scholes(-Merton) price and Greeks of a European option.
    T in years, rates and volatility as decimals. Theta per calendar day,
    vega and rho per 1 percentage point."""
    if T <= 0 or sigma <= 0:
        intrinsic = max(0.0, S0 - K) if kind == "call" else max(0.0, K - S0)
        return {"price": intrinsic, "delta": float(kind == "call" and S0 > K) - float(kind == "put" and S0 < K),
                "gamma": 0.0, "vega": 0.0, "theta": 0.0, "rho": 0.0}
    sq = math.sqrt(T)
    d1 = (math.log(S0 / K) + (r - q + 0.5 * sigma ** 2) * T) / (sigma * sq)
    d2 = d1 - sigma * sq
    N, n = S.norm_cdf, S.norm_pdf
    df, dq = math.exp(-r * T), math.exp(-q * T)
    if kind == "call":
        price = S0 * dq * N(d1) - K * df * N(d2)
        delta = dq * N(d1)
        theta = (-S0 * dq * n(d1) * sigma / (2 * sq) - r * K * df * N(d2) + q * S0 * dq * N(d1)) / 365
        rho = K * T * df * N(d2) / 100
    else:
        price = K * df * N(-d2) - S0 * dq * N(-d1)
        delta = -dq * N(-d1)
        theta = (-S0 * dq * n(d1) * sigma / (2 * sq) + r * K * df * N(-d2) - q * S0 * dq * N(-d1)) / 365
        rho = -K * T * df * N(-d2) / 100
    return {"price": price, "delta": delta, "gamma": dq * n(d1) / (S0 * sigma * sq),
            "vega": S0 * dq * n(d1) * sq / 100, "theta": theta, "rho": rho, "d1": d1, "d2": d2}


def implied_prob_below(S0: float, level: float, T: float, sigma: float, r: float = 0.0) -> float:
    """Risk-neutral probability (lognormal) that the price ends below `level`."""
    if T <= 0 or sigma <= 0:
        return float(level > S0)
    d2 = (math.log(S0 / level) + (r - 0.5 * sigma ** 2) * T) / (sigma * math.sqrt(T))
    return S.norm_cdf(-d2)


def _rate_series(px: pd.DataFrame, market: str) -> pd.Series:
    if market == "US" and "^IRX" in px.columns:
        return (px["^IRX"].ffill() / 100).clip(lower=0)
    return pd.Series(IN_RATE, index=px.index)


# ------------------------------------------------------------ vol dashboard
def vol_analysis(px: pd.DataFrame, market: str, years: int = 10) -> dict:
    idx_sym, vix_sym = VOL_INDEX[market]
    d = px[[idx_sym, vix_sym]].dropna()
    s, vix = d[idx_sym], d[vix_sym]
    r = np.log(s).diff()
    realised = r.rolling(21).std() * math.sqrt(252) * 100
    forward = realised.shift(-21)                        # what volatility then turned out to be
    vrp = (vix - forward).dropna()
    T = 21 / 252
    S0, v0 = float(s.iloc[-1]), float(vix.iloc[-1]) / 100
    move = S0 * v0 * math.sqrt(T)
    fwd21 = (s.shift(-21) / s - 1).dropna()
    probs = []
    for lvl in (-0.10, -0.05, 0.05, 0.10):
        imp = implied_prob_below(S0, S0 * (1 + lvl), T, v0 * ATM_FACTOR) if lvl < 0 else \
            1 - implied_prob_below(S0, S0 * (1 + lvl), T, v0 * ATM_FACTOR)
        hist = float((fwd21 < lvl).mean()) if lvl < 0 else float((fwd21 > lvl).mean())
        probs.append({"move": lvl, "implied": imp, "historical": hist})
    w = S.weekly(pd.concat([vix, realised, forward], axis=1, sort=True, keys=["implied", "realised", "forward"]))
    w = w[w.index >= w.index[-1] - pd.Timedelta(days=int(years * 365.25))]
    pct = float((vix < vix.iloc[-1]).mean())
    by_year = {str(y): float(g.mean()) for y, g in vrp.groupby(vrp.index.year)}
    return {
        "market": market, "index": idx_sym, "vix_symbol": vix_sym, "as_of": s.index[-1].strftime("%Y-%m-%d"),
        "since": vix.index[0].strftime("%Y-%m-%d"),
        "level": S0, "vix": float(vix.iloc[-1]), "realised": float(realised.iloc[-1]),
        "premium_now": float(vix.iloc[-1] - realised.iloc[-1]), "vix_percentile": pct,
        "vrp_mean": float(vrp.mean()), "vrp_positive": float((vrp > 0).mean()), "vrp_by_year": by_year,
        "move_1m": move, "move_1m_pct": move / S0, "probs": probs,
        "series": {"dates": [x.strftime("%Y-%m-%d") for x in w.index],
                   **{k: [None if pd.isna(v) else round(float(v), 2) for v in w[k].values] for k in w.columns}},
    }


# --------------------------------------------------------------- backtests
def strategies(px: pd.DataFrame, market: str) -> dict:
    """Monthly P&L (per $1 of notional) of three classic volatility trades."""
    idx_sym, vix_sym = VOL_INDEX[market]
    d = px[[idx_sym, vix_sym]].dropna()
    rates = _rate_series(px, market).reindex(d.index).ffill().fillna(0.03)
    s = d[idx_sym].to_numpy()
    v = d[vix_sym].to_numpy() / 100
    dates = d.index
    H = 21
    T = H / 252
    rows = []
    for i in range(0, len(s) - H, H):
        S0, iv, r = s[i], v[i] * ATM_FACTOR, float(rates.iloc[i])
        K = S0
        c, p = bs(S0, K, T, r, iv, "call"), bs(S0, K, T, r, iv, "put")
        premium = c["price"] + p["price"]
        ST = s[i + H]
        payoff = abs(ST - K)
        naked = (premium - payoff) / S0
        # delta-hedged: hold the straddle's delta in the index each day, so only volatility is left
        hedge = 0.0
        for j in range(H):
            tau = (H - j) / 252
            cj, pj = bs(s[i + j], K, tau, r, iv, "call"), bs(s[i + j], K, tau, r, iv, "put")
            hedge += (cj["delta"] + pj["delta"]) * (s[i + j + 1] - s[i + j])
        hedged = naked + hedge / S0
        Kp = 0.9 * S0
        put = bs(S0, Kp, T, r, iv * OTM_PUT_FACTOR / ATM_FACTOR, "put")
        tail = (max(0.0, Kp - ST) - put["price"]) / S0
        rows.append({"date": dates[i + H], "start": dates[i], "premium": premium / S0, "move": (ST / S0 - 1),
                     "short_straddle": naked, "hedged_straddle": hedged, "tail_hedge": tail, "iv": iv})
    df = pd.DataFrame(rows).set_index("date")
    out = {"market": market, "index": idx_sym, "months": int(len(df))}
    for col, label in (("short_straddle", "Sell 1-month at-the-money straddle"),
                       ("hedged_straddle", "Sell straddle, delta-hedged daily"),
                       ("tail_hedge", "Buy 10% out-of-the-money puts")):
        x = df[col]
        worst = x.nsmallest(5)
        out[col] = {"label": label, "mean": float(x.mean()), "hit": float((x > 0).mean()),
                    "worst": [{"date": k.strftime("%Y-%m"), "pnl": float(vv)} for k, vv in worst.items()],
                    "best": float(x.max()), "total": float(x.sum()),
                    "sharpe": float(x.mean() / x.std() * math.sqrt(12)) if x.std() > 0 else None,
                    "skew": float(x.skew())}
    out["avg_premium"] = float(df["premium"].mean())
    out["series"] = {"dates": [x.strftime("%Y-%m-%d") for x in df.index],
                     **{c: [round(float(v), 5) for v in df[c].values]
                        for c in ("short_straddle", "hedged_straddle", "tail_hedge", "premium", "move")}}
    out["frame"] = df
    return out


def desk_book(px: pd.DataFrame, straddle_notional: float = 0.5, put_notional: float = 0.5) -> pd.Series:
    """Monthly returns of the desk's book for the model fund: sells delta-hedged
    straddles on half its capital and spends part of the premium on crash puts,
    half in the US, half in India."""
    parts = []
    for m in ("US", "IN"):
        try:
            f = strategies(px, m)["frame"]
        except Exception:
            continue
        x = straddle_notional * f["hedged_straddle"] + put_notional * f["tail_hedge"]
        x.index = x.index.to_period("M").to_timestamp("M")
        parts.append(x.groupby(level=0).sum())
    if not parts:
        return pd.Series(dtype=float)
    return pd.concat(parts, axis=1, sort=True).mean(axis=1, skipna=True)
