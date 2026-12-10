"""Video helpers: decode to YUV, closed-GOP H.264 encode, GOP splitting, watermark.

The watermark here is a classical spread-spectrum stand-in for the learned one-bit mark
planned for the phone (see PRD.md, module KP-Mark). It is good enough to test the
architecture; it is not claimed to resist a determined removal attack.
"""
import json
import os
import subprocess
import tempfile

import cv2
import numpy as np

from .crypto import wm_seed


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


class Encoder:
    """Closed-GOP H.264 encoder: one IDR per `fps` frames, no B-frames, no scene cut,
    parameter sets repeated, so any GOP can be swapped for another encoded the same way."""

    def __init__(self, w, h, fps, crf=23, preset="veryfast"):
        fd, self.path = tempfile.mkstemp(suffix=".h264")
        os.close(fd)
        self.p = subprocess.Popen(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p",
             "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
             "-x264-params", f"keyint={fps}:min-keyint={fps}:scenecut=0:open-gop=0:bframes=0:repeat-headers=1",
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


# ---------------------------------------------------------------- watermark

def pattern(ms, vid, i, w, h):
    """Zero-mean, unit-variance smooth noise pattern for segment i, derived from the master
    secret, so only the sender can regenerate it."""
    rng = np.random.default_rng(int.from_bytes(wm_seed(ms, vid, i), "big"))
    p = cv2.resize(rng.standard_normal((max(2, h // 8), max(2, w // 8))).astype(np.float32), (w, h),
                   interpolation=cv2.INTER_CUBIC)
    return (p - p.mean()) / p.std()


def embed(frames, sign, alpha, pat):
    """Add sign*alpha*pat to the luma of every frame of a segment (frames: (T, h*3/2, w))."""
    h = pat.shape[0]
    out = frames.copy()
    y = out[:, :h].astype(np.float32) + sign * alpha * pat
    out[:, :h] = np.clip(np.rint(y), 0, 255).astype(np.uint8)
    return out


def segment_score(leak_luma, ref_luma, pat):
    """Correlate (leak - reference) with the segment pattern. Positive means variant 0 (A)."""
    d = leak_luma.astype(np.float32) - ref_luma.astype(np.float32)
    d -= d.mean(axis=(1, 2), keepdims=True)
    return float((d * pat).mean())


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
