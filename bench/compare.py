"""Comparison benchmark. python -m bench.compare [workdir]

Measured on this machine (2 CPU cores, software x264). These are not phone numbers.
"""
import json, os, random, shutil, subprocess, sys, time
import numpy as np
from keyprint import container, crypto, face, video
from keyprint.receiver import Receiver
from keyprint.sender import Sender
from keyprint import scheduler

W, H, FPS = 640, 360, 30
ff = lambda a: subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + a, check=True)


def readable(path):
    return subprocess.run(["ffprobe", "-v", "error", "-show_format", path], capture_output=True).returncode == 0


def attack(src, dst, kind):
    vf = {"crf30": "null", "half": "scale=320:180,scale=640:360", "tone": "eq=brightness=0.06:contrast=1.15,noise=alls=6:allf=t"}[kind]
    ff(["-i", src, "-vf", vf, "-c:v", "libx264", "-crf", "30", "-preset", "veryfast", dst])


def main(work="bench_out", profiles="light,balanced,strict", seconds=60, n_recip=8, trials=4):
    import gc
    shutil.rmtree(work, ignore_errors=True); os.makedirs(work)
    P = lambda *a: os.path.join(work, *a)
    video.synth_clip(P("src.mp4"), seconds)
    frames = video.read_yuv(P("src.mp4"), W, H, FPS)
    nseg = len(frames) // FPS
    out = {"clip_seconds": seconds, "machine": "2-core Linux, software x264 veryfast, CRF 23", "schemes": {}}

    # S1 plain AES-GCM over one normal encode
    t = time.time(); enc = video.Encoder(W, H, FPS, 23); enc.write(frames); raw = enc.finish(); t_plain = time.time() - t
    video.mux_mp4(raw, FPS, P("plain.mp4"))
    size_plain = os.path.getsize(P("plain.mp4"))
    key = os.urandom(32)
    t = time.time(); blob = crypto.stream_seal(key, b"", open(P("plain.mp4"), "rb").read()); t_aes = time.time() - t
    open(P("plain.enc"), "wb").write(blob)
    out["schemes"]["S1 one key over whole file"] = dict(sender_s=round(t_plain + t_aes, 1), bytes=len(blob), x_size=round(len(blob) / size_plain, 2),
        add_recipient_s=0.0, add_recipient_bytes=0, metadata_visible=readable(P("plain.enc")), traceable="no")

    # S2 CENC-like: encrypt only the media payload, leave boxes readable
    data = bytearray(open(P("plain.mp4"), "rb").read())
    i = data.find(b"mdat") + 4
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    c = Cipher(algorithms.AES(key[:16]), modes.CTR(bytes(16))).encryptor()
    t = time.time(); data[i:] = c.update(bytes(data[i:])) + c.finalize(); t_c = time.time() - t
    open(P("cenc_like.mp4"), "wb").write(data)
    pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height,duration", "-of", "csv=p=0", P("cenc_like.mp4")], capture_output=True, text=True).stdout.strip()
    out["schemes"]["S2 CENC-style (payload only)"] = dict(sender_s=round(t_plain + t_c, 1), bytes=len(data), x_size=round(len(data) / size_plain, 2),
        add_recipient_s=0.0, add_recipient_bytes=0, metadata_visible=True, leaked_by_ffprobe=pr, traceable="no")

    # S3 per-recipient watermark and re-encode (server-side forensic style): cost of ONE recipient copy
    ms, vid = os.urandom(32), os.urandom(16)
    t = time.time(); enc = video.Encoder(W, H, FPS, 23)
    for i in range(nseg):
        enc.write(video.embed(frames[i*FPS:(i+1)*FPS], random.choice((1, -1)), 1.5, video.mark_field(frames[i * FPS:(i + 1) * FPS, :H], wm_seed(ms, vid, i))))
    r3 = enc.finish(); t3 = time.time() - t
    out["schemes"]["S3 re-encode per recipient"] = dict(sender_s_per_recipient=round(t3, 1), bytes_per_recipient=len(r3),
        x_size_per_recipient=round(len(r3) / len(raw), 2), add_recipient_s=round(t3, 1), add_recipient_bytes=len(r3),
        metadata_visible="depends on wrapper", traceable="yes (needs a full encode for every recipient)")

    # KeyPrint profiles
    for name, frac in [p for p in (("KeyPrint light 40%", 0.4), ("KeyPrint balanced 65%", 0.65), ("KeyPrint strict 100% (AACS-style)", 1.0)) if p[0].split()[1] in profiles.split(",")]:
        tag = name.split()[1]
        d = P(tag)
        asha = Sender(P("asha_" + tag))
        info = asha.protect(P("src.mp4"), d + ".kpf", fraction=frac)
        sender_s = info["t_read_schedule"] + info["t_encode"] + info["t_seal"]
        recs, files = [], []
        for k in range(n_recip):
            rc = Receiver(P(f"r_{tag}_{k}"), f"+9198450{k:05d}")
            rc.face.enrol(face.simulated_embedding(f"u{k}", 0.0)); rc.pin_sender(asha.card(), asha.card()["code"])
            asha.add_contact(f"u{k}", f"+9198450{k:05d}", rc.card(), rc.card()["code"])
            recs.append(rc); files.append(P(f"{tag}_u{k}.kpf"))
        t = time.time(); sh = asha.share(d + ".kpf", "u0", files[0]); t_share = time.time() - t
        for k in range(1, n_recip):
            asha.share(d + ".kpf", f"u{k}", files[k])
        res = recs[0].open(files[0], face.simulated_embedding("u0", .15, 1))
        luma = video.decode_luma(res["stream"], W, H)
        src_l = frames[:, :H]
        ps = video.psnr(luma, src_l[:len(luma)])
        plain_l = video.decode_luma(raw, W, H)
        ps_plain = video.psnr(plain_l, src_l[:len(plain_l)])
        del luma, plain_l
        refs = asha.build_refs(d + ".kpf")
        row = dict(sender_s=round(sender_s, 1), master_bytes=info["bytes"], x_size_master=round(info["bytes"] / size_plain, 2),
                   recipient_file_bytes=sh["file_bytes"], x_size_recipient=round(sh["file_bytes"] / size_plain, 2),
                   x_encode_time=round(sender_s / t_plain, 2), dual_segments=info["dual"], add_recipient_s=round(t_share, 3),
                   metadata_visible=readable(files[0]), psnr_recipient_db=round(ps, 2), psnr_plain_encode_db=round(ps_plain, 2),
                   traceable="yes")
        tr = {}
        for kind in ("crf30", "half", "tone"):
            ok = acc_wrong = rank1 = 0; zt = []
            for tno in range(trials):
                k = random.Random(tno * 7 + len(kind)).randrange(n_recip)
                recs[k].open(files[k], face.simulated_embedding(f"u{k}", .15, 5), out_mp4=P("v.mp4"))
                attack(P("v.mp4"), P("leak.mp4"), kind)
                o = asha.trace(d + ".kpf", P("leak.mp4"), refs=refs)
                rank1 += int(o["ranking"][0]["user"] == f"u{k}")
                zt.append(round(next(r["z"] for r in o["ranking"] if r["user"] == f"u{k}"), 1))
                ok += int(o["accused"] == [f"u{k}"]); acc_wrong += int(any(a != f"u{k}" for a in o["accused"]))
            tr[kind] = dict(accused_correctly=f"{ok}/{trials}", ranked_first=f"{rank1}/{trials}", wrong_accusations=acc_wrong, z_of_true_leaker=zt)
        k = 3; recs[k].open(files[k], face.simulated_embedding(f"u{k}", .15, 5), out_mp4=P("v.mp4")); attack(P("v.mp4"), P("leak.mp4"), "crf30")
        o = asha.trace(d + ".kpf", P("leak.mp4"), refs=refs, only=[f"u{j}" for j in range(n_recip) if j != k])
        tr["leaker_not_on_list"] = dict(accused=o["accused"], best_innocent_z=round(o["ranking"][0]["z"], 2), threshold=round(o["threshold_z"], 2))
        wins = 0; accs = []
        for a, b_ in ((0, 1), (2, 5), (4, 6), (1, 7)):
            recs[a].open(files[a], face.simulated_embedding(f"u{a}", .15, 5), out_mp4=P("a.mp4"))
            recs[b_].open(files[b_], face.simulated_embedding(f"u{b_}", .15, 5), out_mp4=P("b.mp4"))
            ff(["-i", P("a.mp4"), "-i", P("b.mp4"), "-filter_complex", "[0:v][1:v]blend=all_mode=average", "-c:v", "libx264", "-crf", "30", "-preset", "veryfast", P("col.mp4")])
            o = asha.trace(d + ".kpf", P("col.mp4"), refs=refs)
            wins += int({r["user"] for r in o["ranking"][:2]} == {f"u{a}", f"u{b_}"}); accs.append(o["accused"])
        tr["collusion_2"] = dict(top2_correct=f"{wins}/4", formally_accused=accs)
        row["tracing"] = tr
        out["schemes"][name] = row
        print(name, json.dumps(row, indent=1), flush=True)
        del refs, res
        gc.collect()
    json.dump(out, open(P("results.json"), "w"), indent=1)


if __name__ == "__main__":
    main(*sys.argv[1:3])
