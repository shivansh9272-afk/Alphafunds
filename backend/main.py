"""
main.py
-------
The FastAPI application: JSON endpoints under /api, the web pages from
frontend/. Interactive API documentation: http://localhost:8100/api/docs
"""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from . import universe as U
from .config import ROOT, Settings, load_settings
from .data.service import MarketData
from .engine import Engine
from .models import equity as EQ
from .models import fund as FUND
from .models import options as OPT
from .models import stats as S

log = logging.getLogger(__name__)


# ---------------------------------------------------------------- request bodies
class Scenario(BaseModel):
    name: str = Field("Scenario", max_length=80)
    prob: float = Field(..., ge=0, le=100)
    brent: float = Field(..., gt=1, le=1000, description="Brent price at the horizon, US$ a barrel")
    vol_mult: float = Field(1.0, ge=0.1, le=5)
    windfall: float = Field(0.0, ge=0, le=1, description="probability of a windfall tax on producers")
    freeze: float = Field(0.0, ge=0, le=1, description="probability that pump prices are frozen")


class Assumptions(BaseModel):
    windfall_hit: float = Field(-0.12, ge=-0.6, le=0)
    freeze_passthrough: float = Field(0.30, ge=0, le=1.5)
    years: int = Field(10, ge=3, le=18)


class Pair(BaseModel):
    long: str
    short: str


class SimRequest(BaseModel):
    market: str = Field("IN", pattern="^(IN|US)$")
    scenarios: list[Scenario] = Field(..., min_length=1, max_length=8)
    horizon_weeks: int = Field(13, ge=2, le=52)
    assumptions: Assumptions = Assumptions()
    pair: Pair | None = None
    focus: str | None = None


class FundRequest(BaseModel):
    alloc: dict[str, float] = Field(default_factory=lambda: dict(FUND.DEFAULTS["alloc"]))
    leverage: float = Field(1.5, ge=0, le=4)
    mgmt_fee: float = Field(0.02, ge=0, le=0.05)
    perf_fee: float = Field(0.20, ge=0, le=0.5)
    hurdle: str = Field("none", pattern="^(none|cash)$")
    aum: float = Field(100e6, gt=0, le=1e12)
    desk_vol: float = Field(0.10, ge=0.02, le=0.3)
    start: str | None = Field(None, pattern=r"^\d{4}(-\d{2}(-\d{2})?)?$")


def create_app(settings: Settings | None = None, start_background: bool = True) -> FastAPI:
    settings = settings or load_settings()
    md = MarketData(settings)
    engine = Engine(md)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if start_background:
            md.start()
        yield
        md.stop()

    app = FastAPI(title="Alphafunds", version=__version__, docs_url="/api/docs", openapi_url="/api/openapi.json",
                  lifespan=lifespan)
    app.state.md = md
    app.state.engine = engine
    app.state.settings = settings

    def call(fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except LookupError as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    # ------------------------------------------------------------- system
    @app.get("/api/status")
    def status():
        return engine.status()

    @app.post("/api/data/refresh")
    def refresh():
        if md.state["running"]:
            return {"started": False, "message": "An update is already running."}
        threading.Thread(target=md.update, name="refresh", daemon=True).start()
        return {"started": True}

    @app.get("/api/instruments")
    def instruments():
        return [{"symbol": i.symbol, "ticker": U.short(i.symbol), "name": i.name, "market": i.market, "kind": i.kind,
                 "sector": i.sector, "asset_class": i.asset_class, "currency": i.currency, "segment": i.segment,
                 "trade_only": i.trade_only}
                for i in U.ALL]

    # -------------------------------------------------------------- fund
    @app.get("/api/fund/defaults")
    def fund_defaults():
        return {"defaults": FUND.DEFAULTS, "desks": FUND.DESKS}

    @app.post("/api/fund")
    def fund(req: FundRequest):
        return call(engine.fund, req.model_dump())

    # ------------------------------------------------------------- macro
    @app.get("/api/macro/monitor")
    def monitor():
        return call(engine.monitor)

    @app.get("/api/macro/oil")
    def oil(market: str = Query("IN", pattern="^(IN|US)$")):
        return call(engine.oil, market)

    @app.post("/api/macro/oil/simulate")
    def oil_simulate(req: SimRequest):
        body = req.model_dump()                 # probabilities are relative weights (they are normalised)
        return call(engine.oil_simulate, req.market, body)

    # ------------------------------------------------------------ equity
    @app.get("/api/equity")
    def equity_book(market: str = Query("US", pattern="^(IN|US)$"),
                    momentum: float = Query(EQ.DEFAULT_WEIGHTS["momentum"], ge=-1, le=1),
                    value: float = Query(EQ.DEFAULT_WEIGHTS["value"], ge=-1, le=1),
                    low_vol: float = Query(EQ.DEFAULT_WEIGHTS["low_vol"], ge=-1, le=1),
                    reversal: float = Query(EQ.DEFAULT_WEIGHTS["reversal"], ge=-1, le=1),
                    quantile: float = Query(0.2, ge=0.05, le=0.4),
                    sector_neutral: bool = True, beta_neutral: bool = True):
        w = {"momentum": momentum, "value": value, "low_vol": low_vol, "reversal": reversal}
        return call(engine.equity_payload, market, weights=w, quantile=quantile,
                    sector_neutral=sector_neutral, beta_neutral=beta_neutral)

    # ------------------------------------------------------------- quant
    @app.get("/api/quant/pairs")
    def quant_pairs(market: str = Query("US", pattern="^(IN|US)$")):
        return call(engine.pairs_payload, market)

    @app.get("/api/quant/pair")
    def quant_pair(a: str, b: str):
        return call(engine.pair_detail, a, b)

    @app.get("/api/quant/trend")
    def quant_trend():
        return call(engine.trend_payload)

    # ----------------------------------------------------------- options
    @app.get("/api/options")
    def options_desk(market: str = Query("US", pattern="^(IN|US)$")):
        return call(engine.options, market)

    @app.get("/api/options/price")
    def option_price(S0: float = Query(..., gt=0, alias="S"), K: float = Query(..., gt=0), T: float = Query(..., ge=0, le=10),
                     r: float = Query(0.04, ge=-0.05, le=0.5), sigma: float = Query(..., gt=0, le=5),
                     kind: str = Query("call", pattern="^(call|put)$")):
        return S.clean(OPT.bs(S0, K, T, r, sigma, kind))

    # ------------------------------------------------------------ trades
    @app.get("/api/trades")
    def trades_list():
        return call(engine.trades)

    @app.get("/api/trades/{trade_id}")
    def trade_replay(trade_id: str, entry_shift: int = Query(0, ge=-250, le=250), exit_shift: int = Query(0, ge=-500, le=500),
                     size: float | None = Query(None, gt=0, le=5), budget: float | None = Query(None, gt=0, le=0.5),
                     stop: float | None = Query(None, ge=0, le=2), structure: str | None = Query(None, pattern="^(linear|options|trend)$"),
                     flip: bool = False):
        return call(engine.trade, trade_id, {"entry_shift": entry_shift, "exit_shift": exit_shift, "size": size, "budget": budget,
                                             "stop": stop or None, "structure": structure, "flip": flip})

    # ------------------------------------------------------------- pages
    @app.exception_handler(Exception)
    async def unexpected(_request, exc):          # a readable message instead of a bare 500
        log.exception("Unhandled error")
        return JSONResponse(status_code=500, content={"detail": f"Internal error: {exc}"})

    frontend = Path(ROOT) / "frontend"
    app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
    return app
