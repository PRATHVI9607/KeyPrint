import os

import cv2
import numpy as np
import pytest

from keyprint import video

W, H, FPS, N = 640, 360, 30, 4
BITS = [0, 1, 1, 0]


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    d = tmp_path_factory.mktemp("wm")
    video.synth_clip(str(d / "c.mp4"), N)
    fr = video.read_yuv(str(d / "c.mp4"), W, H, FPS)
    ea, eb = video.Encoder(W, H, FPS), video.Encoder(W, H, FPS)
    psnrs = []
    for i in range(N):
        seg = fr[i * FPS:(i + 1) * FPS]
        delta = video.mark_field(seg[:, :H], os.urandom(16))
        a, b = video.embed(seg, +1, 1.7, delta), video.embed(seg, -1, 1.7, delta)
        psnrs += [video.psnr(a[:, :H], seg[:, :H]), video.psnr(b[:, :H], seg[:, :H])]
        ea.write(a), eb.write(b)
    A, B = video.decode_luma(ea.finish(), W, H), video.decode_luma(eb.finish(), W, H)
    leak = np.concatenate([(B if b else A)[i * FPS:(i + 1) * FPS] for i, b in enumerate(BITS)])
    return dict(A=A, B=B, leak=leak, psnr=min(psnrs), d=d)


def _check(w, leak):
    y, _ = video.detect_bits(leak, w["A"], w["B"], range(N), FPS, H)
    assert len(y) == N, y
    assert all((y[i] > 0) == bool(b) and abs(y[i]) > .5 for i, b in enumerate(BITS)), y


def test_embed_psnr(world):
    assert world["psnr"] >= 42


def test_detect_clean(world):
    _check(world, world["leak"])


def _crf(L, crf):
    enc = video.Encoder(W, H, FPS, crf)
    yuv = np.full((len(L), H * 3 // 2, W), 128, np.uint8)
    yuv[:, :H] = L
    enc.write(yuv)
    return video.decode_luma(enc.finish(), W, H)


def test_detect_crf35(world):
    _check(world, _crf(world["leak"], 35))


def test_detect_crop15_resize(world):
    m, n = int(H * .075), int(W * .075)
    L = np.stack([cv2.resize(f[m:H - m, n:W - n], (W, H), interpolation=cv2.INTER_CUBIC) for f in world["leak"]])
    _check(world, L)


def test_detect_frame_drop10(world):
    keep = np.sort(np.random.default_rng(3).choice(len(world["leak"]), int(len(world["leak"]) * .9), replace=False))
    _check(world, world["leak"][keep])
