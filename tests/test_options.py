"""Options desk: Black-Scholes, Greeks, implied probabilities, volatility backtests."""

import math

import pytest

from backend.models import options as O


def test_black_scholes_parity_and_greeks():
    S, K, T, r, v = 100.0, 105.0, 0.5, 0.04, 0.25
    c, p = O.bs(S, K, T, r, v, "call"), O.bs(S, K, T, r, v, "put")
    assert c["price"] - p["price"] == pytest.approx(S - K * math.exp(-r * T), abs=1e-9)
    hull_c, hull_p = O.bs(42, 40, 0.5, 0.10, 0.20, "call"), O.bs(42, 40, 0.5, 0.10, 0.20, "put")
    assert hull_c["price"] == pytest.approx(4.76, abs=0.005) and hull_p["price"] == pytest.approx(0.81, abs=0.005)   # Hull's textbook example
    h = 1e-3
    up, dn = O.bs(S + h, K, T, r, v, "call")["price"], O.bs(S - h, K, T, r, v, "call")["price"]
    assert c["delta"] == pytest.approx((up - dn) / (2 * h), abs=1e-5)
    assert c["gamma"] == pytest.approx((up - 2 * c["price"] + dn) / h ** 2, rel=1e-3)
    assert c["vega"] == pytest.approx((O.bs(S, K, T, r, v + 0.01, "call")["price"] - O.bs(S, K, T, r, v - 0.01, "call")["price"]) / 2, rel=1e-3)
    assert c["theta"] == pytest.approx(-(O.bs(S, K, T + 1 / 365, r, v, "call")["price"] - O.bs(S, K, T - 1 / 365, r, v, "call")["price"]) / 2, rel=1e-2)
    assert p["delta"] == pytest.approx(c["delta"] - 1)
    assert O.bs(100, 90, 0, 0.04, 0.2, "put")["price"] == 0


def test_implied_probabilities():
    assert O.implied_prob_below(100, 100, 0.25, 0.2) == pytest.approx(0.5, abs=0.03)
    assert O.implied_prob_below(100, 80, 1 / 12, 0.2) < 0.01 < O.implied_prob_below(100, 80, 1 / 12, 0.6)


def test_volatility_desk_on_the_simulated_market(px):
    v = O.vol_analysis(px, "US")
    assert v["vrp_mean"] > 0 and 0.5 < v["vrp_positive"] <= 1           # the simulator's VIX carries a premium
    assert 0 <= v["vix_percentile"] <= 1 and len(v["probs"]) == 4
    s = O.strategies(px, "US")
    f = s["frame"]
    assert s["months"] > 150
    assert f["hedged_straddle"].std() < f["short_straddle"].std()        # hedging removes the direction
    assert f["tail_hedge"].max() > 0.03 and (f["tail_hedge"] > 0).mean() < 0.2   # puts: usually a small loss, rarely a big payoff
    assert f["tail_hedge"].median() > -0.01
    assert len(O.desk_book(px)) > 150


def test_javascript_black_scholes_matches_python():
    """The option lab prices options in the browser; it must agree with the backend."""
    import shutil
    import subprocess
    from pathlib import Path

    if shutil.which("node") is None:
        pytest.skip("Node.js is not installed")
    src = (Path(__file__).resolve().parent.parent / "frontend/assets/js/pages/options.js").read_text(encoding="utf-8")
    code = src[src.index("const erf = (x) =>"):src.index("// ------------------------------------------------------------------- page")]
    code = code.replace("export function bs", "function bs")
    cases = [(42, 40, 0.5, 0.1, 0.2, "call"), (42, 40, 0.5, 0.1, 0.2, "put"), (6700, 6000, 30 / 365, 0.04, 0.35, "put")]
    js = code + "\nconsole.log(JSON.stringify(%s.map(a => bs(...a))))" % repr([list(c) for c in cases]).replace("'", '"')
    out = __import__("json").loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=60).stdout)
    for case, got in zip(cases, out):
        ref = O.bs(*case)
        for k in ("price", "delta", "gamma", "vega", "theta"):
            assert got[k] == pytest.approx(ref[k], rel=1e-5, abs=1e-7), (case, k)
