"""How many dual segments are needed? Monte Carlo of Tardos accusation (no video involved).

Single leaker with a fraction of observed bits flipped (compression errors), and two colluders
who pick uniformly where their bits differ. Target: false accusation of any innocent <= 1e-6.
"""
import json, sys
import numpy as np
from scipy.stats import norm

rng = np.random.default_rng(2026)


def draw_p(m, t, trials):
    if t >= 0.5:
        return np.full((trials, m), 0.5)
    lo, hi = np.arcsin(np.sqrt(t)), np.arccos(np.sqrt(t))
    return np.sin(rng.uniform(lo, hi, (trials, m))) ** 2


def term(x, y, p):
    g1, g0 = np.sqrt((1 - p) / p), np.sqrt(p / (1 - p))
    return np.where(y == 1, np.where(x == 1, g1, -g0), np.where(x == 0, g0, -g1))


def catch(m, t, N, err, trials=4000, colluders=1):
    p = draw_p(m, t, trials)
    xs = [(rng.random((trials, m)) < p).astype(int) for _ in range(colluders)]
    if colluders == 1:
        y = xs[0]
    else:
        same = xs[0] == xs[1]
        y = np.where(same, xs[0], rng.integers(0, 2, (trials, m)))
    y = y ^ (rng.random((trials, m)) < err).astype(int)
    thr = norm.isf(1e-6 / N)
    z = [term(x, y, p).sum(1) / np.sqrt(m) for x in xs]
    best = np.maximum.reduce(z)
    return float((best >= thr).mean()), float(thr)


def need(t, N, err, colluders=1, target=0.99):
    for m in range(12, 400, 2):
        c, _ = catch(m, t, N, err, 1500, colluders)
        if c >= target:
            return m
    return None


out = {"single_leaker": {}, "two_colluders": {}, "catch_at_39": {}}
for t in (0.05, 0.2, 0.5):
    for N in (10, 100):
        for err in (0.0, 0.05, 0.10):
            out["single_leaker"][f"t={t} N={N} err={err}"] = need(t, N, err)
for t in (0.05, 0.2, 0.5):
    for N in (10,):
        out["two_colluders"][f"t={t} N={N} err=0.05"] = need(t, N, 0.05, 2)
for t in (0.05, 0.2, 0.5):
    for N in (10, 100):
        out["catch_at_39"][f"t={t} N={N} err=0"] = catch(39, t, N, 0.0)[0]
print(json.dumps(out, indent=1))
json.dump(out, open("bench/montecarlo.json", "w"), indent=1)
