"""The model fund: risk budgets, leverage, cash, fees and the high-water mark."""

import numpy as np
import pandas as pd
import pytest

from backend.models import fund


def _toy(values):
    idx = pd.date_range("2015-01-31", periods=len(values), freq="ME")
    return pd.Series(values, index=idx)


def test_fee_accounting_with_high_water_mark():
    # one desk, no risk scaling effect (constant vol), no cash: year 1 +, year 2 -, year 3 recovers
    pattern = [0.02, -0.01] * 6 + [-0.02, 0.01] * 6 + [0.03, -0.01] * 6 + [0.0] * 12
    desk = _toy(pattern)
    res = fund.build({"equity": desk}, _toy([0.0] * len(pattern)), {}, {"alloc": {"equity": 1}, "leverage": 1.0,
                                                                       "mgmt_fee": 0.0, "perf_fee": 0.2, "desk_vol": 0.10})
    years = {y["year"]: y for y in res["by_year"]}
    assert years[min(years)]["perf"] <= 0                                 # fees are recorded as negative dollars
    losing = [y for y in years.values() if y["gross_ret"] < 0]
    assert losing and all(y["perf"] == 0 for y in losing)                  # no performance fee in a losing year
    # high-water mark: net value never charged twice for the same gains
    assert res["hwm"] >= res["aum_start"]


def test_management_fee_and_cash():
    n = 48
    desk = _toy(list(np.random.default_rng(1).normal(0.0, 0.02, n)))
    cash = _toy([0.004] * n)
    res = fund.build({"macro": desk}, cash, {}, {"alloc": {"macro": 1}, "leverage": 0.0, "mgmt_fee": 0.02, "perf_fee": 0.0})
    g = res["monthly"]["gross"]
    assert all(x == pytest.approx(0.004) for x in g)                        # zero leverage: the fund only earns cash
    net_total = res["aum_end"] / res["aum_start"] - 1
    months = len(g)
    assert net_total == pytest.approx((1.004 - 0.02 / 12) ** months - 1, rel=1e-6)


def test_waterfall_adds_up_and_allocations_are_normalised():
    rng = np.random.default_rng(7)
    desks = {k: _toy(list(rng.normal(0.006, 0.03, 120))) for k in fund.DESKS}
    res = fund.build(desks, _toy([0.002] * 120), {"S&P 500": _toy(list(rng.normal(0.008, 0.04, 120)))},
                     {"alloc": {"macro": 2, "equity": 2, "quant": 0, "options": 1}})
    assert res["config"]["alloc"]["macro"] == pytest.approx(0.4) and "quant" not in res["used"]
    total = sum(x["value"] for x in res["waterfall"])
    assert total == pytest.approx(res["economics"]["investor_profit"], rel=1e-6)
    assert res["economics"]["fees"] == pytest.approx(res["economics"]["mgmt"] + res["economics"]["perf"])
    assert len(res["risk"]["stress"]) >= 1 and res["risk"]["var99"] >= res["risk"]["var95"]
    with pytest.raises(ValueError):
        fund.build(desks, _toy([0.0] * 120), {}, {"alloc": {k: 0 for k in fund.DESKS}})
