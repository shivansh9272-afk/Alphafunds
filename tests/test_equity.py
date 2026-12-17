"""Long/short equity desk: factor research, book construction, neutrality."""

import pytest

from backend import universe as U
from backend.models import equity


@pytest.fixture(scope="module")
def us(px):
    return px[[i.symbol for i in U.stocks("US")]], px["^GSPC"]


def test_momentum_is_found_and_the_book_is_market_neutral(us):
    stocks, idx = us
    r = equity.backtest(stocks, idx, "US", {"momentum": 1.0, "value": 0, "low_vol": 0, "reversal": 0})
    mom = r["research"]["momentum"]
    assert mom["ic_mean"] > 0 and mom["ic_t"] > 2          # the simulator plants slowly-drifting trends
    assert abs(r["alpha_beta"]["beta"]) < 0.2
    b = r["book"]
    assert b["gross"] == pytest.approx(2.0, abs=0.6) and abs(b["beta"]) < 0.05
    assert len(b["longs"]) == len(b["shorts"]) == round(len(stocks.columns) * 0.2)
    assert all(x["weight"] > 0 for x in b["longs"]) and all(x["weight"] < 0 for x in b["shorts"])


def test_dollar_neutral_without_beta_scaling(us):
    stocks, idx = us
    r = equity.backtest(stocks, idx, "US", quantile=0.1, beta_neutral=False)
    assert r["book"]["net"] == pytest.approx(0.0, abs=1e-9)
    assert r["decomposition"]["avg_net"] == pytest.approx(0.0, abs=1e-9)


def test_weights_must_not_all_be_zero(us):
    stocks, idx = us
    with pytest.raises(ValueError):
        equity.backtest(stocks, idx, "US", {"momentum": 0, "value": 0, "low_vol": 0, "reversal": 0})
