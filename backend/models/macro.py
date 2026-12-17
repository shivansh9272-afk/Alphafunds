"""
macro.py
--------
The Macro & Commodities desk.

1. Cross-asset monitor - what a macro fund watches every morning: stock
   indices, crude, gold, the dollar, the rupee, bond yields, the yield curve,
   VIX - their moves, how they move together, and a crisis-regime model.

2. Oil-shock lab - how a crude-oil shock (war, OPEC decision, crisis) flows
   into oil companies' shares, measured three ways and turned into
   probabilities:
   * sensitivity ("oil beta"): weekly regressions of each stock on Brent -
     total, separately for rising and falling oil, and controlling for the
     market and the currency, with a rolling 1-year beta to see it change;
   * event studies: what the stocks actually did after past shocks;
   * a Monte Carlo scenario simulator: scenarios with probabilities ->
     thousands of oil paths -> each stock's return distribution, including
     government policy (windfall tax, frozen pump prices).

3. A systematic macro book for the model fund: long oil producers / short oil
   consumers (refiners, airlines) when crude is trending up, the reverse when
   it is trending down - market-neutral, volatility-targeted.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .. import universe as U
from . import regime
from . import stats as S

BRENT = "BZ=F"

# market -> oil companies by role, the market index and the currency driver
OIL_SETS = {
    "IN": {"index": "^NSEI", "fx": "INR=X", "currency": "INR",
           "label": "India's state-run oil & gas companies",
           "companies": ["ONGC.NS", "OIL.NS", "IOC.NS", "BPCL.NS", "HINDPETRO.NS", "GAIL.NS"]},
    "US": {"index": "^GSPC", "fx": "DX-Y.NYB", "currency": "USD",
           "label": "US oil producers, refiners and airlines",
           "companies": ["XOM", "CVX", "COP", "OXY", "VLO", "MPC", "DAL", "UAL"]},
}
SEGMENT_LABEL = {"upstream": "Producer (upstream)", "downstream": "Refiner & fuel retailer (state-priced)",
                 "gas": "Gas transmission", "refiner": "Refiner", "consumer": "Oil user (airline)"}

# Past oil shocks (first trading day of the news). Approximate, well-documented dates.
EVENTS = [
    ("2008-07-11", "Oil hits a record $147", "peak", "The top of the 2008 commodity boom; Brent then fell 75% in five months."),
    ("2008-09-15", "Lehman Brothers collapses", "crisis", "Global financial crisis: demand collapses, oil and stocks crash together."),
    ("2014-11-27", "OPEC refuses to cut output", "opec", "Saudi Arabia lets prices fall to fight US shale: a 2-year oil slump."),
    ("2016-11-30", "OPEC agrees its first cut since 2008", "opec", "Supply cut with Russia (later 'OPEC+'); Brent jumps ~9% in a day."),
    ("2019-09-16", "Drone attack on Saudi Abqaiq plant", "war", "Half of Saudi output knocked out for days; Brent's biggest one-day jump in decades."),
    ("2020-03-09", "Saudi-Russia price war + COVID", "crisis", "OPEC+ talks collapse as the pandemic spreads; Brent falls ~24% in a day."),
    ("2022-02-24", "Russia invades Ukraine", "war", "Brent tops $100, then $128 two weeks later; sanctions reroute world oil trade."),
    ("2022-07-01", "India's windfall tax on oil producers", "policy", "Special duty on domestic crude and fuel exports: ONGC and Oil India fall sharply."),
    ("2023-04-03", "OPEC+ surprise production cut", "opec", "An unexpected 1.2 million barrel/day cut announced on a Sunday."),
    ("2023-10-09", "Hamas attack on Israel - war in Gaza", "war", "Fears of a wider Middle East war lift oil."),
    ("2024-10-01", "Iran fires missiles at Israel", "war", "Markets weigh the risk to Iranian supply and the Strait of Hormuz."),
    ("2025-06-13", "Israel strikes Iran", "war", "Brent jumps ~7% in a day on supply fears."),
    ("2025-06-24", "Israel-Iran ceasefire", "war", "The war premium vanishes: Brent falls back below pre-strike levels."),
]
WINDOWS = {"d1": 1, "d5": 5, "d20": 20, "d60": 60}

MONITOR = ["^GSPC", "^NDX", "^NSEI", "^N225", "^GDAXI", "^FTSE", "^HSI", "BZ=F", "CL=F", "NG=F", "GC=F", "HG=F",
           "INR=X", "EURUSD=X", "JPY=X", "DX-Y.NYB", "^TNX", "^IRX", "^VIX", "^INDIAVIX", "TLT", "HYG"]
CORR_SET = ["^GSPC", "^NSEI", "BZ=F", "GC=F", "HG=F", "INR=X", "DX-Y.NYB", "^TNX", "TLT", "^VIX"]
RATES = {"^TNX", "^IRX", "^VIX", "^INDIAVIX"}          # levels whose changes are shown in points, not %


def oil_symbols(market: str) -> list[str]:
    cfg = OIL_SETS[market]
    return [BRENT, cfg["index"], cfg["fx"], *cfg["companies"]]


# ===================================================================== monitor
def _ret(s: pd.Series, days: int | None = None, since: pd.Timestamp | None = None, points: bool = False):
    s = s.dropna()
    if len(s) < 2:
        return None
    last = s.iloc[-1]
    if since is not None:
        base = s[s.index < since]
        if not len(base):
            return None
        b = base.iloc[-1]
    else:
        target = s.index[-1] - pd.Timedelta(days=days)
        base = s[s.index <= target]
        if not len(base):
            return None
        b = base.iloc[-1]
    return float(last - b) if points else float(last / b - 1)


def monitor(px: pd.DataFrame) -> dict:
    """Latest levels and moves of the macro instruments + correlations + regimes."""
    rows = []
    for sym in MONITOR:
        if sym not in px.columns:
            continue
        s = px[sym].dropna()
        if len(s) < 30:
            continue
        pts = sym in RATES
        year_start = pd.Timestamp(year=s.index[-1].year, month=1, day=1)
        last_year = s[s.index >= s.index[-1] - pd.Timedelta(days=365)]
        wk = S.weekly(last_year)
        inst = U.BY_SYMBOL[sym]
        rows.append({
            "symbol": sym, "name": inst.name, "asset_class": inst.asset_class, "points": pts,
            "last": float(s.iloc[-1]), "as_of": s.index[-1].strftime("%Y-%m-%d"),
            "d1": _ret(s, since=s.index[-1], points=pts), "w1": _ret(s, 7, points=pts), "m1": _ret(s, 30, points=pts),
            "m3": _ret(s, 91, points=pts), "ytd": _ret(s, since=year_start, points=pts), "y1": _ret(s, 365, points=pts),
            "hi52": float(last_year.max()), "lo52": float(last_year.min()),
            "spark": [round(float(v), 4) for v in wk.values],
        })
    # weekly correlations over the last year (rates and VIX: weekly changes)
    w = S.weekly(px[[c for c in CORR_SET if c in px.columns]].ffill(limit=3))
    w = w[w.index >= w.index[-1] - pd.Timedelta(days=371)]
    chg = pd.DataFrame({c: (w[c].diff() if c in RATES else np.log(w[c]).diff()) for c in w.columns}).dropna(how="all")
    corr = chg.corr()
    # yield curve: 10-year minus 3-month (negative = inverted, a classic recession warning)
    curve = None
    if "^TNX" in px.columns and "^IRX" in px.columns:
        yc = (px["^TNX"] - px["^IRX"]).dropna()
        ycw = S.weekly(yc)
        curve = {"now": float(yc.iloc[-1]), **S.series_payload(ycw, 3),
                 "inverted_weeks_5y": int((ycw[ycw.index >= ycw.index[-1] - pd.Timedelta(days=5 * 365)] < 0).sum())}
    regimes = {}
    for sym in ("^GSPC", "^NSEI", BRENT):
        if sym in px.columns:
            regimes[sym] = regime_summary(px[sym], since_years=15)
    return {"rows": rows, "corr": {"symbols": list(corr.columns), "names": [U.name(c) for c in corr.columns],
                                   "matrix": corr.round(3).to_numpy().tolist()},
            "curve": curve, "regimes": regimes}


def regime_summary(px: pd.Series, since_years: int = 15) -> dict:
    s = px.dropna()
    s = s[s.index >= s.index[-1] - pd.Timedelta(days=int(since_years * 365.25))]
    r = np.log(S.weekly(s)).diff().dropna()
    fit = regime.fit(r, periods=52)
    if not fit:
        return {}
    filt = fit.pop("filtered")
    smooth = fit.pop("smoothed")
    return {**fit, "name": U.name(px.name) if px.name else "", "probs": S.series_payload(filt, 4),
            "smoothed": S.series_payload(smooth, 4)}


# ================================================================= oil lab
def _weekly_returns(px: pd.DataFrame) -> pd.DataFrame:
    w = S.weekly(px.ffill(limit=5))
    return np.log(w).diff()


def sensitivity(px: pd.DataFrame, market: str, years: int = 10) -> dict:
    """Oil betas and related statistics for the market's oil companies."""
    cfg = OIL_SETS[market]
    comps = [c for c in cfg["companies"] if c in px.columns]
    r = _weekly_returns(px[[BRENT, cfg["index"], cfg["fx"], *comps]])
    r = r[r.index >= r.index[-1] - pd.Timedelta(days=int(years * 365.25))]
    brent_now = float(px[BRENT].dropna().iloc[-1])
    out = []
    for c in comps:
        d = r[[c, BRENT, cfg["index"], cfg["fx"]]].dropna()
        if len(d) < 52:
            continue
        y, o = d[c].to_numpy(), d[BRENT].to_numpy()
        tot = S.ols(y, o, hac_lags=4)
        asym = S.ols(y, np.column_stack([np.maximum(o, 0), np.minimum(o, 0)]), hac_lags=4)
        multi = S.ols(y, d[[BRENT, cfg["index"], cfg["fx"]]].to_numpy(), hac_lags=4)
        inst = U.BY_SYMBOL[c]
        last = px[c].dropna()
        out.append({
            "symbol": c, "ticker": U.short(c), "name": inst.name, "segment": inst.segment,
            "segment_label": SEGMENT_LABEL.get(inst.segment, inst.segment),
            "price": float(last.iloc[-1]), "as_of": last.index[-1].strftime("%Y-%m-%d"),
            "m1": _ret(last, 30), "ytd": _ret(last, since=pd.Timestamp(year=last.index[-1].year, month=1, day=1)),
            "y1": _ret(last, 365), "y3": _ret(last, 3 * 365),
            "beta": float(tot["coef"][1]), "beta_t": float(tot["t"][1]), "r2": tot["r2"],
            "beta_up": float(asym["coef"][1]), "beta_down": float(asym["coef"][2]),
            "beta_up_t": float(asym["t"][1]), "beta_down_t": float(asym["t"][2]),
            "pure_oil": float(multi["coef"][1]), "pure_oil_t": float(multi["t"][1]),
            "market_beta": float(multi["coef"][2]), "fx_beta": float(multi["coef"][3]), "multi_r2": multi["r2"],
            "corr": float(np.corrcoef(y, o)[0, 1]),
            "per_10": float(math.exp(tot["coef"][1] * math.log(1 + 10 / brent_now)) - 1),
            "vol": float(d[c].std() * math.sqrt(52)), "weeks": int(len(d)),
        })
    # rolling 1-year (52-week) oil beta
    roll = {}
    rr = _weekly_returns(px[[BRENT, *comps]])
    for c in comps:
        b = S.rolling_beta(rr[c], rr[BRENT], 52).dropna()
        b = b[b.index >= b.index[-1] - pd.Timedelta(days=int(years * 365.25))]
        roll[c] = S.series_payload(b, 3)
    return {"companies": out, "rolling": roll, "brent": brent_now, "years": years,
            "weeks": int(len(r.dropna(how="all")))}


