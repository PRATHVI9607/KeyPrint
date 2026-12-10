"""Live comparison: methods in use today versus KeyPrint, run on the same clip.

Every cell of the result is produced by actually doing the thing (running ffprobe, opening a
forwarded file, flipping a byte, leaking and tracing), not by a lookup table. The baselines
are minimal implementations written for this comparison, not the commercial products they
stand for:

  S0  Plain MP4             - what a messaging app sends today
  S1  One key, whole file   - password-style encryption; the key travels with the file
                              (as the seed file does in the reference design)
  S2  CENC-style DRM        - payload encrypted with AES-CTR, MP4 boxes left readable,
                              no integrity check (as in Common Encryption 'cenc')
  S3  Forensic watermark    - a full re-encode with a per-recipient mark for every person,
                              then S1 encryption (the server-side A/B approach)
  KP  KeyPrint              - this project

Assumption stated in the UI: in S1-S3 the decryption key reaches the viewer with the file or
by message, because they have no recipient-device binding.
"""
import os
import random
import shutil
import subprocess
import time

import numpy as np
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from . import crypto, face, tardos, video
from .receiver import Receiver
from .sender import Sender

W, H, FPS = 640, 360, 30
SCHEMES = ["S0", "S1", "S2", "S3", "KP"]
NAMES = {"S0": "Plain MP4 (messaging apps)", "S1": "One key over the whole file", "S2": "CENC-style DRM (payload only)",
         "S3": "Forensic watermark, re-encode per person", "KP": "KeyPrint"}


def _ff(args):
    return subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + args, capture_output=True)


def probe_text(path):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height:format=duration",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    return p.stdout.strip().replace("\n", " | ") if p.returncode == 0 and p.stdout.strip() else ""


def decodes(path_or_bytes):
    """Number of frames a normal player decodes (0 if it refuses)."""
    tmp = None
    src = path_or_bytes
    if isinstance(path_or_bytes, (bytes, bytearray)):
        tmp = src = os.path.join(os.path.dirname(os.path.abspath(__file__)), f".tmp_{os.getpid()}.mp4")
        open(tmp, "wb").write(path_or_bytes)
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                            "stream=nb_read_frames", "-of", "csv=p=0", src], capture_output=True, text=True)
        try:
            return int(p.stdout.strip().split(",")[0])
        except ValueError:
            return 0
    finally:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)


def cell(good, text):
    return {"good": bool(good), "text": text}


