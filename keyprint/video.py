"""Video helpers: decode to YUV, closed-GOP H.264 encode, GOP splitting, watermark.

The watermark is a classical stand-in for the learned one-bit mark planned for the phone
(see PRD.md, module KP-Mark): a motion-following band-limited mark (v2, docs/design/watermark-v2.md).
"""
import json
import os
import subprocess
import tempfile

import cv2
import numpy as np


def _ff(args, **kw):
    return subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + args, check=True, **kw)


def probe(path):
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate,duration,codec_name", "-of", "json", path],
                       capture_output=True, text=True, check=True)
    return json.loads(p.stdout)["streams"][0]


def read_yuv(path, w, h, fps, max_seconds=None):
    """Decode to (T, h*3/2, w) uint8 I420 frames at a fixed size and frame rate."""
    cmd = ["-i", path] + (["-t", str(max_seconds)] if max_seconds else []) + \
          ["-vf", f"scale={w}:{h}:flags=bicubic,fps={fps}", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"]
    p = _ff(cmd, capture_output=True)
    a = np.frombuffer(p.stdout, np.uint8)
    return a.reshape(-1, h * 3 // 2, w)


def decode_luma(path_or_bytes, w, h, fps=None):
    """Decode any video (or Annex-B bytes) to (T, h, w) uint8 luma at the given size."""
    tmp = None
    src = path_or_bytes
    if isinstance(path_or_bytes, (bytes, bytearray)):
        fd, tmp = tempfile.mkstemp(suffix=".h264")
        os.write(fd, path_or_bytes)
        os.close(fd)
        src = tmp
    try:
        vf = f"scale={w}:{h}:flags=bicubic" + (f",fps={fps}" if fps else "")
        p = _ff(["-i", src, "-vf", vf, "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"], capture_output=True)
    finally:
        if tmp:
            os.remove(tmp)
    a = np.frombuffer(p.stdout, np.uint8).reshape(-1, h * 3 // 2, w)
    return a[:, :h]


SEG_FRAMES = 15  # frames per watermark segment (= one GOP); manifests carry it as "seg"


class Encoder:
    """Closed-GOP H.264 encoder: one IDR per `fps` frames, no B-frames, no scene cut,
    parameter sets repeated, so any GOP can be swapped for another encoded the same way."""

    def __init__(self, w, h, fps, crf=23, preset="veryfast", keyint=None):
        keyint = keyint or fps
        fd, self.path = tempfile.mkstemp(suffix=".h264")
        os.close(fd)
        self.p = subprocess.Popen(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p",
             "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
             "-x264-params", f"keyint={keyint}:min-keyint={keyint}:scenecut=0:open-gop=0:bframes=0:repeat-headers=1",
             "-f", "h264", self.path], stdin=subprocess.PIPE)

    def write(self, frames):
        self.p.stdin.write(np.ascontiguousarray(frames).tobytes())

    def finish(self) -> bytes:
        try:
            self.p.stdin.close()
            if self.p.wait(timeout=600) != 0:
                raise RuntimeError("ffmpeg encode failed")
            with open(self.path, "rb") as f:
                return f.read()
        except subprocess.TimeoutExpired:
            self.p.kill()
            raise RuntimeError("ffmpeg encode timed out")
        finally:  # never leak the temp file, even on failure
            if os.path.exists(self.path):
                os.remove(self.path)


def split_gops(raw: bytes):
    """Split an Annex-B stream into GOPs; each starts at the SPS that precedes an IDR."""
    starts, i = [], raw.find(b"\x00\x00\x01")
    while i != -1:
        if raw[i + 3] & 0x1F == 7:
            starts.append(i - 1 if i > 0 and raw[i - 1] == 0 else i)
        i = raw.find(b"\x00\x00\x01", i + 3)
    return [raw[a:b] for a, b in zip(starts, starts[1:] + [len(raw)])]


def mux_mp4(annexb: bytes, fps, out_path):
    fd, tmp = tempfile.mkstemp(suffix=".h264")
    os.write(fd, annexb)
    os.close(fd)
    try:
        _ff(["-r", str(fps), "-f", "h264", "-i", tmp, "-c", "copy", out_path])
    finally:
        os.remove(tmp)


# ---------------------------------------------------------------- watermark (v2)
# Motion-following band-limited mark with a perceptual mask. A and B differ only in sign. The
# detector is non-blind: it correlates (leak - mean(A,B)) with the decoded difference A-B, so it
# never regenerates the pattern. See docs/design/watermark-v2.md.

def _unit(x):
    return x / (np.sqrt(np.mean(x * x)) + 1e-9)


def _mask(y):
    """Perceptual weight: more mark in textured mid-tone areas, none in near-black/white.
    The sigma-8 smoothing is done at 1/4 resolution (same result up to interpolation, ~4x cheaper)."""
    h, w = y.shape
    sm = lambda x: cv2.resize(cv2.GaussianBlur(cv2.resize(x, (w // 4, h // 4), interpolation=cv2.INTER_AREA), (0, 0), 2),
                              (w, h), interpolation=cv2.INTER_LINEAR)
    lp, act = sm(y), sm(np.abs(y - cv2.GaussianBlur(y, (0, 0), 2)))
    m = np.clip(act / 4, .6, 1.6) * np.clip(lp / 64, .3, 1) * ((lp > 20) & (lp < 235))
    return _unit(m)


def mark_field(Y, key, cell=None, K=10, blend=0.75):
    """Unit-rms mark (T,h,w) for one segment of luma Y (T,h,w uint8). The base pattern is a
    cubic-upsampled random grid that changes every K frames; it is carried along the optical
    flow of the content so the mark moves with the picture."""
    T, h, w = Y.shape
    cell = cell or h // 15
    rng = np.random.default_rng(int.from_bytes(key, "big"))
    g = rng.standard_normal((T // K + 2, max(2, h // cell), max(2, w // cell))).astype(np.float32)
    R = [cv2.resize(x, (w, h), interpolation=cv2.INTER_CUBIC) for x in g]
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST)
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    out, Pa = np.empty((T, h, w), np.float32), None
    for t in range(T):
        k, f = divmod(t, K)
        P = _unit((1 - f / K) * R[k] + (f / K) * R[k + 1])
        if Pa is None:
            Pa = P
        else:
            fl = dis.calc(np.ascontiguousarray(Y[t]), np.ascontiguousarray(Y[t - 1]), None)
            prev = cv2.remap(Pa, gx + fl[..., 0], gy + fl[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            Pa = _unit(blend * prev + (1 - blend) * P)
        out[t] = Pa * _mask(Y[t].astype(np.float32))
    return out


def embed(frames, sign, alpha, delta):
    """Add sign*alpha*delta to the luma of every frame of a segment (frames: (T, h*3/2, w))."""
    h = delta.shape[1]
    out = frames.copy()
    y = out[:, :h].astype(np.float32) + sign * alpha * delta
    out[:, :h] = np.clip(np.rint(y), 0, 255).astype(np.uint8)
    return out


def embed_seg(Y, s, key, alpha=1.7, cell=None, K=10):
    """Design-doc entry point: marked luma for variant s (+1 = A, -1 = B)."""
    return np.clip(np.rint(Y.astype(np.float32) + s * alpha * mark_field(Y, key, cell, K)), 0, 255).astype(np.uint8)


_u8 = lambda x: np.clip(np.rint(x), 0, 255).astype(np.uint8)


def _nthumb(f):
    t = cv2.resize(f.astype(np.float32), (32, 18), interpolation=cv2.INTER_AREA).astype(np.float32)
    return (t - t.mean()) / (t.std() + 1e-3)


def track_time(Lt, Mt, start=0, win=4):
    """Leak frame index for every reference frame from normalised thumbnails Lt (leak) and Mt
    (reference). Each frame is matched inside a window around the running offset, so it follows
    dropped / duplicated frames."""
    idx, off = np.zeros(len(Mt), int), start
    for t in range(len(Mt)):
        cur = min(max(t + off, 0), len(Lt) - 1)
        c = np.arange(max(0, t + off - win), min(len(Lt), t + off + win + 1))
        if len(c) == 0:
            idx[t] = cur
            continue
        cost = ((Lt[c] - Mt[t]) ** 2).mean((1, 2))
        j = c[cost.argmin()]
        if cur in c and cost[cur - c[0]] <= cost.min() * 1.05 + 0.02:
            j = cur
        idx[t], off = j, int(j) - t
    return idx


def _global_offset(Lt, Mt, search):
    """Coarse frame offset of the leak vs the reference (thumbnail MSE over sample frames)."""
    T = min(len(Lt), len(Mt))
    if T < 2 * search + 4:
        return 0
    ts = np.linspace(search + 1, min(T - search - 2, 2 * search + 6), 24).astype(int)  # early frames: little drop drift yet
    cost = {sh: float(np.mean([((Lt[t + sh] - Mt[t]) ** 2).mean() for t in ts])) for sh in range(-search, search + 1)}
    best = min(cost, key=cost.get)
    return 0 if cost[0] <= cost[best] * 1.05 + 0.02 else best


def _register(Ls, M):
    """Affine warp (template->input convention) that maps master frames onto the leak, or None."""
    n, (h, w) = len(M), M.shape[1:]
    orb, bf, mats = cv2.ORB_create(2000), cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True), []
    for t in np.linspace(0, n - 1, 10).astype(int):
        ka, da = orb.detectAndCompute(_u8(Ls[t]), None)
        kb, db = orb.detectAndCompute(_u8(M[t]), None)
        if da is None or db is None or len(ka) < 12 or len(kb) < 12:
            continue
        ms = bf.match(da, db)
        if len(ms) < 12:
            continue
        pa = np.float32([ka[m.queryIdx].pt for m in ms])
        pb = np.float32([kb[m.trainIdx].pt for m in ms])
        Mx, inl = cv2.estimateAffinePartial2D(pa, pb, method=cv2.RANSAC, ransacReprojThreshold=3)
        if Mx is not None and inl.sum() >= 12:
            mats.append(Mx)
    orb_ok = len(mats) >= 2
    init = cv2.invertAffineTransform(np.median(np.stack(mats), 0)).astype(np.float32) if orb_ok else np.eye(2, 3, dtype=np.float32)
    mid = n // 2
    bl = lambda x: cv2.GaussianBlur(x.astype(np.float32), (0, 0), 2)
    try:
        cc, wp = cv2.findTransformECC(bl(M[mid]), bl(Ls[mid]), init.copy(), cv2.MOTION_AFFINE,
                                      (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 40, 1e-4), None, 5)
        if cc > (0.5 if orb_ok else 0.9):
            return wp
    except cv2.error:
        pass
    return init if orb_ok else None


def segment_stat(Ls, M, D, cell):
    """Correlation u of one aligned leak segment with the decoded A-B difference, plus the
    decoy noise variance. Ls, M, D: float32 (n,h,w). u ~ +1/2 for A, -1/2 for B, 0 if erased."""
    n, h, w = M.shape
    wp = _register(Ls, M)
    if wp is None:
        return None
    fl = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    Bf = lambda x: cv2.resize(cv2.GaussianBlur(x, (0, 0), cell / 3), (w // 8, h // 8), interpolation=cv2.INTER_AREA)
    V = cv2.erode(cv2.warpAffine(np.ones((h, w), np.float32), wp, (w, h), flags=fl), np.ones((17, 17), np.uint8))
    v = Bf(V) > .99
    if v.sum() < 300:
        return None
    lt, dt = np.zeros((n, h // 8, w // 8), np.float32), np.zeros((n, h // 8, w // 8), np.float32)
    for t in range(n):
        bm = Bf(M[t])
        l, d = Bf(cv2.warpAffine(Ls[t], wp, (w, h), flags=fl)) - bm, Bf(D[t])
        mc = bm[v] - bm[v].mean()
        for q, dst in ((l, lt), (d, dt)):  # remove gain/offset: regress on [Bf(M), 1]
            qc = q[v] - q[v].mean()
            dst[t][v] = qc - (mc @ qc) / (mc @ mc + 1e-9) * mc
    u = float((lt * dt).sum() / ((dt * dt).sum() + 1e-9))
    uk = []
    for k in range(32):  # decoys: sign-flipped, spatially rolled difference
        dk = (-1) ** k * np.roll(dt, (6 + 4 * k, 10 + 9 * k), (1, 2))
        uk.append((lt * dk).sum() / ((dk * dk).sum() + 1e-9))
    return u, float(np.mean(np.square(uk)))


def detect_bits(leak, A, B, segs, fps, h, search=20):
    """Soft bit y in (-1,1) per dual segment (+ -> B / bit 1, - -> A / bit 0), and the global
    frame offset found. Segments that cannot be registered or read are left out."""
    T, nL = min(len(A), len(B)), len(leak)
    H_, W_ = A.shape[1:]
    mean = lambda t: (A[t].astype(np.float32) + B[t].astype(np.float32)) / 2
    # global spatial registration first (crop / zoom would break thumbnail time matching)
    ts = np.linspace(0, min(T, nL, 45) - 1, 10).astype(int)  # early frames: time drift (drops) still small
    Ms = np.stack([mean(t) for t in ts])
    # a mirrored or upside-down leak defeats the (reflection-free) affine fit: undo it first
    flips = [lambda L: L, lambda L: L[:, :, ::-1], lambda L: L[:, ::-1, :], lambda L: L[:, ::-1, ::-1]]
    thumb = lambda X: np.stack([cv2.resize(x.astype(np.float32), (32, 18), interpolation=cv2.INTER_AREA) for x in X]).ravel()
    tm = thumb(Ms)
    leak = flips[int(np.argmax([np.corrcoef(thumb(f(leak[ts])), tm)[0, 1] for f in flips]))](leak)
    wp = _register(np.stack([leak[t].astype(np.float32) for t in ts]), Ms)
    fl = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    if wp is None:
        Vm, warp = 1.0, (lambda f: f.astype(np.float32))
    else:
        Vm = cv2.erode(cv2.warpAffine(np.ones((H_, W_), np.float32), wp, (W_, H_), flags=fl), np.ones((17, 17), np.uint8))
        warp = lambda f: cv2.warpAffine(f.astype(np.float32), wp, (W_, H_), flags=fl)
    Lt = np.stack([_nthumb(warp(f) * Vm) for f in leak])
    Mt = np.stack([_nthumb(mean(t) * Vm) for t in range(T)])
    start = _global_offset(Lt, Mt, search)
    idx = track_time(Lt, Mt, start)
    stats = {}
    for i in segs:
        a, b = i * fps, (i + 1) * fps
        if b > T or (idx[a:b] >= nL - 1).sum() > 8:
            continue
        Af, Bf_ = A[a:b].astype(np.float32), B[a:b].astype(np.float32)
        st = segment_stat(leak[idx[a:b]].astype(np.float32), (Af + Bf_) / 2, Af - Bf_, h // 15)
        if st:
            stats[i] = st
    if not stats:
        return {}, start
    floor = max(.5 * float(np.median([s for _, s in stats.values()])), 1e-6)
    y = {i: float(np.tanh(np.clip(-u / max(s, floor), -10, 10) / 2)) for i, (u, s) in stats.items() if abs(u) <= 2}
    return y, start


def psnr(a, b):
    mse = np.mean((a.astype(np.float32) - b.astype(np.float32)) ** 2)
    return float(10 * np.log10(255 ** 2 / mse)) if mse > 0 else 99.0


def synth_clip(path, seconds=60, w=640, h=360, fps=30):
    """Offline test clip built from scikit-image sample photos with camera-like pans."""
    from skimage import data
    imgs = [data.coffee(), data.chelsea(), data.rocket(), cv2.cvtColor(data.coins(), cv2.COLOR_GRAY2RGB)]
    big = [cv2.resize(cv2.cvtColor(i, cv2.COLOR_RGB2BGR), (int(w * 1.5), int(h * 1.8))) for i in imgs]
    enc = Encoder(w, h, fps, crf=18)
    for g in range(seconds):
        img = big[(g // 3) % 4]
        fr = []
        for f in range(fps):
            t = ((g % 3) * fps + f) / (3 * fps)
            x = int((img.shape[1] - w) * t)
            y = int((img.shape[0] - h) * (0.5 - 0.5 * np.cos(3 * t + g)))
            crop = img[y:y + h, x:x + w]
            fr.append(cv2.cvtColor(crop, cv2.COLOR_BGR2YUV_I420))
        enc.write(np.stack(fr))
    raw = enc.finish()
    mux_mp4(raw, fps, path)
