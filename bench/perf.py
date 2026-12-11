"""Measured performance comparison: KeyPrint vs the baselines in keyprint/compare_live.py.

Schemes: S0 plain MP4, S1 one-key file encryption, S2 CENC-style, S3 re-encode per recipient
(forensic watermark + S1), S4 AACS-style (one AES-CTR payload, title key wrapped per recipient
device key, no watermark), KP KeyPrint.

Every operation runs in a fresh child process (spawn) so wall time, CPU time (self + ffmpeg
children) and peak RSS are per operation. Operations are measured once per repeat; cost for N
recipients is composed from measured per-op costs:
    total(N) = protect + N * add_recipient          (S3: N * per-recipient re-encode)
S3 for N recipients is therefore an extrapolation of one measured re-encode (N encodes run
serially). KP add_recipient is a measured Sender.share(); S4 add_recipient is a measured key wrap.

Usage: uv run python -m bench.perf [--repeats 5] [--lengths 10 30 60] [--out results]
"""
import argparse
import json
import math
import multiprocessing as mp
import os
import random
import resource
import shutil
import subprocess
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes  # noqa: E402

from keyprint import compare_live, crypto, face, video  # noqa: E402
from keyprint.crypto import wm_seed  # noqa: E402
from keyprint.receiver import Receiver  # noqa: E402
from keyprint.sender import Sender  # noqa: E402

W, H, FPS = compare_live.W, compare_live.H, compare_live.FPS
SCHEMES = ["S0", "S1", "S2", "S3", "S4", "KP"]
NAMES = dict(compare_live.NAMES, S4="AACS-style (title key wrapped per device)")
ALPHA, FRACTION = 1.5, 0.65
NS = [1, 5, 20, 50]


# ------------------------------------------------------------------ harness
def _child(q, fn, kw):
    ru = lambda w: resource.getrusage(w)
    s0, c0, t0 = ru(resource.RUSAGE_SELF), ru(resource.RUSAGE_CHILDREN), time.perf_counter()
    try:
        out = fn(**kw) or {}
    except BaseException as e:
        q.put({"error": f"{type(e).__name__}: {e}"})
        return
    wall = time.perf_counter() - t0
    s1, c1 = ru(resource.RUSAGE_SELF), ru(resource.RUSAGE_CHILDREN)
    cpu = (s1.ru_utime + s1.ru_stime - s0.ru_utime - s0.ru_stime) + (c1.ru_utime + c1.ru_stime - c0.ru_utime - c0.ru_stime)
    rss = max(s1.ru_maxrss, c1.ru_maxrss) / 1024  # KiB -> MiB; ffmpeg runs beside python, not on top of it
    q.put(dict(out, wall=wall, cpu=cpu, rss=rss))


def measure(fn, **kw):
    ctx = mp.get_context("spawn")
    q = ctx.Queue()
    p = ctx.Process(target=_child, args=(q, fn, kw))
    p.start()
    r = q.get()
    p.join()
    if "error" in r:
        raise RuntimeError(f"{fn.__name__} failed: {r['error']}")
    return r


def stats(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return None
    return {"median": float(np.median(xs)), "p95": float(np.percentile(xs, 95)), "n": len(xs)}


def first_frame(path):
    t = time.perf_counter()
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", path, "-frames:v", "1", "-f", "null", "-"],
                   capture_output=True)
    return time.perf_counter() - t


def _ctr(key, iv, data):
    return Cipher(algorithms.AES(key), modes.CTR(iv)).encryptor().update(bytes(data))


