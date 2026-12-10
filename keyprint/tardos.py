"""Tardos-style accusation (symmetric score of Skoric, Katzenbeisser and Celik).

Each recipient's code word is drawn independently, which is why a new recipient can be
added later without touching anyone else. Erased positions (segments the detector could
not read) are skipped. The decision threshold uses a Gaussian approximation of the innocent
score distribution; with few usable segments the approximation is rough, so treat the
reported z-values as indicative and use the matched-segment counts as a cross-check.
"""
import math

from scipy.stats import norm


def term(x, y, p):
    g1, g0 = math.sqrt((1 - p) / p), math.sqrt(p / (1 - p))
    if y == 1:
        return g1 if x == 1 else -g0
    return g0 if x == 0 else -g1


def accuse(users, y, p, false_accuse=1e-6):
    """users: {name: {segment: bit}}, y: {segment: observed bit}, p: {segment: bias}."""
    m = len(y)
    out = []
    for name, code in users.items():
        s = sum(term(code[i], y[i], p[i]) for i in y if i in code)
        match = sum(1 for i in y if i in code and code[i] == y[i])
        out.append({"user": name, "score": s, "z": s / math.sqrt(m) if m else 0.0, "matched": match})
    out.sort(key=lambda r: -r["z"])
    thr = float(norm.isf(false_accuse / max(1, len(users))))
    accused = [r["user"] for r in out if r["z"] >= thr]
    return {"ranking": out, "threshold_z": thr, "accused": accused, "usable_segments": m}