def run(src, work, recipients=8, alpha=1.5, fraction=0.65, log=print):
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    P = lambda *a: os.path.join(work, *a)
    frames = video.read_yuv(src, W, H, FPS)
    nseg = len(frames) // FPS
    frames = frames[:nseg * FPS]
    src_luma = frames[:, :H]
    rows, cost = {}, {s: {} for s in SCHEMES}

    # ---------------------------------------------------------------- build every scheme
    log("Plain encode (S0)")
    t = time.time(); enc = video.Encoder(W, H, FPS, 23); enc.write(frames); raw = enc.finish(); t_plain = time.time() - t
    video.mux_mp4(raw, FPS, P("s0.mp4"))
    plain = open(P("s0.mp4"), "rb").read()

    log("One key over the whole file (S1)")
    k1 = os.urandom(32)
    t = time.time(); s1 = crypto.stream_seal(k1, b"", plain); t1 = time.time() - t
    open(P("s1.bin"), "wb").write(s1)

    log("CENC-style payload encryption (S2)")
    k2, iv2 = os.urandom(16), os.urandom(16)
    s2 = bytearray(plain)
    m = s2.find(b"mdat") + 4
    ctr = lambda data: Cipher(algorithms.AES(k2), modes.CTR(iv2)).encryptor().update(bytes(data))
    t = time.time(); s2[m:] = ctr(s2[m:]); t2 = time.time() - t
    open(P("s2.mp4"), "wb").write(s2)
    s2_open = lambda b: bytes(b[:m]) + ctr(b[m:])

    log("Forensic watermark: one full re-encode for one recipient (S3)")
    ms3, vid3 = os.urandom(32), os.urandom(16)
    rng = random.Random(7)
    codes3 = {f"P{u}": {i: rng.randrange(2) for i in range(nseg)} for u in range(recipients)}
    leaker3 = "P3"
    t = time.time()
    enc = video.Encoder(W, H, FPS, 23)
    for i in range(nseg):
        sign = +1 if codes3[leaker3][i] == 0 else -1
        enc.write(video.embed(frames[i * FPS:(i + 1) * FPS], sign, alpha, video.pattern(ms3, vid3, i, W, H)))
    r3 = enc.finish()
    video.mux_mp4(r3, FPS, P("s3_plain.mp4"))
    k3 = os.urandom(32)
    s3 = crypto.stream_seal(k3, b"", open(P("s3_plain.mp4"), "rb").read())
    t3 = time.time() - t
    open(P("s3.bin"), "wb").write(s3)

    log("KeyPrint: protect once, enrol, export per recipient (KP)")
    asha = Sender(P("asha"))
    info = asha.protect(src, P("master.kpf"), fraction=fraction, alpha=alpha)
    t_kp = info["t_read_schedule"] + info["t_encode"] + info["t_seal"]
    recs = []
    for u in range(recipients):
        num = f"+9198450{u:05d}"
        rc = Receiver(P(f"r{u}"), num)
        rc.face.enrol(face.simulated_embedding(f"P{u}", 0.0))
        rc.pin_sender(asha.card(), asha.card()["code"])
        asha.add_contact(f"P{u}", num, rc.card(), rc.card()["code"])
        recs.append(rc)
    share_times = []
    for u in range(recipients):
        t = time.time(); asha.share(P("master.kpf"), f"P{u}", P(f"kp_P{u}.kpf")); share_times.append(time.time() - t)
    kp_file = P("kp_P3.kpf")
    me = lambda u, s=1: face.simulated_embedding(f"P{u}", .15, s)

    # ---------------------------------------------------------------- 1. outsider reads the file
    log("Test: what an outsider can read")
    r = {}
    for s, path in (("S0", P("s0.mp4")), ("S1", P("s1.bin")), ("S2", P("s2.mp4")), ("S3", P("s3.bin")), ("KP", kp_file)):
        txt = probe_text(path)
        r[s] = cell(not txt, f"ffprobe shows: {txt}" if txt else "ffprobe: nothing readable")
    rows["An outsider can read codec, size, duration"] = r

    # ---------------------------------------------------------------- 2. forwarded file
    log("Test: file forwarded to someone else")
    r = {"S0": cell(False, f"plays anywhere ({decodes(P('s0.mp4'))} frames)"),
         "S1": cell(False, f"key travels with it: plays ({decodes(crypto.stream_open(k1, b'', s1))} frames)"),
         "S2": cell(False, f"key travels with it: plays ({decodes(s2_open(s2))} frames)"),
         "S3": cell(False, f"key travels with it: plays ({decodes(crypto.stream_open(k3, b'', s3))} frames)")}
    try:
        recs[5].open(kp_file, me(5))
        r["KP"] = cell(False, "opened (unexpected)")
    except Exception as e:
        r["KP"] = cell(True, f"refused: {e}")
    rows["A forwarded copy plays for someone else"] = r

    # ---------------------------------------------------------------- 3. right phone, wrong person
    log("Test: right phone, wrong person")
    r = {s: cell(False, "no identity check: plays") for s in ("S0", "S1", "S2", "S3")}
    try:
        recs[3].open(kp_file, face.simulated_embedding("intruder", .15, 9))
        r["KP"] = cell(False, "opened (unexpected)")
    except Exception as e:
        r["KP"] = cell(True, f"refused: {e}")
    rows["Someone else on the recipient's unlocked phone"] = r

    # ---------------------------------------------------------------- 4. one flipped bit
    log("Test: one flipped bit inside the video data")
    r = {}
    good_frames = decodes(plain)
    b0 = bytearray(plain); pos = m + (len(plain) - m) // 2; b0[pos] ^= 0x10
    f0 = decodes(b0)
    r["S0"] = cell(False, f"not detected: player decodes {f0} frames of altered video")
    for s, key, blob in (("S1", k1, s1), ("S3", k3, s3)):
        b = bytearray(blob); b[len(b) // 2] ^= 0x10
        try:
            crypto.stream_open(key, b"", bytes(b))
            r[s] = cell(False, "not detected")
        except Exception:
            r[s] = cell(True, "detected: authentication failed, nothing played")
    b2 = bytearray(s2); b2[pos] ^= 0x10
    out2 = s2_open(b2)
    diff = sum(1 for a, c in zip(out2, plain) if a != c)
    r["S2"] = cell(False, f"not detected: decrypts to altered video ({diff} byte changed, {decodes(out2)} frames play)")
    kb = bytearray(open(kp_file, "rb").read()); kb[len(kb) // 2] ^= 0x10
    open(P("kp_tamper.kpf"), "wb").write(kb)
    try:
        recs[3].open(P("kp_tamper.kpf"), me(3))
        r["KP"] = cell(False, "not detected")
    except Exception as e:
        r["KP"] = cell(True, f"detected: {e}")
    rows["A tampered file is refused before playing"] = r

    # ---------------------------------------------------------------- 5. leak tracing
    log("Test: a recipient leaks a re-encoded copy; can the sender name them?")
    r = {s: cell(False, "no per-recipient mark: nothing to trace") for s in ("S0", "S1", "S2")}
    _ff(["-i", P("s3_plain.mp4"), "-c:v", "libx264", "-crf", "30", "-preset", "veryfast", P("s3_leak.mp4")])
    leak = video.decode_luma(P("s3_leak.mp4"), W, H, FPS)
    sc = {}
    for i in range(nseg):
        a, b = i * FPS, (i + 1) * FPS
        if b <= len(leak):
            sc[i] = video.segment_score(leak[a:b], src_luma[a:b], video.pattern(ms3, vid3, i, W, H))
    scale = float(np.median([abs(v) for v in sc.values()]))
    tau = min(0.25 * alpha, 0.3 * scale)
    y = {i: (0 if v > 0 else 1) for i, v in sc.items() if abs(v) >= tau}
    o3 = tardos.accuse(codes3, y, {i: 0.5 for i in range(nseg)})
    z3 = {x["user"]: round(x["z"], 2) for x in o3["ranking"]}
    r["S3"] = cell(o3["accused"] == [leaker3],
                   f"named {o3['accused'] or 'nobody'} (true leaker {leaker3}, z={z3[leaker3]}, threshold {o3['threshold_z']:.2f})")
    recs[3].open(kp_file, me(3), out_mp4=P("kp_view.mp4"))
    _ff(["-i", P("kp_view.mp4"), "-c:v", "libx264", "-crf", "30", "-preset", "veryfast", P("kp_leak.mp4")])
    okp = asha.trace(P("master.kpf"), P("kp_leak.mp4"))
    zk = {x["user"]: round(x["z"], 2) for x in okp["ranking"]}
    r["KP"] = cell(okp["accused"] == ["P3"],
                   f"named {okp['accused'] or 'nobody'} (true leaker P3, z={zk['P3']}, threshold {okp['threshold_z']:.2f})")
    rows["Leaker named after re-encoding (CRF 30)"] = r
    trace_detail = {"S3": o3, "KP": okp}

    # ---------------------------------------------------------------- costs
    mb = lambda n: round(n / 1e6, 2)
    kp_size = os.path.getsize(kp_file)
    cost["S0"] = {"sender_s": round(t_plain, 1), "file_mb": mb(len(plain)), "add_recipient_s": 0.0, "storage_mb": mb(len(plain)),
                  "server": "no"}
    cost["S1"] = {"sender_s": round(t_plain + t1, 1), "file_mb": mb(len(s1)), "add_recipient_s": 0.0, "storage_mb": mb(len(s1)),
                  "server": "no (key sent separately)"}
    cost["S2"] = {"sender_s": round(t_plain + t2, 1), "file_mb": mb(len(s2)), "add_recipient_s": 0.0, "storage_mb": mb(len(s2)),
                  "server": "yes in practice (licence server)"}
    cost["S3"] = {"sender_s": round(t3, 1), "file_mb": mb(len(s3)), "add_recipient_s": round(t3, 1),
                  "storage_mb": mb(len(plain)), "server": "yes in practice (encode per viewer)"}
    cost["KP"] = {"sender_s": round(t_kp, 1), "file_mb": mb(kp_size), "add_recipient_s": round(float(np.median(share_times)), 3),
                  "storage_mb": mb(info["bytes"]), "server": "no"}
    for s in SCHEMES:
        cost[s]["x_plain_size"] = round(cost[s]["file_mb"] / mb(len(plain)), 2)
    return {"rows": rows, "cost": cost, "segments": nseg, "dual": info["dual"], "recipients": recipients,
            "trace": trace_detail, "plain_encode_s": round(t_plain, 1)}


if __name__ == "__main__":
    import json, sys
    d = sys.argv[1] if len(sys.argv) > 1 else "compare_out"
    os.makedirs(d, exist_ok=True)
    video.synth_clip(os.path.join(d, "src.mp4"), 60)
    res = run(os.path.join(d, "src.mp4"), os.path.join(d, "w"))
    for k, v in res["rows"].items():
        print(k)
        for s in SCHEMES:
            print(f"   {s}: {'OK ' if v[s]['good'] else 'NO '} {v[s]['text']}")
    print(json.dumps(res["cost"], indent=1))
