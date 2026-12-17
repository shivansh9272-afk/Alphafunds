"""
regime.py
---------
Is the market calm or in crisis - and how likely is it to be in crisis next
week? A two-state Markov-switching model (a "hidden Markov model").

The idea: returns come from one of two hidden states - "calm" (small moves)
or "turbulent" (large moves) - and the state persists, switching with fixed
probabilities. The model learns, from the returns alone,

* each state's average return and volatility,
* the transition probabilities (e.g. calm stays calm 98% of weeks),
* the probability that we are in each state right now (filtered: using only
  data up to that week - what you would have known at the time),

which gives a forward-looking statement: P(turbulent next week) =
P(turbulent now) x P(stay) + P(calm now) x P(switch).

Estimation: the Baum-Welch (EM) algorithm with scaled forward-backward
passes (Hamilton, 1989; Rabiner, 1989).
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd


def _pdf(r: np.ndarray, mu: np.ndarray, sd: np.ndarray) -> np.ndarray:
    z = (r[:, None] - mu[None, :]) / sd[None, :]
    return np.exp(-0.5 * z * z) / (sd[None, :] * math.sqrt(2 * math.pi)) + 1e-300


def fit(r: pd.Series, periods: int = 52, n_iter: int = 300, tol: float = 1e-7) -> dict:
    """Fit a 2-state Gaussian HMM to returns r (state 1 = the more volatile)."""
    s = pd.Series(r, dtype=float).dropna()
    x = s.to_numpy()
    T = len(x)
    if T < 60:
        return {}
    mu = np.array([x.mean(), x.mean()])
    sd = np.array([x.std() * 0.7, x.std() * 1.7])
    A = np.array([[0.97, 0.03], [0.10, 0.90]])
    pi = np.array([0.8, 0.2])
    prev = -np.inf
    for _ in range(n_iter):
        B = _pdf(x, mu, sd)
        alpha = np.empty((T, 2))
        c = np.empty(T)
        alpha[0] = pi * B[0]
        c[0] = alpha[0].sum()
        alpha[0] /= c[0]
        for t in range(1, T):
            a = (alpha[t - 1] @ A) * B[t]
            c[t] = a.sum()
            alpha[t] = a / c[t]
        beta = np.empty((T, 2))
        beta[-1] = 1.0
        for t in range(T - 2, -1, -1):
            beta[t] = (A @ (B[t + 1] * beta[t + 1])) / c[t + 1]
        gamma = alpha * beta
        gamma /= gamma.sum(axis=1, keepdims=True)
        xi = np.zeros((2, 2))
        for t in range(T - 1):
            xi += alpha[t][:, None] * A * (B[t + 1] * beta[t + 1])[None, :] / c[t + 1]
        ll = float(np.log(c).sum())
        pi = gamma[0]
        A = xi / xi.sum(axis=1, keepdims=True)
        w = gamma / gamma.sum(axis=0, keepdims=True)
        mu = (w * x[:, None]).sum(axis=0)
        sd = np.sqrt((w * (x[:, None] - mu[None, :]) ** 2).sum(axis=0))
        sd = np.maximum(sd, x.std() * 0.05)
        if abs(ll - prev) < tol * max(1.0, abs(ll)):
            break
        prev = ll
    order = np.argsort(sd)                     # 0 = calm, 1 = turbulent
    mu, sd = mu[order], sd[order]
    A = A[np.ix_(order, order)]
    filt = alpha[:, order]
    smooth = gamma[:, order]
    now = filt[-1]
    nxt = now @ A
    four = now @ np.linalg.matrix_power(A, 4)
    return {
        "states": [
            {"name": "Calm", "mean": float(mu[0] * periods), "vol": float(sd[0] * math.sqrt(periods)),
             "stay": float(A[0, 0]), "duration": float(1 / max(1e-9, 1 - A[0, 0]))},
            {"name": "Turbulent", "mean": float(mu[1] * periods), "vol": float(sd[1] * math.sqrt(periods)),
             "stay": float(A[1, 1]), "duration": float(1 / max(1e-9, 1 - A[1, 1]))},
        ],
        "transition": A.tolist(),
        "p_turbulent_now": float(now[1]),
        "p_turbulent_next": float(nxt[1]),
        "p_turbulent_4": float(four[1]),
        "share_turbulent": float(smooth[:, 1].mean()),
        "filtered": pd.Series(filt[:, 1], index=s.index),
        "smoothed": pd.Series(smooth[:, 1], index=s.index),
        "loglik": ll,
        "n": T,
    }