# ------------------------------------------------------------------ operations (run in children)
def op_plain(src, out):
    frames = video.read_yuv(src, W, H, FPS)
    frames = frames[:len(frames) // FPS * FPS]
    enc = video.Encoder(W, H, FPS, 23)
    enc.write(frames)
    video.mux_mp4(enc.finish(), FPS, out)


def op_s1(plain, out, key):
    open(out, "wb").write(crypto.stream_seal(key, b"", open(plain, "rb").read()))


def _mdat(b):
    return b.find(b"mdat") + 4


def op_s2(plain, out, key, iv):
    b = bytearray(open(plain, "rb").read())
    m = _mdat(b)
    b[m:] = _ctr(key, iv, b[m:])
    open(out, "wb").write(b)


def op_s4(plain, out, key, iv, devkey):
    """Encrypt payload once; then time the per-recipient key wrap separately (median of 20)."""
    op_s2(plain, out, key, iv)
    ts = []
    for _ in range(20):
        t = time.perf_counter()
        crypto.wrap(devkey, key + iv, b"recipient")
        ts.append(time.perf_counter() - t)
    return {"wrap_s": float(np.median(ts))}


def op_s3(src, out_plain, out_enc, key, ms, vid, alpha, seed):
    """One full per-recipient re-encode with an embedded mark, then whole-file seal."""
    frames = video.read_yuv(src, W, H, FPS)
    nseg = len(frames) // FPS
    rng = random.Random(seed)
    enc = video.Encoder(W, H, FPS, 23)
    for i in range(nseg):
        sign = +1 if rng.randrange(2) == 0 else -1
        enc.write(video.embed(frames[i * FPS:(i + 1) * FPS], sign, alpha, video.mark_field(frames[i * FPS:(i + 1) * FPS, :H], wm_seed(ms, vid, i))))
    video.mux_mp4(enc.finish(), FPS, out_plain)
    open(out_enc, "wb").write(crypto.stream_seal(key, b"", open(out_plain, "rb").read()))


def op_kp_protect(src, out, home):
    Sender(home).protect(src, out, fraction=FRACTION, alpha=ALPHA)


def _receiver(home, u, sender):
    num = f"+9198450{u:05d}"
    rc = Receiver(os.path.join(home, f"r{u}"), num)
    rc.face.enrol(face.simulated_embedding(f"P{u}", 0.0))
    rc.pin_sender(sender.card(), sender.card()["code"])
    return rc, num


def op_kp_share(home, master, k, outdir):
    """Untimed: enrol k receivers. Timed per recipient: add_contact + share."""
    asha = Sender(os.path.join(home, "asha"))
    ts = []
    for u in range(k):
        rc, num = _receiver(home, u, asha)
        t = time.perf_counter()
        asha.add_contact(f"P{u}", num, rc.card(), rc.card()["code"])
        asha.share(master, f"P{u}", os.path.join(outdir, f"kp_P{u}.kpf"))
        ts.append(time.perf_counter() - t)
    return {"share_s": ts}


def op_open_plain(path):
    return {"open_s": 0.0, "first_frame_s": first_frame(path)}


def op_open_s1(path, key, tmp):
    t = time.perf_counter()
    open(tmp, "wb").write(crypto.stream_open(key, b"", open(path, "rb").read()))
    o = time.perf_counter() - t
    return {"open_s": o, "first_frame_s": o + first_frame(tmp)}


def op_open_s2(path, key, iv, tmp):
    t = time.perf_counter()
    b = bytearray(open(path, "rb").read())
    m = _mdat(b)
    b[m:] = _ctr(key, iv, b[m:])
    open(tmp, "wb").write(b)
    o = time.perf_counter() - t
    return {"open_s": o, "first_frame_s": o + first_frame(tmp)}


def op_open_s4(path, key, iv, devkey, blob, tmp):
    t = time.perf_counter()
    k = crypto.unwrap(devkey, blob, b"recipient")
    b = bytearray(open(path, "rb").read())
    m = _mdat(b)
    b[m:] = _ctr(k[:16], k[16:], b[m:])
    open(tmp, "wb").write(b)
    o = time.perf_counter() - t
    return {"open_s": o, "first_frame_s": o + first_frame(tmp)}


def op_open_kp(home, path, tmp, u=0):
    sender = Sender(os.path.join(home, "asha"))
    rc = Receiver(os.path.join(home, f"r{u}"), f"+9198450{u:05d}")
    t = time.perf_counter()
    rc.open(path, face.simulated_embedding(f"P{u}", .15, 1), out_mp4=tmp)
    o = time.perf_counter() - t
    return {"open_s": o, "first_frame_s": o + first_frame(tmp)}


def op_tamper_stream(path, key, tmp):
    b = bytearray(open(path, "rb").read())
    b[len(b) // 2] ^= 0x10
    t = time.perf_counter()
    try:
        crypto.stream_open(key, b"", bytes(b))
        return {"tamper_s": None}
    except Exception:
        return {"tamper_s": time.perf_counter() - t}


def op_tamper_kp(home, path, tmp, u=0):
    b = bytearray(open(path, "rb").read())
    b[len(b) // 2] ^= 0x10
    open(tmp, "wb").write(b)
    rc = Receiver(os.path.join(home, f"r{u}"), f"+9198450{u:05d}")
    t = time.perf_counter()
    try:
        rc.open(tmp, face.simulated_embedding(f"P{u}", .15, 1))
        return {"tamper_s": None}
    except Exception:
        return {"tamper_s": time.perf_counter() - t}


# ------------------------------------------------------------------ one repeat of one clip length
def one_repeat(src, work, shares=3):
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    P = lambda *a: os.path.join(work, *a)
    k1, k2, iv2, dev = os.urandom(32), os.urandom(16), os.urandom(16), os.urandom(32)
    ms, vid = os.urandom(32), os.urandom(16)
    R = {}
    R["plain"] = measure(op_plain, src=src, out=P("s0.mp4"))
    R["s1"] = measure(op_s1, plain=P("s0.mp4"), out=P("s1.bin"), key=k1)
    R["s2"] = measure(op_s2, plain=P("s0.mp4"), out=P("s2.mp4"), key=k2, iv=iv2)
    R["s4"] = measure(op_s4, plain=P("s0.mp4"), out=P("s4.mp4"), key=k2, iv=iv2, devkey=dev)
    R["s3"] = measure(op_s3, src=src, out_plain=P("s3_plain.mp4"), out_enc=P("s3.bin"), key=k1, ms=ms, vid=vid,
                      alpha=ALPHA, seed=7)
    R["kp_protect"] = measure(op_kp_protect, src=src, out=P("master.kpf"), home=P("kp", "asha"))
    os.makedirs(P("exports"))
    R["kp_share"] = measure(op_kp_share, home=P("kp"), master=P("master.kpf"), k=shares, outdir=P("exports"))
    # open + tamper
    blob = crypto.wrap(dev, k2 + iv2, b"recipient")
    R["o0"] = measure(op_open_plain, path=P("s0.mp4"))
    R["o1"] = measure(op_open_s1, path=P("s1.bin"), key=k1, tmp=P("o.mp4"))
    R["o2"] = measure(op_open_s2, path=P("s2.mp4"), key=k2, iv=iv2, tmp=P("o.mp4"))
    R["o3"] = measure(op_open_s1, path=P("s3.bin"), key=k1, tmp=P("o.mp4"))
    R["o4"] = measure(op_open_s4, path=P("s4.mp4"), key=k2, iv=iv2, devkey=dev, blob=blob, tmp=P("o.mp4"))
    R["okp"] = measure(op_open_kp, home=P("kp"), path=P("exports", "kp_P0.kpf"), tmp=P("o.mp4"))
    R["t1"] = measure(op_tamper_stream, path=P("s1.bin"), key=k1, tmp="")
    R["t3"] = measure(op_tamper_stream, path=P("s3.bin"), key=k1, tmp="")
    R["tkp"] = measure(op_tamper_kp, home=P("kp"), path=P("exports", "kp_P0.kpf"), tmp=P("t.kpf"))
    sz = lambda f: os.path.getsize(P(f))
    share_s = float(np.median(R["kp_share"]["share_s"]))
    pr = R["plain"]
    plain_sum = lambda r: {"wall": pr["wall"] + r["wall"], "cpu": pr["cpu"] + r["cpu"], "rss": max(pr["rss"], r["rss"])}
    prot = {"S0": {k: pr[k] for k in ("wall", "cpu", "rss")}, "S1": plain_sum(R["s1"]), "S2": plain_sum(R["s2"]),
            "S4": plain_sum(R["s4"]), "S3": {k: R["s3"][k] for k in ("wall", "cpu", "rss")},
            "KP": {k: R["kp_protect"][k] for k in ("wall", "cpu", "rss")}}
    add = {"S0": 0.0, "S1": 0.0, "S2": 0.0, "S4": R["s4"]["wrap_s"], "S3": R["s3"]["wall"], "KP": share_s}
    opn = {"S0": R["o0"], "S1": R["o1"], "S2": R["o2"], "S3": R["o3"], "S4": R["o4"], "KP": R["okp"]}
    tam = {"S1": R["t1"]["tamper_s"], "S3": R["t3"]["tamper_s"], "KP": R["tkp"]["tamper_s"]}
    size = {"S0": sz("s0.mp4"), "S1": sz("s1.bin"), "S2": sz("s2.mp4"), "S3": sz("s3.bin"), "S4": sz("s4.mp4"),
            "KP": sz("exports/kp_P0.kpf")}
    return {"protect": prot, "add_s": add, "add_cpu": {"S3": R["s3"]["cpu"], "KP": R["kp_share"]["cpu"] / shares},
            "share_s_all": R["kp_share"]["share_s"], "open_s": {s: opn[s]["open_s"] for s in SCHEMES},
            "first_frame_s": {s: opn[s]["first_frame_s"] for s in SCHEMES}, "open_rss": {s: opn[s]["rss"] for s in SCHEMES},
            "tamper_s": tam, "size": size, "master_bytes": sz("master.kpf"), "src_bytes": os.path.getsize(src)}


# ------------------------------------------------------------------ aggregation
def total(scheme, protect_s, add_s, n):
    return add_s * n if scheme == "S3" else protect_s + add_s * n


def storage(scheme, size, master, n):
    """Bytes the sender must keep/serve for n recipients (KP: master + every export, conservatively)."""
    if scheme == "S3":
        return size * n
    if scheme == "KP":
        return master + size * n
    return size  # one shared file


def aggregate(reps, ns):
    out = {}
    for L, rs in reps.items():
        d = {"schemes": {}}
        for s in SCHEMES:
            m = {"protect_s": stats([r["protect"][s]["wall"] for r in rs]),
                 "protect_cpu_s": stats([r["protect"][s]["cpu"] for r in rs]),
                 "protect_peak_rss_mb": stats([r["protect"][s]["rss"] for r in rs]),
                 "add_recipient_s": stats([r["add_s"][s] for r in rs]),
                 "open_gate_s": stats([r["open_s"][s] for r in rs]),
                 "first_frame_s": stats([r["first_frame_s"][s] for r in rs]),
                 "open_peak_rss_mb": stats([r["open_rss"][s] for r in rs]),
                 "tamper_detect_s": stats([r["tamper_s"].get(s) for r in rs]),
                 "size_per_recipient_mb": stats([r["size"][s] / 1e6 for r in rs])}
            if s == "S3":
                m["add_cpu_s"] = stats([r["add_cpu"]["S3"] for r in rs])
            if s == "KP":
                m["add_cpu_s"] = stats([r["add_cpu"]["KP"] for r in rs])
                m["share_s_pooled"] = stats([x for r in rs for x in r["share_s_all"]])
            m["by_n"] = {}
            for n in ns:
                tt = [total(s, r["protect"][s]["wall"], r["add_s"][s], n) for r in rs]
                st = [storage(s, r["size"][s], r["master_bytes"], n) / 1e6 for r in rs]
                m["by_n"][str(n)] = {"total_sender_s": stats(tt), "nth_recipient_s": m["add_recipient_s"],
                                     "storage_total_mb": stats(st)}
            d["schemes"][s] = m
        # scaling curve (median costs) + break-even vs S3
        med = lambda s, k: d["schemes"][s][k]["median"]
        curve = {s: [round(total(s, med(s, "protect_s"), med(s, "add_recipient_s"), n), 3) for n in range(1, 61)] for s in SCHEMES}
        d["curve_n1_60"] = curve
        d["master_mb"] = float(np.median([r["master_bytes"] for r in rs])) / 1e6
        kp_p, kp_a, s3_a = med("KP", "protect_s"), med("KP", "add_recipient_s"), med("S3", "add_recipient_s")
        be = None
        for n in range(1, 10001):
            if total("KP", kp_p, kp_a, n) < total("S3", 0, s3_a, n):
                be = n
                break
        d["breakeven_n_vs_reencode"] = be
        out[str(L)] = d
    return out


# ------------------------------------------------------------------ security matrix (actually run, via compare_live)
def security(work, seconds=30):
    src = os.path.join(work, "sec_src.mp4")
    os.makedirs(work, exist_ok=True)
    video.synth_clip(src, seconds)
    res = compare_live.run(src, os.path.join(work, "w"), recipients=8, log=lambda *_: None)
    rows = {k: {s: v[s] for s in compare_live.SCHEMES} for k, v in res["rows"].items()}
    # S4 is not implemented in compare_live; by construction: payload readable via MP4 boxes (CTR over mdat only,
    # as S2), key goes to every device (forwarded copy plays only if keys are device-bound: yes), no identity, no integrity, no mark.
    by_c = {"An outsider can read codec, size, duration": (False, "MP4 boxes readable (payload-only CTR)"),
            "A forwarded copy plays for someone else": (True, "title key wrapped to one device key"),
            "Someone else on the recipient's unlocked phone": (False, "no identity check"),
            "A tampered file is refused before playing": (False, "CTR, no integrity"),
            "Leaker named after re-encoding (CRF 30)": (False, "no per-recipient mark")}
    for k, (g, t) in by_c.items():
        rows[k]["S4"] = {"good": g, "text": "by construction, not run: " + t}
    return rows


# ------------------------------------------------------------------ report
def _f(x, d=2):
    return "n/a" if x is None else f"{x:.{d}f}"


def _ms(st, d=2):
    return "n/a (undetected)" if st is None else f"{st['median']:.{d}f} / {st['p95']:.{d}f}"


def svg_lines(path, title, ylabel, series, xs, colors, logy=False):
    w, h, l, r, t, b = 720, 420, 70, 150, 40, 50
    ys = [v for s in series.values() for v in s if v and v > 0]
    lo, hi = (min(ys), max(ys)) if logy else (0, max(ys))
    f = (lambda v: math.log10(max(v, lo))) if logy else (lambda v: v)
    y0, y1 = f(lo), f(hi)
    X = lambda n: l + (n - xs[0]) / (xs[-1] - xs[0]) * (w - l - r)
    Y = lambda v: h - b - (f(v) - y0) / ((y1 - y0) or 1) * (h - t - b)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" font-family="sans-serif" font-size="12">',
         f'<rect width="{w}" height="{h}" fill="white"/>', f'<text x="{l}" y="24" font-size="15">{title}</text>',
         f'<line x1="{l}" y1="{h-b}" x2="{w-r}" y2="{h-b}" stroke="#444"/><line x1="{l}" y1="{t}" x2="{l}" y2="{h-b}" stroke="#444"/>',
         f'<text x="{(l+w-r)//2}" y="{h-12}" text-anchor="middle">recipients N</text>',
         f'<text x="14" y="{h//2}" transform="rotate(-90 14 {h//2})" text-anchor="middle">{ylabel}</text>']
    for n in (1, 10, 20, 30, 40, 50, 60):
        if xs[0] <= n <= xs[-1]:
            o.append(f'<text x="{X(n)}" y="{h-b+16}" text-anchor="middle">{n}</text>')
    for k in range(5):
        v = (10 ** (y0 + (y1 - y0) * k / 4)) if logy else hi * k / 4
        o.append(f'<line x1="{l}" y1="{Y(v)}" x2="{w-r}" y2="{Y(v)}" stroke="#ddd"/><text x="{l-6}" y="{Y(v)+4}" text-anchor="end">{v:.3g}</text>')
    for i, (s, vals) in enumerate(series.items()):
        pts = " ".join(f"{X(x)},{Y(v)}" for x, v in zip(xs, vals) if v and v > 0)
        dash = ' stroke-dasharray="5 3"' if s != "KP" else ""
        o.append(f'<polyline points="{pts}" fill="none" stroke="{colors[s]}" stroke-width="{3 if s=="KP" else 1.8}"{dash}/>')
        o.append(f'<line x1="{w-r+14}" y1="{t+20*i}" x2="{w-r+36}" y2="{t+20*i}" stroke="{colors[s]}" stroke-width="3"/>'
                 f'<text x="{w-r+42}" y="{t+20*i+4}">{s}</text>')
    o.append("</svg>")
    open(path, "w").write("\n".join(o))


def report(res, outdir):
    colors = {"S0": "#999", "S1": "#2a9d8f", "S2": "#e9c46a", "S3": "#e76f51", "S4": "#8d6cab", "KP": "#1d3557"}
    md = ["# KeyPrint performance (measured)", "",
          f"Repeats per cell: {res['meta']['repeats']}; each cell is median / p95 of per-repeat values. "
          f"Host: {res['meta']['cpus']} CPUs. Clip {W}x{H}@{FPS}, CRF 23, KP fraction {FRACTION}, alpha {ALPHA}.", "",
          "Method notes: every op ran in a fresh process; CPU = self + ffmpeg children; peak RSS = max(python, ffmpeg child), "
          "which includes ~100-200 MB python+numpy+opencv baseline. Cost for N recipients is composed: "
          "`protect + N * add_recipient` (S3: `N * re-encode`, extrapolated from one measured re-encode). "
          "KP add_recipient is a measured `Sender.share()` (3 per repeat, pooled). S4 (AACS-style) is a minimal stand-in, not the real spec. "
          "KP open decrypts and writes the whole MP4 (not streaming), so its first-frame time is full-file open + one decode.", ""]
    for L, d in res["perf"].items():
        S = d["schemes"]
        md += [f"## Clip {L} s", "", "| scheme | protect s | CPU s | peak RSS MB | add Nth recipient s | open gate s | first frame s | tamper detect s | MB/recipient |",
               "|---|---|---|---|---|---|---|---|---|"]
        for s in SCHEMES:
            m = S[s]
            md.append(f"| {s} | {_ms(m['protect_s'])} | {_ms(m['protect_cpu_s'])} | {_ms(m['protect_peak_rss_mb'], 0)} | {_ms(m['add_recipient_s'], 3)} | "
                      f"{_ms(m['open_gate_s'], 3)} | {_ms(m['first_frame_s'], 3)} | {_ms(m['tamper_detect_s'], 3)} | {_ms(m['size_per_recipient_mb'])} |")
        md += ["", "Total sender time (s) / sender storage (MB), median:", "",
               "| scheme | " + " | ".join(f"N={n} time | N={n} storage" for n in res["meta"]["ns"]) + " |",
               "|---|" + "---|---" * 0 + "---|" * (2 * len(res["meta"]["ns"]))]
        for s in SCHEMES:
            md.append(f"| {s} | " + " | ".join(f"{S[s]['by_n'][str(n)]['total_sender_s']['median']:.1f} | {S[s]['by_n'][str(n)]['storage_total_mb']['median']:.1f}"
                                              for n in res["meta"]["ns"]) + " |")
        kp, s0, s3 = S["KP"], S["S0"], S["S3"]
        r = lambda a, b, k: kp[k]["median"] / S[b][k]["median"] if S[b][k]["median"] else float("nan")
        md += ["", f"Break-even N, KP cheaper than re-encode-per-recipient on sender time: **{d['breakeven_n_vs_reencode']}**.", ""]
        sec = {}
        sec[L] = (r(0, "S0", "protect_s"), kp["size_per_recipient_mb"]["median"] / s0["size_per_recipient_mb"]["median"],
                  d["schemes"]["KP"]["by_n"]["1"]["storage_total_mb"]["median"] / s0["size_per_recipient_mb"]["median"])
        md.append(f"Where KP is worse: sender protect {sec[L][0]:.1f}x plain; export size {sec[L][1]:.2f}x plain; "
                  f"master+1 export storage {sec[L][2]:.1f}x plain; open latency {kp['first_frame_s']['median']:.2f} s vs {s0['first_frame_s']['median']:.2f} s plain.")
        md.append("")
    if res.get("security"):
        md += ["## Security properties held (OK = held)", "", "| property | " + " | ".join(SCHEMES) + " |", "|---|" + "---|" * len(SCHEMES)]
        for k, v in res["security"].items():
            md.append(f"| {k} | " + " | ".join(("OK" if v[s]["good"] else "NO") + (" *" if "by construction" in v[s]["text"] else "") for s in SCHEMES) + " |")
        md += ["", "`*` = by construction, not run. All others run live by `keyprint.compare_live` on a 30 s clip.", ""]
    mid = str(sorted(map(int, res["perf"]))[len(res["perf"]) // 2])
    xs = list(range(1, 61))
    svg_lines(os.path.join(outdir, "perf_time_vs_n.svg"), f"Total sender time vs recipients ({mid} s clip)", "seconds",
              res["perf"][mid]["curve_n1_60"], xs, colors)
    stor = {s: [storage(s, res["perf"][mid]["schemes"][s]["size_per_recipient_mb"]["median"], res["perf"][mid]["master_mb"], n) for n in xs] for s in SCHEMES}
    svg_lines(os.path.join(outdir, "perf_storage_vs_n.svg"), f"Sender storage vs recipients ({mid} s clip)", "MB", stor, xs, colors)
    md += [f"Charts: `perf_time_vs_n.svg`, `perf_storage_vs_n.svg` (storage = KP master + every export kept; S3 = one file per recipient).", ""]
    open(os.path.join(outdir, "perf.md"), "w").write("\n".join(md))


def run(lengths=(10, 30, 60), repeats=5, ns=NS, outdir="results", work=None, do_security=True, log=print):
    work = work or os.path.join(outdir, "perf_work")
    os.makedirs(outdir, exist_ok=True)
    reps = {}
    for L in lengths:
        src = os.path.join(work, f"clip{L}.mp4")
        os.makedirs(work, exist_ok=True)
        video.synth_clip(src, L)
        reps[L] = []
        for k in range(repeats):
            log(f"clip {L}s repeat {k + 1}/{repeats}")
            reps[L].append(one_repeat(src, os.path.join(work, f"w{L}")))
    res = {"meta": {"repeats": repeats, "lengths": list(lengths), "ns": list(ns), "cpus": os.cpu_count(),
                    "note": "totals composed from measured per-op costs; S3 extrapolated from one re-encode"},
           "perf": aggregate(reps, ns), "raw": {str(L): v for L, v in reps.items()}}
    res["security"] = security(os.path.join(work, "sec")) if do_security else None
    json.dump(res, open(os.path.join(outdir, "perf.json"), "w"), indent=1)
    report(res, outdir)
    shutil.rmtree(work, ignore_errors=True)
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--lengths", type=int, nargs="+", default=[10, 30, 60])
    ap.add_argument("--out", default="results")
    ap.add_argument("--no-security", action="store_true")
    a = ap.parse_args()
    run(a.lengths, a.repeats, NS, a.out, do_security=not a.no_security)
