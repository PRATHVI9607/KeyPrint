"""Robustness benchmark of the leak-tracing watermark.

Per seed: protect a clip, enrol N recipients, export one copy each, let recipients "leak"
(decode their copy), apply an attack, trace the result. Thresholds are the library defaults
(false_accuse=1e-6); nothing here is tuned to make numbers pass.

Metrics per attack (over seeds): top1 = highest-ranked user is a culprit; accused = a culprit
passed the z threshold; false = innocents above threshold (total count); z = mean z of the best
culprit; ber = share of read segments whose observed bit matches no culprit's bit (single
leaker: plain bit error rate); erased = share of dual segments the detector could not use.
Attacker conveniences (known segment boundaries for removal) favour the attacker.

Usage: uv run python -m bench.attacks [--trials 5] [--seconds 120] [--users 5] [--only a,b]
"""
import argparse, json, os, shutil, subprocess, sys, tempfile, time

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from keyprint import face, tardos, video  # noqa: E402
from keyprint.receiver import Receiver  # noqa: E402
from keyprint.sender import Sender  # noqa: E402

W, H, FPS = 640, 360, 30
ff = lambda a: subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + a, check=True)
SEG = 15  # sender default segment length (0.5 s); the attacker is assumed to know it
u8 = lambda x: np.clip(np.rint(x), 0, 255).astype(np.uint8)