def price_series(px: pd.DataFrame, market: str) -> dict:
    """Weekly closes of Brent (USD and rupees for India) and the companies."""
    cfg = OIL_SETS[market]
    cols = [BRENT, cfg["index"], *[c for c in cfg["companies"] if c in px.columns]]
    w = S.weekly(px[cols].ffill(limit=5)).dropna(how="all")
    out = {"dates": [d.strftime("%Y-%m-%d") for d in w.index],
           "series": {c: [None if pd.isna(v) else round(float(v), 4) for v in w[c].values] for c in cols}}
    if market == "IN" and "INR=X" in px.columns:
        inr = S.weekly(px[["INR=X"]].ffill(limit=5))["INR=X"].reindex(w.index)
        out["series"]["BRENT_INR"] = [None if pd.isna(a) or pd.isna(b) else round(float(a * b), 2)
                                      for a, b in zip(w[BRENT].values, inr.values)]
    return out


def events(px: pd.DataFrame, market: str) -> dict:
    """What happened to Brent, the market and each company after past shocks."""
    cfg = OIL_SETS[market]
    comps = [c for c in cfg["companies"] if c in px.columns]
    cal = px[cfg["index"]].dropna().index           # the market's trading days
    rows = []

    def window(sym: str, i0: int, k: int):
        s = px[sym].dropna()
        if i0 < 1 or i0 - 1 >= len(cal) or i0 + k - 1 >= len(cal):
            return None
        a = s[s.index <= cal[i0 - 1]]
        b = s[s.index <= cal[i0 + k - 1]]
        if not len(a) or not len(b) or a.index[-1] < cal[i0 - 1] - pd.Timedelta(days=7):
            return None
        return float(b.iloc[-1] / a.iloc[-1] - 1)

    for d, title, kind, note in EVENTS:
        ts = pd.Timestamp(d)
        if ts > cal[-1] or ts < cal[0]:
            continue
        i0 = int(cal.searchsorted(ts))
        ev = {"date": cal[i0].strftime("%Y-%m-%d"), "title": title, "kind": kind, "note": note,
              "brent": {}, "index": {}, "stocks": {}}
        for w, k in WINDOWS.items():
            ev["brent"][w] = window(BRENT, i0, k)
            ev["index"][w] = window(cfg["index"], i0, k)
        for c in comps:
            raw = {w: window(c, i0, k) for w, k in WINDOWS.items()}
            abn = {w: (raw[w] - ev["index"][w]) if raw[w] is not None and ev["index"][w] is not None else None
                   for w in WINDOWS}
            ev["stocks"][c] = {"raw": raw, "abn": abn}
        rows.append(ev)
    # average reaction when oil jumped vs fell over the next month (20 trading days)
    summary = {}
    for label, test in (("oil_up", lambda x: x is not None and x > 0.05), ("oil_down", lambda x: x is not None and x < -0.05)):
        evs = [e for e in rows if test(e["brent"].get("d20"))]
        summary[label] = {"n": len(evs), "events": [e["title"] for e in evs],
                          "brent": _mean([e["brent"]["d20"] for e in evs]),
                          "stocks": {c: {"raw": _mean([e["stocks"][c]["raw"]["d20"] for e in evs]),
                                         "abn": _mean([e["stocks"][c]["abn"]["d20"] for e in evs])} for c in comps}}
    return {"events": rows, "summary": summary, "windows": list(WINDOWS)}


