"""KP-Place: choose which one-second segments are stored in two variants.

This is a heuristic stand-in for the learned scheduler described in the PRD. It ranks
segments by how well a faint mark survives compression there (spatial detail) and by
motion, which is where a viewer is least likely to inspect pixels. The learned version
replaces `score_segments` and keeps the same interface.
"""
import math

import cv2
import numpy as np


def score_segments(frames, fps, h):
    n = len(frames) // fps
    detail, motion = np.zeros(n), np.zeros(n)
    for i in range(n):
        seg = frames[i * fps:(i + 1) * fps, :h]
        small = [cv2.resize(f, (160, 90), interpolation=cv2.INTER_AREA) for f in seg[:: max(1, fps // 6)]]
        detail[i] = np.mean([np.abs(cv2.Laplacian(s, cv2.CV_16S)).mean() for s in small])
        motion[i] = np.mean([np.abs(a.astype(np.int16) - b.astype(np.int16)).mean()
                             for a, b in zip(small[:-1], small[1:])]) if len(small) > 1 else 0.0
    z = lambda x: (x - x.mean()) / (x.std() + 1e-9)
    return z(detail) + 0.5 * z(motion)


def choose_dual(frames, fps, h, fraction):
    n = len(frames) // fps
    k = min(n, max(1, math.ceil(fraction * n)))
    if k >= n:
        return list(range(n))
    s = score_segments(frames, fps, h)
    return sorted(int(i) for i in np.argsort(-s)[:k])