def write_luma(L, path, crf=23, fps=FPS):
    """Encode (T,h,w) luma (chroma neutral) to mp4."""
    enc = video.Encoder(W, H, fps, crf)
    for a in range(0, len(L), 30):
        b = u8(L[a:a + 30])
        yuv = np.full((len(b), H * 3 // 2, W), 128, np.uint8)
        yuv[:, :H] = b
        enc.write(yuv)
    video.mux_mp4(enc.finish(), fps, path)


# ---- attacks on luma float arrays; f(Ls: list per colluder, rng) -> luma
def _resize(L, w, h):
    return np.stack([cv2.resize(f, (w, h), interpolation=cv2.INTER_AREA if w < f.shape[1] else cv2.INTER_CUBIC) for f in L])


def crop_resize(frac):
    def f(L, rng):
        m, n = int(H * frac / 2), int(W * frac / 2)
        return _resize(L[:, m:H - m, n:W - n], W, H)
    return f


def estimate_subtract(L, rng):
    # attacker knows segment boundaries; estimates the static per-segment mark as the mean high-pass residual
    out = L.copy()
    for a in range(0, len(L) - SEG + 1, SEG):
        seg = L[a:a + SEG]
        est = np.mean([f - cv2.GaussianBlur(f, (0, 0), 6) for f in seg], axis=0)
        out[a:a + SEG] = seg - est
    return out


def nlm(L, rng):
    return np.stack([cv2.fastNlMeansDenoising(u8(f), None, 15, 7, 21).astype(np.float32) for f in L])


def drop_frames(L, rng):
    keep = np.sort(rng.choice(len(L), int(len(L) * 0.9), replace=False))
    return L[keep]


def collude(kind):
    def f(Ls, rng):
        # frame by frame: stacking k full clips as float needs k x several GB and OOM-killed the host
        op = {"avg": lambda s: s.mean(0), "min": lambda s: s.min(0), "max": lambda s: s.max(0),
              "majority": lambda s: np.median(s, 0)}.get(kind)
        out = np.empty(Ls[0].shape, np.uint8)
        for t in range(len(out)):
            out[t] = u8(op(np.stack([L[t] for L in Ls]).astype(np.float32))) if op else Ls[t % len(Ls)][t]  # else interleave
        return out
    return f


# name -> (kind, fn). "ffmpeg" fns take (src_mp4, out_mp4); "luma" take (L, rng); "collude" take (Ls, rng)
ATTACKS = {}
for c in (23, 30, 35, 40):
    ATTACKS[f"reencode_crf{c}"] = ("ffmpeg", lambda s, o, c=c: ff(["-i", s, "-c:v", "libx264", "-preset", "veryfast", "-crf", str(c), o]))
ATTACKS["downscale50_upscale"] = ("luma", lambda L, r: _resize(_resize(L, W // 2, H // 2), W, H))
ATTACKS["crop10_resize"] = ("luma", crop_resize(0.10))
ATTACKS["crop20_resize"] = ("luma", crop_resize(0.20))
ATTACKS["noise_sigma5"] = ("luma", lambda L, r: L + r.normal(0, 5, L.shape))
ATTACKS["noise_sigma10"] = ("luma", lambda L, r: L + r.normal(0, 10, L.shape))
ATTACKS["gaussian_blur_s2"] = ("luma", lambda L, r: np.stack([cv2.GaussianBlur(f, (0, 0), 2) for f in L]))
ATTACKS["brightness_contrast"] = ("luma", lambda L, r: L * 1.2 + 15)
ATTACKS["fps_30_to_24"] = ("ffmpeg", lambda s, o: ff(["-i", s, "-vf", "fps=24", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", o]))
ATTACKS["frame_drop10"] = ("luma", drop_frames)
ATTACKS["hflip_mirror"] = ("ffmpeg", lambda s, o: ff(["-i", s, "-vf", "hflip", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", o]))
ATTACKS["rotate5"] = ("ffmpeg", lambda s, o: ff(["-i", s, "-vf", "rotate=5*PI/180", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", o]))
ATTACKS["crop40_crf40"] = ("ffmpeg", lambda s, o: ff(["-i", s, "-vf", "crop=iw*0.6:ih*0.6,scale=640:360", "-c:v", "libx264", "-preset", "veryfast", "-crf", "40", o]))
ATTACKS["scale160x90_crf40"] = ("ffmpeg", lambda s, o: ff(["-i", s, "-vf", "scale=160:90,scale=640:360", "-c:v", "libx264", "-preset", "veryfast", "-crf", "40", o]))
ATTACKS["noise40_blur4_crf40"] = ("ffmpeg", lambda s, o: ff(["-i", s, "-vf", "noise=alls=40:allf=t,gblur=sigma=4", "-c:v", "libx264", "-preset", "veryfast", "-crf", "40", o]))
for k in (2, 3):
    for kind in ("avg", "min", "max", "interleave") + (("majority",) if k == 3 else ()):
        ATTACKS[f"collusion{k}_{kind}"] = ("collude", (k, collude(kind)))
ATTACKS["removal_estimate_subtract"] = ("luma", estimate_subtract)
ATTACKS["removal_nlm_denoise"] = ("luma", nlm)


def setup(work, seed, seconds, n):
    """protect + enrol + export; returns the world for one seed."""
    P = lambda *a: os.path.join(work, *a)
    video.synth_clip(P("c.mp4"), seconds)
    asha = Sender(P("asha"))
    asha.protect(P("c.mp4"), P("m.kpf"), fraction=1.0)
    names, leaks = [], {}
    for k in range(n):
        name, num = f"user{k}", f"+91 98450 {10000 + k}"
        r = Receiver(P(name), num)
        r.face.enrol(face.simulated_embedding(name, 0.0))
        r.pin_sender(asha.card(), asha.card()["code"])
        asha.add_contact(name, num, r.card(), r.card()["code"])
        asha.share(P("m.kpf"), name, P(name + ".kpf"))
        r.open(P(name + ".kpf"), face.simulated_embedding(name, .15, 1), out_mp4=P(name + ".mp4"))
        names.append(name)
    refs = asha.build_refs(P("m.kpf"))
    code = {u: {int(i): b for i, b in r["code"].items()} for u, r in refs[0]["recipients"].items()}
    return dict(P=P, asha=asha, names=names, refs=refs, code=code)


def trial(world, attack, seed, idx):
    P, names, code = world["P"], world["names"], world["code"]
    rng = np.random.default_rng(seed * 1000 + idx)
    kind, fn = ATTACKS[attack]
    k = fn[0] if kind == "collude" else 1
    culprits = [names[(seed + j) % len(names)] for j in range(k)]
    out = P(f"atk_{attack}.mp4")
    ref_luma = video.decode_luma(P(culprits[0] + ".mp4"), W, H, FPS)  # uint8: 4x less RAM than float
    if kind == "ffmpeg":
        fn(P(culprits[0] + ".mp4"), out)
    elif kind == "luma":
        if fn is drop_frames:
            atk = drop_frames(ref_luma, rng)
        else:  # 30-frame chunks (segment-aligned): a whole-clip float copy OOM-killed the host
            atk = np.empty_like(ref_luma)
            for a in range(0, len(ref_luma), 30):
                atk[a:a + 30] = u8(fn(ref_luma[a:a + 30].astype(np.float32), rng))
        write_luma(atk, out)
        del atk
    else:
        Ls = [ref_luma] + [video.decode_luma(P(c + ".mp4"), W, H, FPS) for c in culprits[1:]]
        T = min(map(len, Ls)); write_luma(fn[1]([L[:T] for L in Ls], rng), out)
        del Ls
    cap = {}
    orig = tardos.accuse
    tardos.accuse = lambda users, y, p, fa=1e-6: (cap.update(y=dict(y)), orig(users, y, p, fa))[1]
    try:
        res = world["asha"].trace(P("m.kpf"), out, refs=world["refs"])
    finally:
        tardos.accuse = orig
    rk = {r["user"]: r["z"] for r in res["ranking"]}
    y = cap.get("y", {})
    yb = {i: int(v > 0) for i, v in y.items() if abs(v) > .5}
    ber = float(np.mean([all(code[c][i] != b for c in culprits) for i, b in yb.items()])) if yb else 1.0
    try:
        a = video.decode_luma(out, W, H, FPS)
        n = min(len(a), len(ref_luma))
        a, b = a[:n:10].astype(np.float32), ref_luma[:n:10].astype(np.float32)  # every 10th frame bounds RAM
        ps = video.psnr(a, b) if a.shape == b.shape else float("nan")
    except Exception:
        ps = float("nan")
    return dict(seed=seed, culprits=culprits, top1=res["ranking"][0]["user"] in culprits,
                accused=any(c in res["accused"] for c in culprits), caught=float(np.mean([c in res["accused"] for c in culprits])),
                false=sum(u not in culprits for u in res["accused"]),
                z=max(rk[c] for c in culprits), ber=ber, shift=res["shift_frames"],
                erased=1 - res["usable_segments"] / res["segments_total"], thr=res["threshold_z"], psnr=ps)


def run(seeds=5, seconds=20, recipients=5, only=None, log=print):
    names = [a for a in ATTACKS if only is None or a in only]
    rows = {a: [] for a in names}
    for s in range(seeds):
        work = tempfile.mkdtemp(prefix="kp_atk_")
        try:
            t0 = time.time()
            w = setup(work, s, seconds, recipients)
            for i, a in enumerate(names):
                try:
                    rows[a].append(trial(w, a, s, i))
                except Exception as e:  # a failed trace is a failed attack-resistance trial, recorded not hidden
                    rows[a].append(dict(seed=s, error=repr(e)[:200], top1=False, accused=False, caught=0.0, false=0, z=float("nan"), ber=1.0, erased=1.0, psnr=float("nan")))
            log(f"seed {s} done {time.time() - t0:.0f}s")
        finally:
            shutil.rmtree(work, ignore_errors=True)
    summ = {}
    for a, r in rows.items():
        m = lambda k: float(np.nanmean([x[k] for x in r])) if not all(np.isnan(x[k]) for x in r) else float("nan")
        summ[a] = dict(trials=len(r), top1_rate=m("top1"), accused_rate=m("accused"), colluders_caught=m("caught"), false_accusations=int(sum(x["false"] for x in r)),
                       mean_z=m("z"), ber=m("ber"), erased=m("erased"), psnr_db=m("psnr"), errors=sum("error" in x for x in r))
    cfg = dict(seeds=seeds, seconds=seconds, recipients=recipients, false_accuse=1e-6, alpha=1.7, bias='nuida', clip="synth_clip")
    return dict(config=cfg, summary=summ, trials=rows)


def markdown(res):
    c = res["config"]
    L = [f"# Attack robustness\n", f"{c['seeds']} seeds x {c['recipients']} recipients, {c['seconds']} s clip (= {c['seconds'] * 2} dual half-second segments), alpha={c['alpha']}, "
         f"false-accuse target {c['false_accuse']}. Collusion rows: accused/top1 = any colluder; per-colluder caught = mean share of colluders accused; z = best colluder. BER = observed bits matching no culprit.\n",
         "| attack | trials | top1 | accused | per-colluder caught | false acc. | mean z | BER | erased | PSNR dB | errors |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for a, s in res["summary"].items():
        L.append(f"| {a} | {s['trials']} | {s['top1_rate']:.2f} | {s['accused_rate']:.2f} | {s['colluders_caught']:.2f} | {s['false_accusations']} | {s['mean_z']:.2f} | {s['ber']:.2f} | {s['erased']:.2f} | {s['psnr_db']:.1f} | {s['errors']} |")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", "--seeds", dest="seeds", type=int, default=5); ap.add_argument("--seconds", type=int, default=120)
    ap.add_argument("--users", "--recipients", dest="recipients", type=int, default=5); ap.add_argument("--only")
    a = ap.parse_args()
    res = run(a.seeds, a.seconds, a.recipients, a.only.split(",") if a.only else None)
    os.makedirs("results", exist_ok=True)
    json.dump(res, open("results/attacks.json", "w"), indent=1, default=str)
    open("results/attacks.md", "w").write(markdown(res))
    print(markdown(res))
