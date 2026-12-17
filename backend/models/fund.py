"""
fund.py
-------
The model fund: how the four desks become one hedge fund - and how the money
is made, by whom.

1. Each desk's monthly returns are scaled to the same risk (10% volatility a
   year, using only past volatility), the way a multi-strategy fund gives
   each team a risk budget.
2. The fund puts its capital in Treasury bills (or Indian T-bills) and runs
   the desks on top: long/short books are self-financing, so a market-
   neutral fund earns "cash + the desks' alpha". Leverage multiplies the
   desks' returns (and risks).
3. Fees: a management fee (e.g. 2% a year of assets, charged monthly) and a
   performance fee (e.g. 20% of profits, charged at each year end, only
   above the high-water mark - the fund's previous peak - and, optionally,
   only above a hurdle such as the T-bill rate).

The results separate gross returns (what the strategies earned), the
manager's fees and the investors' net returns.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import stats as S

DESKS = {
    "macro": "Macro & Commodities",
    "equity": "Long/Short Equity",
    "quant": "Quant (pairs + trends)",
    "options": "Options & Volatility",
}
DEFAULTS = {"alloc": {"macro": 0.25, "equity": 0.30, "quant": 0.30, "options": 0.15},
            "leverage": 1.5, "mgmt_fee": 0.02, "perf_fee": 0.20, "hurdle": "none", "aum": 100e6,
            "desk_vol": 0.10, "start": None}
STRESS_MONTHS = [("2008-10", "Lehman collapse"), ("2011-08", "US downgrade / euro crisis"),
                 ("2015-08", "China devaluation"), ("2018-02", "Volatility spike ('Volmageddon')"),
                 ("2018-12", "Q4 2018 sell-off"), ("2020-03", "COVID crash"), ("2022-06", "Inflation & rate hikes"),
                 ("2025-04", "Tariff shock")]


def risk_scale(r: pd.Series, target: float, min_months: int = 12) -> pd.Series:
    """Scale a monthly return series to a target volatility using only past
    data (expanding, then 36-month window), capped between 0.25x and 4x."""
    vol = r.rolling(36, min_periods=min_months).std().shift(1) * math.sqrt(12)
    lev = (target / vol).clip(0.25, 4.0)
    return (r * lev).dropna()


def build(desks: dict[str, pd.Series], cash: pd.Series, benchmarks: dict[str, pd.Series], cfg: dict | None = None) -> dict:
    c = {**DEFAULTS, **(cfg or {})}
    alloc = {k: max(0.0, float(c["alloc"].get(k, 0))) for k in DESKS}
    tot = sum(alloc.values())
    if tot <= 0:
        raise ValueError("give at least one desk some capital")
    alloc = {k: v / tot for k, v in alloc.items()}
    L = float(min(4.0, max(0.0, c["leverage"])))
    scaled = {k: risk_scale(v.dropna(), float(c["desk_vol"])) for k, v in desks.items() if k in DESKS and len(v.dropna())}
    frame = pd.DataFrame(scaled)
    used = [k for k in DESKS if k in frame.columns and alloc[k] > 0]
    frame = frame[used].dropna()
    if c.get("start"):
        frame = frame[frame.index >= pd.Timestamp(c["start"])]
    if len(frame) < 12:
        raise ValueError("not enough overlapping desk history yet")
    cash_m = cash.reindex(frame.index).ffill().fillna(0.0)
    contrib = frame.mul(pd.Series({k: alloc[k] * L for k in used}), axis=1)
    gross = cash_m + contrib.sum(axis=1)

    # ---- fund accounting with fees (per $ of investor capital)
    aum0 = float(c["aum"])
    nav = aum0
    hwm = aum0
    year_start_nav = aum0
    cash_year = 0.0
    navs, mgmt_paid, perf_paid, pnl_rows = [], [], [], []
    perf_by_year, mgmt_by_year = {}, {}
    for i, (t, g) in enumerate(gross.items()):
        start_nav = nav
        dollar = {k: start_nav * float(contrib.loc[t, k]) for k in used}
        dollar["cash"] = start_nav * float(cash_m.loc[t])
        nav = start_nav * (1 + g)
        mg = start_nav * c["mgmt_fee"] / 12
        nav -= mg
        cash_year = (1 + cash_year) * (1 + float(cash_m.loc[t])) - 1
        pf = 0.0
        last_of_year = i == len(gross) - 1 or gross.index[i + 1].year != t.year
        if last_of_year:
            hurdle = year_start_nav * (1 + cash_year) if c["hurdle"] == "cash" else year_start_nav
            threshold = max(hwm, hurdle)
            pf = max(0.0, nav - threshold) * c["perf_fee"]
            nav -= pf
            hwm = max(hwm, nav)
            year_start_nav = nav
            cash_year = 0.0
        y = str(t.year)
        mgmt_by_year[y] = mgmt_by_year.get(y, 0.0) + mg
        perf_by_year[y] = perf_by_year.get(y, 0.0) + pf
        navs.append(nav)
        mgmt_paid.append(mg)
        perf_paid.append(pf)
        pnl_rows.append({"date": t, **dollar, "mgmt": -mg, "perf": -pf})
    net_nav = pd.Series(navs, index=gross.index)
    net = net_nav.pct_change()
    net.iloc[0] = net_nav.iloc[0] / aum0 - 1
    gross_nav = aum0 * (1 + gross).cumprod()
    pnl = pd.DataFrame(pnl_rows).set_index("date")

    # ---- benchmarks over the same months
    bench = {}
    for name, b in benchmarks.items():
        br = b.reindex(frame.index)
        if br.notna().sum() > 12:
            bench[name] = br.fillna(0.0)
    spx = bench.get("S&P 500")
    stats = {"gross": S.performance(gross, "M", cash_m), "net": S.performance(net, "M", cash_m),
             **{k: S.performance(v, "M", cash_m) for k, v in bench.items()}}
    ab = S.alpha_beta(net, spx, "M", cash_m) if spx is not None else {}
    desk_stats = []
    for k in used:
        x = frame[k]
        desk_stats.append({"desk": k, "name": DESKS[k], "alloc": alloc[k], **S.performance(x, "M"),
                           "corr_spx": float(x.corr(spx)) if spx is not None else None,
                           "contribution": float(pnl[k].sum())})
    corr = frame.corr()
    # ---- where the money came from (whole period, in dollars)
    total_gross_profit = float(pnl[used + ["cash"]].sum().sum())
    fees_total = float(sum(mgmt_paid) + sum(perf_paid))
    waterfall = [{"label": "Cash (T-bills)", "value": float(pnl["cash"].sum())}]
    waterfall += [{"label": DESKS[k], "value": float(pnl[k].sum())} for k in used]
    waterfall += [{"label": "Management fee", "value": -float(sum(mgmt_paid))},
                  {"label": "Performance fee", "value": -float(sum(perf_paid))}]
    years = sorted({str(t.year) for t in gross.index})
    by_year = []
    for y in years:
        sel = pnl[pnl.index.year == int(y)]
        by_year.append({"year": y, **{k: float(sel[k].sum()) for k in used}, "cash": float(sel["cash"].sum()),
                        "mgmt": float(-mgmt_by_year.get(y, 0)), "perf": float(-perf_by_year.get(y, 0)),
                        "gross_ret": float((1 + gross[gross.index.year == int(y)]).prod() - 1),
                        "net_ret": float((1 + net[net.index.year == int(y)]).prod() - 1),
                        **{f"bench_{k}": float((1 + v[v.index.year == int(y)]).prod() - 1) for k, v in bench.items()}})
    # ---- risk
    nr = net.dropna()
    var95 = float(-np.quantile(nr, 0.05))
    var99 = float(-np.quantile(nr, 0.01))
    worst = []
    for t in nr.nsmallest(6).index:
        worst.append({"month": t.strftime("%Y-%m"), "net": float(nr[t]),
                      "desks": {k: float(contrib.loc[t, k]) for k in used},
                      **{f"bench_{k}": float(v.get(t, np.nan)) for k, v in bench.items()}})
    stress = []
    for ym, label in STRESS_MONTHS:
        sel = [t for t in nr.index if t.strftime("%Y-%m") == ym]
        if sel:
            t = sel[0]
            stress.append({"month": ym, "label": label, "net": float(nr[t]),
                           "desks": {k: float(contrib.loc[t, k]) for k in used},
                           **{f"bench_{k}": float(v.get(t, np.nan)) for k, v in bench.items()}})
    curves = {"gross": S.series_payload(gross_nav / aum0 * 100, 3), "net": S.series_payload(net_nav / aum0 * 100, 3)}
    for k, v in bench.items():
        curves[k] = S.series_payload((1 + v).cumprod() * 100, 3)
    return {
        "config": {**c, "alloc": alloc, "leverage": L}, "desks": DESKS, "used": used,
        "as_of": gross.index[-1].strftime("%Y-%m-%d"), "start": gross.index[0].strftime("%Y-%m-%d"),
        "aum_start": aum0, "aum_end": float(net_nav.iloc[-1]), "hwm": hwm,
        "stats": stats, "alpha_beta": ab, "desk_stats": desk_stats,
        "desk_corr": {"desks": used, "matrix": corr.round(3).to_numpy().tolist()},
        "curves": curves, "waterfall": waterfall, "by_year": by_year,
        "economics": {"gross_profit": total_gross_profit, "fees": fees_total,
                      "mgmt": float(sum(mgmt_paid)), "perf": float(sum(perf_paid)),
                      "investor_profit": float(net_nav.iloc[-1] - aum0),
                      "fee_share": fees_total / total_gross_profit if total_gross_profit > 0 else None},
        "risk": {"var95": var95, "var99": var99, "worst": worst, "stress": stress,
                 "gross_exposure": L * 2.0, "months": int(len(nr))},
        "monthly": {"dates": [t.strftime("%Y-%m-%d") for t in gross.index],
                    "gross": [round(float(x), 6) for x in gross.values], "net": [round(float(x), 6) for x in net.values],
                    "desks": {k: [round(float(x), 6) for x in contrib[k].values] for k in used},
                    "cash": [round(float(x), 6) for x in cash_m.values]},
    }
