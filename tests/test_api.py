"""The whole API end to end, against the simulated market."""

import pytest


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def test_status_and_instruments(client):
    st = ok(client.get("/api/status"))
    assert st["mode"] == "synthetic" and st["ready"] and st["symbols"] == st["expected_symbols"]
    inst = ok(client.get("/api/instruments"))
    assert any(i["symbol"] == "ONGC.NS" and i["segment"] == "upstream" for i in inst)


def test_fund_endpoint(client):
    d = ok(client.post("/api/fund", json={}))
    assert set(d["used"]) == {"macro", "equity", "quant", "options"}
    assert d["stats"]["net"]["cagr"] < d["stats"]["gross"]["cagr"]            # fees cost something
    assert {"S&P 500", "NIFTY 50", "60/40"} <= set(d["stats"])
    assert set(d["desk_now"]) == {"macro", "equity", "quant", "options"}
    d2 = ok(client.post("/api/fund", json={"leverage": 3, "mgmt_fee": 0.01, "perf_fee": 0.1, "hurdle": "cash", "start": "2018"}))
    assert d2["start"] >= "2018" and d2["stats"]["gross"]["vol"] > d["stats"]["gross"]["vol"]
    assert client.post("/api/fund", json={"leverage": 9}).status_code == 422
    assert client.post("/api/fund", json={"alloc": {"macro": 0, "equity": 0, "quant": 0, "options": 0}}).status_code == 400


def test_macro_endpoints(client):
    m = ok(client.get("/api/macro/monitor"))
    assert m["rows"] and m["regimes"]
    o = ok(client.get("/api/macro/oil?market=IN"))
    assert len(o["sensitivity"]["companies"]) == 6 and len(o["scenarios"]) == 3 and o["events"]["events"]
    body = {"market": "IN", "horizon_weeks": 13, "scenarios": [{**s, "prob": s["prob"] * 100} for s in o["scenarios"]],
            "pair": {"long": "ONGC.NS", "short": "IOC.NS"}, "focus": "IOC.NS"}
    sim = ok(client.post("/api/macro/oil/simulate", json=body))
    assert sim["focus"] == "IOC.NS" and sim["pair"]["long"] == "ONGC.NS"
    assert client.post("/api/macro/oil/simulate", json={**body, "scenarios": []}).status_code == 422
    assert client.post("/api/macro/oil/simulate", json={**body, "market": "XX"}).status_code == 422
    assert client.get("/api/macro/oil?market=JP").status_code == 422
    us = ok(client.get("/api/macro/oil?market=US"))
    assert us["currency"] == "USD" and len(us["sensitivity"]["companies"]) == 8


def test_desk_endpoints(client):
    e = ok(client.get("/api/equity?market=IN&momentum=1&value=0&low_vol=0&reversal=0&quantile=0.3"))
    assert e["currency"] == "INR" and e["quantile"] == 0.3 and e["book"]["longs"]
    q = ok(client.get("/api/quant/pairs?market=US"))
    assert q["scan"] and q["backtest"]["curve"]["values"]
    p = ok(client.get("/api/quant/pair?a=KO&b=PEP"))
    assert len(p["z"]) == len(p["dates"]) and p["signal"]
    assert client.get("/api/quant/pair?a=KO&b=TCS.NS").status_code == 400
    assert client.get("/api/quant/pair?a=KO&b=KO").status_code == 400
    t = ok(client.get("/api/quant/trend"))
    assert t["positions"] and t["spx_curve"]
    for m in ("US", "IN"):
        o = ok(client.get(f"/api/options?market={m}"))
        assert o["vol"]["vix"] > 0 and o["strategies"]["months"] > 100
    bs = ok(client.get("/api/options/price?S=100&K=100&T=0.5&r=0.04&sigma=0.25&kind=call"))
    assert bs["price"] == pytest.approx(8.008, abs=0.001)


def test_pages_are_served(client):
    for path in ("/", "/macro.html", "/equity.html", "/quant.html", "/options.html", "/playbook.html",
                 "/assets/js/core/ui.js", "/assets/css/app.css", "/assets/vendor/chart.umd.min.js"):
        assert client.get(path).status_code == 200, path


def test_503_while_prices_download(tmp_path, monkeypatch):
    monkeypatch.setenv("ALPHAFUNDS_DATA_MODE", "synthetic")
    monkeypatch.setenv("ALPHAFUNDS_DATA_DIR", str(tmp_path))
    from fastapi.testclient import TestClient

    from backend.main import create_app

    c = TestClient(create_app(start_background=False))
    r = c.post("/api/fund", json={})
    assert r.status_code == 503 and "downloading" in r.json()["detail"]
