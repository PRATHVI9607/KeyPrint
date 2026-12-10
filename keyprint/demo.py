"""End-to-end demo: python -m keyprint.demo [workdir]

Asha records and protects a clip, shares with Ravi and later Meera, the gates are tried with
wrong inputs, Ravi's copy is leaked after re-encoding, and Asha traces it.
"""
import os
import shutil
import subprocess
import sys
import time

from . import container, face, video
from .receiver import GateError, Receiver
from .sender import Sender


def readable(p):
    return subprocess.run(["ffprobe", "-v", "error", "-show_format", p], capture_output=True).returncode == 0


def banner(s):
    print(f"\n=== {s}")


def main(work="demo_out", seconds=60, fraction=0.65):
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    P = lambda *a: os.path.join(work, *a)
    banner("0. Record a test clip (synthetic, offline)")
    video.synth_clip(P("recorded.mp4"), seconds)
    print(f"clip: {seconds} s, {os.path.getsize(P('recorded.mp4')) / 1e6:.1f} MB")

    banner("1. Asha protects it on her phone (encode, dual segments, encrypt whole container)")
    asha = Sender(P("asha"))
    info = asha.protect(P("recorded.mp4"), P("master.kpf"), fraction=fraction)
    print({k: (round(v, 2) if isinstance(v, float) else v) for k, v in info.items()})
    print("ffprobe on the protected master:", "cannot read it" if not readable(P("master.kpf")) else "READABLE (bad)")

    banner("2. Enrol Ravi and Meera (short-code check, number, face on their own phones)")
    ravi, meera = Receiver(P("ravi"), "+91 98450 11111"), Receiver(P("meera"), "+91 98450 22222")
    for rc, person in ((ravi, "ravi"), (meera, "meera")):
        rc.face.enrol(face.simulated_embedding(person, 0.0))
        rc.pin_sender(asha.card(), asha.card()["code"])
    asha.add_contact("Ravi", "+91 98450 11111", ravi.card(), ravi.card()["code"])
    asha.add_contact("Meera", "+91 98450 22222", meera.card(), meera.card()["code"])
    try:
        asha.add_contact("Mallory", "+91 90000 00000", ravi.card(), "000000")
    except PermissionError as e:
        print("swapped key rejected:", e)

    banner("3. Share with Ravi only (a separate file holding only Ravi's variants)")
    sh = asha.share(P("master.kpf"), "Ravi", P("ravi.kpf"))
    print(sh, "| master", os.path.getsize(P("master.kpf")), "bytes")
    face_ravi = face.simulated_embedding("ravi", 0.15, seed=1)
    res = ravi.open(P("ravi.kpf"), face_ravi, out_mp4=P("ravi_view.mp4"))
    print("Ravi opens it, passed:", " > ".join(res["steps"]))
    print("manifest Ravi can see:", {k: v for k, v in res["manifest"].items() if k != "sizes"}, "(no dual-segment list)")

    banner("4. Things that must fail")
    raw = bytearray(open(P("ravi.kpf"), "rb").read())
    t = bytearray(raw); t[2000] ^= 1
    open(P("tampered.kpf"), "wb").write(t)
    _, body, caps, toff = container.read(P("ravi.kpf"))
    open(P("trunc.kpf"), "wb").write(bytes(raw[:toff - 20000]) + bytes(raw[toff:]))
    cases = [
        ("Meera opens Ravi's file (forwarded)", lambda: meera.open(P("ravi.kpf"), face.simulated_embedding("meera", .15, 2))),
        ("Ravi's face check with someone else's face", lambda: ravi.open(P("ravi.kpf"), face.simulated_embedding("kiran", .15, 3))),
        ("Ravi's phone but a different SIM number", lambda: Receiver(P("ravi"), "+91 90000 99999").open(P("ravi.kpf"), face_ravi)),
        ("Ravi with a photo (liveness fails)", lambda: ravi.open(P("ravi.kpf"), face_ravi, live_ok=False)),
        ("One flipped bit in the container", lambda: ravi.open(P("tampered.kpf"), face_ravi)),
        ("20 KB cut out of the encrypted body", lambda: ravi.open(P("trunc.kpf"), face_ravi)),
    ]
    for name, fn in cases:
        try:
            fn()
            print(f"  FAIL  {name}: opened")
        except Exception as e:
            print(f"  ok    {name}: refused ({e})")

    banner("5. Share with Meera later (new file, different A/B pattern, nothing changes for Ravi)")
    sh2 = asha.share(P("master.kpf"), "Meera", P("meera.kpf"))
    print(sh2)
    meera.open(P("meera.kpf"), face.simulated_embedding("meera", .15, 4), out_mp4=P("meera_view.mp4"))
    print("Meera opens hers. Ravi still opens his:", "face" in ravi.open(P("ravi.kpf"), face_ravi)["steps"])

    banner("6. Ravi leaks his copy: re-encoded at lower quality (CRF 30)")
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", P("ravi_view.mp4"), "-c:v", "libx264",
                    "-crf", "30", "-preset", "veryfast", P("leak.mp4")], check=True)
    t = time.time()
    out = asha.trace(P("master.kpf"), P("leak.mp4"))
    print(f"trace took {time.time() - t:.1f} s, usable segments {out['usable_segments']}/{out['segments_total']}, "
          f"threshold z={out['threshold_z']:.2f}")
    for r in out["ranking"]:
        print(f"  {r['user']:8s} z={r['z']:6.2f} matched={r['matched']}")
    print("ACCUSED:", out["accused"])
    return out


if __name__ == "__main__":
    main(*(sys.argv[1:2] or ["demo_out"]))