def _mean(xs):
    v = [x for x in xs if x is not None]
    return float(np.mean(v)) if v else None


# ============================================================ simulation
DEFAULT_ASSUMPTIONS = {"windfall_hit": -0.12, "freeze_passthrough": 0.30, "years": 10}


def default_scenarios(brent: float) -> list[dict]:
    r = lambda x: round(brent * x, 1)   # noqa: E731
    return [
        {"name": "Ceasefire / de-escalation", "prob": 0.30, "brent": r(0.85), "vol_mult": 0.9, "windfall": 0.0, "freeze": 0.0},
        {"name": "Conflict drags on", "prob": 0.50, "brent": r(1.10), "vol_mult": 1.1, "windfall": 0.10, "freeze": 0.30},
        {"name": "Escalation: supply disrupted", "prob": 0.20, "brent": r(1.50), "vol_mult": 1.8, "windfall": 0.50, "freeze": 0.80},
    ]


def simulate(px: pd.DataFrame, market: str, scenarios: list[dict], horizon_weeks: int = 13,
             assumptions: dict | None = None, pair: dict | None = None, focus: str | None = None,
             n_paths: int = 20000, seed: int = 7) -> dict:
    """Monte Carlo: scenario probabilities -> distribution of each company's return.

    1. Each path picks a scenario (with its probability). Oil drifts from
       today's Brent to the scenario's target over the horizon, with weekly
       shocks = today's oil volatility x the scenario's multiplier x a real
       historical week's shock (bootstrapped, so fat tails stay fat).
    2. Each company's weekly return = its rising-oil beta x oil's rise (or
       falling-oil beta x oil's fall) + that same historical week's
       company-specific residual (so companies stay realistically correlated).
    3. Policy: a windfall tax (with the scenario's probability) knocks
       `windfall_hit` off producers; frozen pump prices make state-priced
       refiners absorb `freeze_passthrough` x crude's rise.
    """
    a = {**DEFAULT_ASSUMPTIONS, **(assumptions or {})}
    cfg = OIL_SETS[market]
    comps = [c for c in cfg["companies"] if c in px.columns]
    H = int(min(52, max(2, horizon_weeks)))
    r = _weekly_returns(px[[BRENT, *comps]])
    r = r[r.index >= r.index[-1] - pd.Timedelta(days=int(a["years"] * 365.25))].dropna()
    if len(r) < 52:
        raise ValueError("not enough overlapping weekly history for these companies")
    o = r[BRENT].to_numpy()
    X = np.column_stack([np.maximum(o, 0), np.minimum(o, 0)])
    betas, resid = {}, []
    for c in comps:
        f = S.ols(r[c].to_numpy(), X)
        betas[c] = (float(f["coef"][1]), float(f["coef"][2]))
        resid.append(f["resid"])
    E = np.column_stack(resid)                                  # weeks x companies
    z = (o - o.mean()) / o.std()
    brent_now = float(px[BRENT].dropna().iloc[-1])
    vol_w = float(S.ewma_vol(pd.Series(o), halflife=26, periods=1).dropna().iloc[-1])   # current weekly oil vol

    probs = np.array([max(0.0, float(s.get("prob", 0))) for s in scenarios])
    if probs.sum() <= 0:
        raise ValueError("scenario probabilities must add up to more than 0")
    probs = probs / probs.sum()
    rng = np.random.default_rng(seed)
    n = int(n_paths if H <= 26 else n_paths // 2)
    counts = rng.multinomial(n, probs)
    seg = np.array([U.BY_SYMBOL[c].segment for c in comps])
    results_by = []
    all_brent, all_ret, all_scen = [], [], []
    for si, (sc, m) in enumerate(zip(scenarios, counts)):
        if m == 0:
            continue
        target = max(1.0, float(sc.get("brent", brent_now)))
        mu = math.log(target / brent_now) / H
        sig = vol_w * max(0.1, float(sc.get("vol_mult", 1.0)))
        idx = rng.integers(0, len(o), size=(m, H))
        ow = mu + sig * z[idx]                                    # m x H oil weekly log returns
        up, dn = np.maximum(ow, 0), np.minimum(ow, 0)
        bu = np.array([betas[c][0] for c in comps])
        bd = np.array([betas[c][1] for c in comps])
        stock_w = up[:, :, None] * bu + dn[:, :, None] * bd + E[idx]   # m x H x K
        logret = stock_w.sum(axis=1)
        oil_tot = ow.sum(axis=1)
        oil_simple = np.exp(oil_tot) - 1
        # government policy
        wf = rng.random(m) < float(sc.get("windfall", 0))
        fz = rng.random(m) < float(sc.get("freeze", 0))
        hit = math.log(1 + float(a["windfall_hit"]))
        for k, c in enumerate(comps):
            if seg[k] == "upstream":
                logret[wf, k] += hit
            if seg[k] == "downstream":
                extra = np.log(np.clip(1 - float(a["freeze_passthrough"]) * np.maximum(oil_simple, 0), 0.05, None))
                logret[fz, k] += extra[fz]
        all_brent.append(brent_now * np.exp(oil_tot))
        all_ret.append(np.exp(logret) - 1)
        all_scen.append(np.full(m, si))
        results_by.append({"name": sc.get("name", f"Scenario {si + 1}"), "prob": float(probs[si]), "paths": int(m),
                           "brent_median": float(np.median(brent_now * np.exp(oil_tot))),
                           "windfall_share": float(wf.mean()), "freeze_share": float(fz.mean()),
                           "mean": {c: float((np.exp(logret[:, k]) - 1).mean()) for k, c in enumerate(comps)},
                           "p_down": {c: float((logret[:, k] < 0).mean()) for k, c in enumerate(comps)}})
    B = np.concatenate(all_brent)
    R = np.vstack(all_ret)
    SC = np.concatenate(all_scen)

    def dist(x: np.ndarray) -> dict:
        q = np.quantile(x, [0.05, 0.25, 0.5, 0.75, 0.95])
        worst = np.sort(x)[: max(1, int(len(x) * 0.05))]
        return {"mean": float(x.mean()), "p5": float(q[0]), "p25": float(q[1]), "median": float(q[2]),
                "p75": float(q[3]), "p95": float(q[4]), "p_up": float((x > 0).mean()),
                "p_down10": float((x < -0.10).mean()), "p_down20": float((x < -0.20).mean()),
                "p_up10": float((x > 0.10).mean()), "es5": float(worst.mean())}

    companies = []
    for k, c in enumerate(comps):
        inst = U.BY_SYMBOL[c]
        companies.append({"symbol": c, "ticker": U.short(c), "name": inst.name, "segment": inst.segment,
                          "segment_label": SEGMENT_LABEL.get(inst.segment, inst.segment),
                          "beta_up": betas[c][0], "beta_down": betas[c][1], **dist(R[:, k])})
    bq = np.quantile(B, [0.05, 0.5, 0.95])
    brent = {"now": brent_now, "mean": float(B.mean()), "p5": float(bq[0]), "median": float(bq[1]), "p95": float(bq[2]),
             "p_above_100": float((B > 100).mean()), "p_above_120": float((B > 120).mean()),
             "p_below_60": float((B < 60).mean()), "weekly_vol": vol_w}
    # histogram of the focus company's return, split by scenario
    focus = focus if focus in comps else comps[0]
    fk = comps.index(focus)
    edges = np.arange(-0.70, 0.95, 0.05)
    hist = []
    for si in range(len(scenarios)):
        sel = R[SC == si, fk]
        h, _ = np.histogram(np.clip(sel, edges[0] + 1e-9, edges[-1] - 1e-9), bins=edges)
        hist.append([float(v) / len(R) for v in h])
    b_edges = np.linspace(max(5, brent_now * 0.3), brent_now * 2.6, 33)
    b_hist = []
    for si in range(len(scenarios)):
        h, _ = np.histogram(np.clip(B[SC == si], b_edges[0], b_edges[-1] - 1e-9), bins=b_edges)
        b_hist.append([float(v) / len(B) for v in h])
    pair_out = None
    if pair and pair.get("long") in comps and pair.get("short") in comps and pair["long"] != pair["short"]:
        pr = R[:, comps.index(pair["long"])] - R[:, comps.index(pair["short"])]
        pair_out = {"long": pair["long"], "short": pair["short"], **dist(pr)}
    return {
        "market": market, "horizon_weeks": H, "paths": int(len(R)), "assumptions": a,
        "estimation": {"weeks": int(len(r)), "from": r.index[0].strftime("%Y-%m-%d"), "to": r.index[-1].strftime("%Y-%m-%d")},
        "brent": brent, "companies": companies, "scenarios": results_by,
        "focus": focus, "hist": {"edges": [round(float(e), 4) for e in edges], "by_scenario": hist},
        "brent_hist": {"edges": [round(float(e), 2) for e in b_edges], "by_scenario": b_hist},
        "pair": pair_out,
    }


# ===================================================== systematic macro book
def oil_spread_book(px: pd.DataFrame, target_vol: float = 0.10, cost_bps: float = 10.0) -> dict:
    """Weekly returns of the desk's systematic trade, per market and combined.

    Spread = producers (long) minus oil users (short): the market's moves
    cancel out, what is left is mostly the oil effect. The position follows
    Brent's 12-week trend (signal known at the close, applied the next week)
    and is sized so the spread runs at `target_vol` a year.
    """
    legs = {"IN": (["ONGC.NS", "OIL.NS"], ["IOC.NS", "BPCL.NS", "HINDPETRO.NS"]),
            "US": (["XOM", "CVX", "COP", "EOG", "OXY"], ["DAL", "UAL"])}
    w = S.weekly(px.ffill(limit=5))
    sr = w.pct_change()
    trend = np.log(w[BRENT]).diff(12)
    books = {}
    for m, (longs, shorts) in legs.items():
        L = [c for c in longs if c in sr.columns]
        Sh = [c for c in shorts if c in sr.columns]
        if not L or not Sh:
            continue
        spread = sr[L].mean(axis=1, skipna=True) - sr[Sh].mean(axis=1, skipna=True)
        vol = S.ewma_vol(spread, halflife=26, periods=52)
        size = (target_vol / vol).clip(upper=3.0)
        pos = (np.sign(trend) * size).shift(1)
        turnover = pos.diff().abs().fillna(0)
        ret = (pos * spread - turnover * 2 * cost_bps / 1e4).dropna()
        ret = ret[ret.index >= spread.dropna().index[0] + pd.Timedelta(days=200)]
        books[m] = ret
    if not books:
        return {"weekly": pd.Series(dtype=float), "books": {}}
    combo = pd.concat(books.values(), axis=1, sort=True).mean(axis=1, skipna=True).dropna()
    return {"weekly": combo, "books": books, "position_now": {
        m: float(np.sign(trend.dropna().iloc[-1])) for m in books}, "trend_now": float(trend.dropna().iloc[-1])}
