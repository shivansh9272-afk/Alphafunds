"""
stats.py
--------
The statistics every desk shares.

* Returns: log returns add up over time (a week = sum of its days), simple
  returns add up across positions (a portfolio = weighted sum). Both are used,
  each where it is correct.
* `ols`: least-squares regression with Newey-West standard errors, which
  stay honest when returns are autocorrelated or their volatility changes
  (both true for markets).
* `performance`: the numbers a fund reports - CAGR, volatility, Sharpe and
  Sortino ratios, maximum drawdown, hit rate, best and worst periods.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

PERIODS = {"D": 252, "W": 52, "M": 12}


def log_returns(px: pd.DataFrame | pd.Series) -> pd.DataFrame | pd.Series:
    return np.log(px).diff()


def weekly(px: pd.DataFrame | pd.Series) -> pd.DataFrame | pd.Series:
    """Friday closes (the latest week ends on the last available day). Weekly
    data lines up markets that close at different times (Brent settles after
    the NSE has closed) and smooths out daily noise."""
    w = px.resample("W-FRI").last()
    if len(w) and len(px) and w.index[-1] > px.index[-1]:
        w.index = w.index[:-1].append(pd.DatetimeIndex([px.index[-1]]))
    return w


def monthly(px: pd.DataFrame | pd.Series) -> pd.DataFrame | pd.Series:
    m = px.resample("ME").last()
    if len(m) and len(px) and m.index[-1] > px.index[-1]:
        m.index = m.index[:-1].append(pd.DatetimeIndex([px.index[-1]]))
    return m


# ------------------------------------------------------------------ regression
def ols(y: np.ndarray, X: np.ndarray, add_const: bool = True, hac_lags: int | None = None) -> dict:
    """y = a + X b + e. Returns coefficients, standard errors (Newey-West if
    hac_lags), t-statistics, R-squared and residuals."""
    y = np.asarray(y, float)
    X = np.asarray(X, float)
    if X.ndim == 1:
        X = X[:, None]
    if add_const:
        X = np.column_stack([np.ones(len(y)), X])
    n, k = X.shape
    if n <= k + 2:
        return {"coef": np.full(k, np.nan), "se": np.full(k, np.nan), "t": np.full(k, np.nan), "r2": np.nan,
                "resid": np.full(n, np.nan), "n": n}
    xtx_inv = np.linalg.pinv(X.T @ X)
    b = xtx_inv @ X.T @ y
    e = y - X @ b
    if hac_lags is None:
        s2 = e @ e / (n - k)
        cov = s2 * xtx_inv
    else:                                         # Newey-West (Bartlett weights)
        xe = X * e[:, None]
        S = xe.T @ xe
        for lag in range(1, hac_lags + 1):
            w = 1 - lag / (hac_lags + 1)
            G = xe[lag:].T @ xe[:-lag]
            S += w * (G + G.T)
        cov = xtx_inv @ S @ xtx_inv * n / (n - k)
    se = np.sqrt(np.maximum(np.diag(cov), 0))
    ss_tot = ((y - y.mean()) ** 2).sum()
    r2 = 1 - (e @ e) / ss_tot if ss_tot > 0 else np.nan
    with np.errstate(divide="ignore", invalid="ignore"):
        t = b / se
    return {"coef": b, "se": se, "t": t, "r2": float(r2), "resid": e, "n": n}


def rolling_beta(y: pd.Series, x: pd.Series, window: int) -> pd.Series:
    cov = y.rolling(window).cov(x)
    var = x.rolling(window).var()
    return cov / var


def norm_cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2 * math.pi)


# ---------------------------------------------------------------- volatility
def ewma_vol(r: pd.Series | pd.DataFrame, halflife: float = 30, periods: int = 252):
    """Exponentially weighted volatility (annualised) - reacts quickly to a
    changing market, the way risk desks measure 'current' volatility."""
    return np.sqrt((r ** 2).ewm(halflife=halflife, min_periods=max(10, int(halflife))).mean() * periods)


# --------------------------------------------------------------- performance
def drawdown(curve: pd.Series) -> pd.Series:
    return curve / curve.cummax() - 1


def performance(r: pd.Series, freq: str = "M", rf: pd.Series | float | None = None) -> dict:
    """Fund-report statistics for a series of simple returns."""
    r = pd.Series(r, dtype=float).dropna()
    if len(r) < 3:
        return {}
    p = PERIODS[freq]
    curve = (1 + r).cumprod()
    years = len(r) / p
    cagr = curve.iloc[-1] ** (1 / years) - 1 if curve.iloc[-1] > 0 else -1.0
    vol = r.std() * math.sqrt(p)
    if rf is None:
        excess = r
    elif isinstance(rf, (int, float)):
        excess = r - rf / p
    else:
        excess = r - rf.reindex(r.index).fillna(0)
    sharpe = excess.mean() / r.std() * math.sqrt(p) if r.std() > 0 else np.nan
    downside = np.sqrt((np.minimum(excess, 0) ** 2).mean()) * math.sqrt(p)
    sortino = excess.mean() * p / downside if downside > 0 else np.nan
    dd = drawdown(curve)
    trough = dd.idxmin()
    peak = curve.loc[:trough].idxmax()
    rec = curve.loc[trough:]
    recovered = rec[rec >= curve.loc[peak]]
    return {
        "cagr": float(cagr), "vol": float(vol), "sharpe": float(sharpe), "sortino": float(sortino),
        "max_dd": float(dd.min()), "dd_peak": peak.strftime("%Y-%m-%d"), "dd_trough": trough.strftime("%Y-%m-%d"),
        "dd_recovered": recovered.index[0].strftime("%Y-%m-%d") if len(recovered) else None,
        "calmar": float(cagr / abs(dd.min())) if dd.min() < 0 else np.nan,
        "hit_rate": float((r > 0).mean()), "best": float(r.max()), "worst": float(r.min()),
        "best_date": r.idxmax().strftime("%Y-%m-%d"), "worst_date": r.idxmin().strftime("%Y-%m-%d"),
        "skew": float(r.skew()), "total": float(curve.iloc[-1] - 1), "years": float(years),
        "start": r.index[0].strftime("%Y-%m-%d"), "end": r.index[-1].strftime("%Y-%m-%d"),
    }


def calendar_years(r: pd.Series) -> dict[str, float]:
    """Simple return per calendar year from periodic simple returns."""
    r = pd.Series(r, dtype=float).dropna()
    return {str(y): float((1 + g).prod() - 1) for y, g in r.groupby(r.index.year)}


def alpha_beta(r: pd.Series, mkt: pd.Series, freq: str = "M", rf: pd.Series | None = None) -> dict:
    """r - rf = alpha + beta (mkt - rf) + e: the part of the return the market
    explains (beta) and the part it doesn't (alpha, annualised)."""
    df = pd.concat([r, mkt], axis=1, sort=True, keys=["r", "m"]).dropna()
    if rf is not None:
        rr = rf.reindex(df.index).fillna(0)
        df = df.sub(rr, axis=0)
    if len(df) < 12:
        return {}
    res = ols(df["r"].to_numpy(), df["m"].to_numpy(), hac_lags=3)
    p = PERIODS[freq]
    return {"alpha": float(res["coef"][0] * p), "alpha_t": float(res["t"][0]), "beta": float(res["coef"][1]),
            "beta_t": float(res["t"][1]), "r2": res["r2"], "corr": float(df["r"].corr(df["m"])), "n": res["n"]}


def clean(x):
    """JSON-safe: NaN/inf -> None, numpy scalars -> Python, rounded floats."""
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, np.ndarray):
        return [clean(v) for v in x.tolist()]
    if isinstance(x, (float, np.floating)):
        v = float(x)
        return round(v, 6) if math.isfinite(v) else None
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, np.bool_):
        return bool(x)
    if isinstance(x, pd.Timestamp):
        return x.strftime("%Y-%m-%d")
    return x


def series_payload(s: pd.Series, digits: int = 6) -> dict:
    s = s.dropna()
    return {"dates": [d.strftime("%Y-%m-%d") for d in s.index], "values": [round(float(v), digits) for v in s.values]}
