"""The two-state Markov-switching (hidden Markov) model."""

import numpy as np
import pandas as pd

from backend.models import regime


def test_recovers_calm_and_turbulent_states():
    rng = np.random.default_rng(5)
    T = 900
    state = np.zeros(T, dtype=int)
    P = np.array([[0.97, 0.03], [0.10, 0.90]])
    for t in range(1, T):
        state[t] = rng.choice(2, p=P[state[t - 1]])
    vols = np.array([0.015, 0.05])
    r = pd.Series(rng.normal(0, vols[state]), index=pd.date_range("2008-01-04", periods=T, freq="W-FRI"))
    fit = regime.fit(r, periods=52)
    calm, turb = fit["states"]
    assert calm["vol"] < turb["vol"]
    assert abs(calm["vol"] / np.sqrt(52) - 0.015) < 0.004 and abs(turb["vol"] / np.sqrt(52) - 0.05) < 0.012
    accuracy = ((fit["smoothed"].to_numpy() > 0.5).astype(int) == state).mean()
    assert accuracy > 0.85
    assert 0.8 < fit["transition"][0][0] < 1 and 0 <= fit["p_turbulent_next"] <= 1


def test_too_short_history_returns_nothing():
    assert regime.fit(pd.Series(np.random.default_rng(0).normal(size=30))) == {}
