"""Macro desk: oil betas, event studies, the scenario simulator, the systematic book."""

import pytest

from backend.models import macro


def test_oil_betas_have_the_right_signs(px):
    sens = macro.sensitivity(px, "IN")
    by = {c["symbol"]: c for c in sens["companies"]}
    assert set(by) == set(macro.OIL_SETS["IN"]["companies"])
    for s in ("ONGC.NS", "OIL.NS"):
        assert by[s]["beta"] > 0.2 and by[s]["beta_t"] > 2           # producers gain when crude rises
    for s in ("IOC.NS", "BPCL.NS", "HINDPETRO.NS"):
        assert by[s]["beta"] < 0 and by[s]["beta_up"] < by[s]["beta_down"]   # state refiners: hurt most by rises
        assert by[s]["per_10"] < 0
    assert len(sens["rolling"]["ONGC.NS"]["values"]) > 100
    us = {c["symbol"]: c for c in macro.sensitivity(px, "US")["companies"]}
    assert us["XOM"]["beta"] > 0 and us["DAL"]["beta"] < 0


def test_event_study(px):
    ev = macro.events(px, "IN")
    titles = [e["title"] for e in ev["events"]]
    assert "Russia invades Ukraine" in titles and "India's windfall tax on oil producers" in titles
    tax = next(e for e in ev["events"] if e["date"] == "2022-07-01")
    assert tax["stocks"]["ONGC.NS"]["raw"]["d1"] < -0.05                   # the simulated windfall tax hit
    for e in ev["events"]:
        for w in ("d1", "d5", "d20", "d60"):
            assert w in e["brent"]


def _scen(brent, **kw):
    return [{"name": "only", "prob": 1.0, "brent": brent, "vol_mult": 1.0, "windfall": 0.0, "freeze": 0.0, **kw}]


def test_simulator_reacts_to_oil_and_policy(px):
    now = float(px["BZ=F"].dropna().iloc[-1])
    up = macro.simulate(px, "IN", _scen(now * 1.5), 13, n_paths=6000)
    by = {c["symbol"]: c for c in up["companies"]}
    assert by["ONGC.NS"]["mean"] > by["BPCL.NS"]["mean"]
    assert up["brent"]["median"] == pytest.approx(now * 1.5, rel=0.08)
    assert by["BPCL.NS"]["p_down20"] > by["ONGC.NS"]["p_down20"]
    taxed = macro.simulate(px, "IN", _scen(now * 1.5, windfall=1.0), 13, n_paths=6000)
    t_by = {c["symbol"]: c for c in taxed["companies"]}
    ratio = (1 + t_by["ONGC.NS"]["median"]) / (1 + by["ONGC.NS"]["median"])
    assert ratio == pytest.approx(0.88, abs=0.02)                         # the default -12% windfall hit
    frozen = macro.simulate(px, "IN", _scen(now * 1.5, freeze=1.0), 13, n_paths=6000)
    assert {c["symbol"]: c for c in frozen["companies"]}["IOC.NS"]["mean"] < by["IOC.NS"]["mean"] - 0.05


def test_simulator_mixture_pair_and_histograms(px):
    now = float(px["BZ=F"].dropna().iloc[-1])
    sc = macro.default_scenarios(now)
    r = macro.simulate(px, "IN", sc, 26, pair={"long": "ONGC.NS", "short": "BPCL.NS"}, focus="BPCL.NS", n_paths=8000)
    assert sum(s["paths"] for s in r["scenarios"]) == r["paths"]
    assert [round(s["prob"], 2) for s in r["scenarios"]] == [0.3, 0.5, 0.2]
    total = sum(sum(h) for h in r["hist"]["by_scenario"])
    assert total == pytest.approx(1.0, abs=1e-9) and r["focus"] == "BPCL.NS"
    c = {x["symbol"]: x for x in r["companies"]}
    for x in c.values():
        assert x["p5"] <= x["p25"] <= x["median"] <= x["p75"] <= x["p95"] and 0 <= x["p_down20"] <= x["p_down10"] <= 1
    assert r["pair"]["mean"] == pytest.approx(c["ONGC.NS"]["mean"] - c["BPCL.NS"]["mean"], abs=1e-9)
    again = macro.simulate(px, "IN", sc, 26, pair={"long": "ONGC.NS", "short": "BPCL.NS"}, focus="BPCL.NS", n_paths=8000)
    assert again["companies"] == r["companies"]                            # same seed, same answer
    with pytest.raises(ValueError):
        macro.simulate(px, "IN", [{**sc[0], "prob": 0}], 13)


def test_monitor_and_systematic_book(px):
    m = macro.monitor(px)
    assert {r["symbol"] for r in m["rows"]} >= {"^GSPC", "BZ=F", "INR=X", "^TNX"}
    assert len(m["corr"]["matrix"]) == len(m["corr"]["symbols"]) and m["curve"]["values"]
    assert 0 <= m["regimes"]["BZ=F"]["p_turbulent_next"] <= 1
    book = macro.oil_spread_book(px)
    assert set(book["books"]) == {"IN", "US"} and len(book["weekly"]) > 500
    assert 0.05 < book["weekly"].std() * 52 ** 0.5 < 0.16                 # roughly the 10% volatility target
