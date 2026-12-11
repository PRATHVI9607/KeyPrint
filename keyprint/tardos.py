"""Tardos-style accusation (symmetric score of Skoric, Katzenbeisser and Celik), soft input.

Each recipient's code word is drawn independently, which is why a new recipient can be
added later without touching anyone else. The detector gives a soft bit y in [-1, 1] per
segment (+1 = bit 1); an unreadable segment is simply absent (or y = 0). Innocent code words
are independent of y, so S_j = sum y_i g(x_ji, p_i) has mean 0 and variance <= 1 per term and
the false-accusation bound below holds even if the detector's calibration is wrong.

Threshold: exact Chernoff bound P(S >= s) <= exp(min_lam psi(lam) - lam*s), with psi the
log moment generating function of the innocent score; accuse iff the bound is <= eps/N.
"""
import math

import numpy as np
from scipy.optimize import brentq, minimize_scalar

NUIDA = (0.2113, 0.7887)  # Nuida two-point bias, good for up to 3 colluders


def _g(p):
    return np.sqrt((1 - p) / p), np.sqrt(p / (1 - p))  # g(1), -g(0)


def term(x, y, p):
    g1, g0 = _g(p)
    return y * (g1 if x == 1 else -g0)


def _log_tail(s, y, p):
    """min over lam in (0, 50] of psi(lam) - lam*s (log of the Chernoff tail bound)."""
    g1, g0 = _g(p)
    a, b, lp, lq = y * g1, -y * g0, np.log(p), np.log1p(-p)
    f = lambda lam: float(np.logaddexp(lp + lam * a, lq + lam * b).sum() - lam * s)
    r = minimize_scalar(f, bounds=(1e-9, 50), method="bounded", options={"xatol": 1e-6})
    return min(0.0, r.fun, f(50.0))


def threshold(y, p, n_users, false_accuse):
    """Smallest score s with Chernoff tail <= false_accuse / n_users (inf if unreachable)."""
    yv = np.array(list(y.values()), float)
    pv = np.array([p[i] for i in y], float)
    if not len(yv):
        return math.inf
    target = -math.log(max(1, n_users) / false_accuse)
    hi = float(np.sum(np.abs(yv) * np.maximum(*_g(pv))))
    f = lambda s: _log_tail(s, yv, pv) - target
    if f(hi) > 0:
        return math.inf
    return brentq(f, 0.0, hi, xtol=1e-6)


def accuse(users, y, p, false_accuse=1e-6):
    """users: {name: {segment: bit}}, y: {segment: soft bit in [-1,1]}, p: {segment: bias}."""
    m = len(y)
    norm = math.sqrt(sum(v * v for v in y.values())) or math.inf   # display scale only
    out = []
    for name, code in users.items():
        s = sum(term(code[i], y[i], p[i]) for i in y if i in code)
        match = sum(1 for i in y if i in code and (code[i] == 1) == (y[i] > 0) and y[i] != 0)
        out.append({"user": name, "score": s, "z": s / norm, "matched": match})
    out.sort(key=lambda r: -r["z"])
    s_thr = threshold(y, p, len(users), false_accuse)
    accused = [r["user"] for r in out if r["score"] >= s_thr]
    return {"ranking": out, "threshold": s_thr, "threshold_z": s_thr / norm,
            "accused": accused, "usable_segments": m}
