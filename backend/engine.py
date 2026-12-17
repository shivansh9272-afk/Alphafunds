"""
engine.py
---------
Wires the price data to the desks and the fund, caching every result for the
current data version (see data/service.py). The API layer only calls these
functions; the models never touch the database.
"""

from __future__ import annotations

import logging
import threading

import pandas as pd

from . import universe as U
from .data.service import MarketData
from .models import equity, fund, macro, options, pairs, trades, trend
from .models import stats as S

log = logging.getLogger(__name__)


def _month_end(s: pd.Series) -> pd.Series:
    """Label monthly returns by calendar month end (the current month too)."""
    s = s.dropna()
    s.index = s.index.to_period("M").to_timestamp("M")
    return s.groupby(level=0).sum()


def _strip(d: dict, *keys) -> dict:
    return {k: v for k, v in d.items() if k not in keys}


class Engine:
    def __init__(self, md: MarketData):
        self.md = md
        self.warm = {"running": False, "done": False, "error": None}
        md.on_update(self.warm_up_async)

    # ------------------------------------------------------------------ data
    def px(self) -> pd.DataFrame:
        px = self.md.cached("px_all", lambda: self.md.store.panel(U.symbols()))
        if px.empty or px.shape[1] < len(U.symbols()) // 2:
            raise LookupError("Prices are still downloading - this page fills in as soon as they arrive.")
        return px

    def require(self, symbols: list[str]) -> pd.DataFrame:
        px = self.px()
        missing = [s for s in symbols if s not in px.columns]
        if len(missing) == len(symbols) or px.empty:
            raise LookupError("Prices are still downloading - try again in a minute.")
        return px

    def stocks_px(self, market: str) -> pd.DataFrame:
        """The market's stocks on its own trading days. The full panel has a row for every
        date any market traded, so e.g. US stocks would show gaps on Indian-only trading
        days; keeping the market's own calendar (and bridging single missing days) keeps
        windows complete for the statistics."""
        def run():
            px = self.px()
            idx = self.index_px(market)
            cols = [i.symbol for i in U.stocks(market) if i.symbol in px.columns]
            return px.loc[px.index.isin(idx.index), cols].ffill(limit=5)
        return self.md.cached(("stocks_px", market), run)

    def index_px(self, market: str) -> pd.Series:
        px = self.px()
        sym = U.MARKETS[market]["index"]
        if sym not in px.columns or px[sym].dropna().empty:
            raise LookupError("Prices are still downloading - this page fills in as soon as they arrive.")
        return px[sym].dropna()

    # ----------------------------------------------------------------- macro
    def monitor(self) -> dict:
        return self.md.cached("monitor", lambda: S.clean(macro.monitor(self.require(macro.MONITOR))))

    def oil(self, market: str) -> dict:
        def run():
            px = self.require(macro.oil_symbols(market))
            sens = macro.sensitivity(px, market)
            book = macro.oil_spread_book(px)
            wk = book.get("books", {}).get(market)
            strat = None
            if wk is not None and len(wk):
                m = (1 + wk).resample("ME").prod() - 1
                strat = {"perf": S.performance(m, "M"), "curve": S.series_payload((1 + m).cumprod(), 4),
                         "position": book["position_now"].get(market), "trend_12w": book.get("trend_now")}
            reg = macro.regime_summary(px[macro.BRENT], since_years=15)
            return S.clean({
                "market": market, "label": macro.OIL_SETS[market]["label"], "currency": macro.OIL_SETS[market]["currency"],
                "index": macro.OIL_SETS[market]["index"], "sensitivity": sens, "prices": macro.price_series(px, market),
                "events": macro.events(px, market), "scenarios": macro.default_scenarios(sens["brent"]),
                "assumptions": macro.DEFAULT_ASSUMPTIONS, "regime": reg, "strategy": strat,
                "segments": macro.SEGMENT_LABEL,
            })
        return self.md.cached(("oil", market), run)

    def oil_simulate(self, market: str, body: dict) -> dict:
        px = self.require(macro.oil_symbols(market))
        return S.clean(macro.simulate(px, market, body.get("scenarios") or macro.default_scenarios(
            float(px[macro.BRENT].dropna().iloc[-1])), int(body.get("horizon_weeks", 13)), body.get("assumptions"),
            body.get("pair"), body.get("focus"), n_paths=int(min(40000, max(2000, body.get("paths", 20000))))))

    # ---------------------------------------------------------------- equity
    def equity(self, market: str, weights: dict | None = None, quantile: float = 0.2, sector_neutral: bool = True,
               beta_neutral: bool = True) -> dict:
        w = tuple(sorted((weights or equity.DEFAULT_WEIGHTS).items()))
        key = ("equity", market, w, round(quantile, 3), sector_neutral, beta_neutral)

        def run():
            return equity.backtest(self.stocks_px(market), self.index_px(market), market, dict(w), quantile,
                                   sector_neutral, beta_neutral)
        return self.md.cached(key, run)

    def equity_payload(self, market: str, **kw) -> dict:
        res = self.equity(market, **kw)
        return S.clean({**_strip(res, "monthly", "market_monthly"), "factors": equity.FACTORS,
                        "currency": U.MARKETS[market]["currency"], "index": U.MARKETS[market]["index"]})

    # ----------------------------------------------------------------- quant
    def pairs(self, market: str) -> dict:
        def run():
            px = self.stocks_px(market)
            if px.empty:
                raise LookupError("Prices are still downloading - try again in a minute.")
            bt = pairs.backtest(px, market)
            return {"scan": pairs.scan(px, market), "backtest": bt}
        return self.md.cached(("pairs", market), run)

    def pairs_payload(self, market: str) -> dict:
        r = self.pairs(market)
        bt = r["backtest"]
        return S.clean({"market": market, "scan": r["scan"][:40], "n_candidates": len(r["scan"]),
                        "backtest": {**_strip(bt, "daily", "monthly"),
                                     "curve": S.series_payload((1 + bt["monthly"]).cumprod(), 4),
                                     "years": S.calendar_years(bt["monthly"])}})

    def pair_detail(self, a: str, b: str) -> dict:
        if a not in U.BY_SYMBOL or b not in U.BY_SYMBOL or a == b:
            raise ValueError("choose two different stocks")
        market = U.BY_SYMBOL[a].market
        if U.BY_SYMBOL[b].market != market:
            raise ValueError("a pair must be two stocks from the same market")
        return S.clean(pairs.detail(self.require([a, b]), a, b, market=market))

    def trend(self) -> dict:
        return self.md.cached("trend", lambda: trend.backtest(self.require(trend.MARKETS)))

    def trend_payload(self) -> dict:
        return S.clean(_strip(self.trend(), "daily", "monthly"))

    # --------------------------------------------------------------- options
    def options(self, market: str) -> dict:
        def run():
            idx, vix = options.VOL_INDEX[market]
            px = self.require([idx, vix])
            st = options.strategies(px, market)
            return S.clean({"vol": options.vol_analysis(px, market), "strategies": _strip(st, "frame"),
                            "rate": float(options._rate_series(px, market).dropna().iloc[-1])})
        return self.md.cached(("options", market), run)

    # --------------------------------------------------------------- trades
    def trades(self) -> list[dict]:
        return self.md.cached("trades", lambda: trades.summary(self.px()))

    def trade(self, trade_id: str, params: dict | None = None) -> dict:
        params = {k: v for k, v in (params or {}).items() if v not in (None, 0, False)}
        if params:                 # what-if runs are quick; only the default replay is cached
            return trades.replay(self.px(), trade_id, params)
        return self.md.cached(("trade", trade_id), lambda: trades.replay(self.px(), trade_id))

    # ------------------------------------------------------------------ fund
    def desk_streams(self) -> dict[str, pd.Series]:
        def run():
            px = self.px()
            out = {}
            book = macro.oil_spread_book(px)
            if len(book["weekly"]):
                out["macro"] = _month_end((1 + book["weekly"]).resample("ME").prod() - 1)
            eq = [_month_end(self.equity(m)["monthly"]) for m in ("US", "IN")]
            out["equity"] = pd.concat(eq, axis=1, sort=True).mean(axis=1, skipna=True)
            pr = [_month_end(self.pairs(m)["backtest"]["monthly"]) for m in ("US", "IN")]
            pairs_m = pd.concat(pr, axis=1, sort=True).mean(axis=1, skipna=True)
            tr = _month_end(self.trend()["monthly"])
            q = pd.concat([pairs_m / max(1e-9, pairs_m.std()), tr / max(1e-9, tr.std())], axis=1, sort=True, keys=["p", "t"]).dropna()
            out["quant"] = q.mean(axis=1) * tr.std()             # equal risk in pairs and trend
            out["options"] = _month_end(options.desk_book(px))
            return out
        return self.md.cached("desk_streams", run)

    def cash_and_benchmarks(self) -> tuple[pd.Series, dict]:
        def run():
            px = self.px()
            cash = _month_end((px["^IRX"].dropna() / 100 / 12).resample("ME").mean()) if "^IRX" in px.columns else pd.Series(dtype=float)
            bench = {}
            if "^GSPC" in px.columns:
                bench["S&P 500"] = _month_end(S.monthly(px["^GSPC"].dropna()).pct_change())
            if "^NSEI" in px.columns:
                bench["NIFTY 50"] = _month_end(S.monthly(px["^NSEI"].dropna()).pct_change())
            if "^GSPC" in px.columns and "IEF" in px.columns:
                bench["60/40"] = 0.6 * bench["S&P 500"] + 0.4 * _month_end(S.monthly(px["IEF"].dropna()).pct_change())
            return cash, bench
        return self.md.cached("cash_bench", run)

    def fund(self, cfg: dict | None = None) -> dict:
        streams = self.desk_streams()
        cash, bench = self.cash_and_benchmarks()
        res = fund.build(streams, cash, bench, cfg)
        res["desk_now"] = self.desk_now()
        return S.clean(res)

    def desk_now(self) -> dict:
        """A one-line 'what is each desk doing today' for the fund page."""
        def run():
            px = self.px()
            out = {}
            book = macro.oil_spread_book(px)
            pos = book.get("position_now", {})
            out["macro"] = ("Long oil producers / short oil users (Brent trending up)" if pos.get("IN", pos.get("US", 0)) > 0
                            else "Short oil producers / long oil users (Brent trending down)")
            us = self.equity("US")["book"]
            out["equity"] = (f"{len(us['longs'])} longs / {len(us['shorts'])} shorts per market, "
                             f"gross {us['gross'] * 100:.0f}%, net {us['net'] * 100:+.0f}%")
            sc = [p for m in ("US", "IN") for p in self.pairs(m)["scan"] if abs(p["z"]) > 2 and p["level"]]
            tr = self.trend()
            longs = sum(1 for p in tr["positions"] if p["weight"] > 0)
            out["quant"] = f"{len(sc)} pairs with a wide gap; trend book long {longs} / short {len(tr['positions']) - longs} markets"
            vix = px["^VIX"].dropna()
            out["options"] = f"Selling 1-month volatility at VIX {vix.iloc[-1]:.1f}, buying 10% out-of-the-money puts"
            return out
        try:
            return self.md.cached("desk_now", run)
        except Exception as exc:                       # never break the fund page over a status line
            log.warning("desk_now failed: %s", exc)
            return {}

    # --------------------------------------------------------------- warm-up
    def warm_up(self) -> None:
        if self.warm["running"]:
            return
        self.warm.update(running=True, error=None)
        try:
            self.fund()
            self.monitor()
            for m in ("IN", "US"):
                self.oil(m)
                self.options(m)
            self.warm.update(done=True)
        except LookupError:
            pass
        except Exception as exc:
            log.exception("warm-up failed")
            self.warm["error"] = str(exc)
        finally:
            self.warm["running"] = False

    def warm_up_async(self) -> None:
        threading.Thread(target=self.warm_up, name="warm-up", daemon=True).start()

    def status(self) -> dict:
        st = self.md.status()
        return S.clean({**st, "computing": self.warm["running"], "computed": self.warm["done"],
                        "compute_error": self.warm["error"]})

