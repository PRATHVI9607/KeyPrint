"""Face gate (receiver side) - SIMULATED.

On the phone, `embed()` is an on-device face model (for example EdgeFace through LiteRT)
and liveness comes from the platform biometric stack. Here a face is a 128-d vector, so the
gate logic, thresholds and failure paths can be tested without a camera or a model.
The template never leaves the recipient's device and is never written into the video.
"""
import json
import os

import numpy as np

DIM = 128


def simulated_embedding(person: str, noise: float = 0.15, seed=None) -> np.ndarray:
    base = np.random.default_rng(abs(hash_str(person))).standard_normal(DIM)
    rng = np.random.default_rng(seed)
    v = base + noise * rng.standard_normal(DIM)
    return v / np.linalg.norm(v)


def hash_str(s: str) -> int:
    import hashlib
    return int.from_bytes(hashlib.sha256(s.encode()).digest()[:8], "big")


class FaceGate:
    def __init__(self, path: str, threshold: float = 0.75):
        self.path, self.threshold = path, threshold

    def enrol(self, embedding: np.ndarray):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump((embedding / np.linalg.norm(embedding)).tolist(), f)

    def verify(self, live: np.ndarray, live_ok: bool = True) -> bool:
        if not live_ok or not os.path.exists(self.path):
            return False
        try:
            with open(self.path) as f:
                t = np.array(json.load(f), dtype=float)
        except (OSError, ValueError):
            return False
        n = np.linalg.norm(live)
        if live.shape != t.shape or not np.isfinite(n) or n == 0:
            return False  # wrong size / zero / NaN embedding never passes
        return float(t @ (live / n)) >= self.threshold
