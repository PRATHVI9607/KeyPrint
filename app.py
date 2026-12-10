"""KeyPrint demo app.   Run:  streamlit run app.py

A visual front end over the reference implementation in keyprint/. Nothing here re-implements
the crypto or the video pipeline: every button calls the same Sender / Receiver code the tests use.
"""
import html
import json
import os
import shutil
import subprocess
import sys
import time

import altair as alt
import pandas as pd
import streamlit as st

import keyprint
from keyprint import compare_live, container, face, face_real, video
from keyprint.receiver import GateError, Receiver
from keyprint.sender import Sender

ROOT = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(ROOT, "demo_state")
P = lambda *a: os.path.join(WORK, *a)
META = P("meta.json")
GATES = ["Header signature (sender pinned)", "Own capsule found, signed by sender", "Phone number + hardware key",
         "Face match + liveness", "Whole container authenticated", "Merkle root matches signed header",
         "Segments decrypted"]
DEFAULT_PEOPLE = [("Ravi", "+91 98450 11111"), ("Meera", "+91 98450 22222")]

st.set_page_config(page_title="KeyPrint demo", page_icon="🔐", layout="wide")
st.markdown("""<style>
.seg{display:inline-block;width:12px;height:22px;margin:1px;border-radius:2px}
.gate{padding:8px 12px;margin:4px 0;border-radius:6px;font-size:15px}
.ok{background:#e6f4ea;border-left:5px solid #1e8e3e}.bad{background:#fce8e6;border-left:5px solid #c5221f}
.todo{background:#f1f3f4;border-left:5px solid #bdc1c6;color:#80868b}
.hex{font-family:monospace;font-size:12px;word-break:break-all;background:#f8f9fa;padding:8px;border-radius:6px}
</style>""", unsafe_allow_html=True)


if keyprint.FFMPEG_DIR is None:
    st.error("FFmpeg not found. The demo needs ffmpeg.exe and ffprobe.exe.")
    st.markdown("""
**Fix (pick one), then restart with `python -m streamlit run app.py`:**
1. **Quickest:** download *ffmpeg-release-essentials.zip* from https://www.gyan.dev/ffmpeg/builds/ , unzip it,
   and copy its **bin** folder into this project so you have `keyprint_pkg\\ffmpeg\\bin\\ffmpeg.exe`
   and `ffprobe.exe`. No PATH changes needed.
2. Or run `winget install Gyan.FFmpeg` in PowerShell (this app also looks in winget's install folder).
3. Or set an environment variable `KEYPRINT_FFMPEG` to the folder that holds ffmpeg.exe.
""")
    st.stop()

# ---------------------------------------------------------------------------- state helpers
def meta():
    return json.load(open(META)) if os.path.exists(META) else {"people": {}, "shares": {}}


def save_meta(m):
    os.makedirs(WORK, exist_ok=True)
    json.dump(m, open(META, "w"), indent=1)


def sender():
    return Sender(P("asha"))


def receiver(name, number=None, m=None):
    m = m or meta()
    p = m["people"][name]
    thr = face_real.MATCH_THRESHOLD if p["face_mode"] == "real" else 0.75
    return Receiver(P("people", name), number or p["number"], face_threshold=thr)


def probe(path):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height,r_frame_rate:format=duration,size",
                        "-of", "default=nw=1", path], capture_output=True, text=True)
    return (p.stdout.strip() or p.stderr.strip() or "nothing")[:600], p.returncode == 0 and bool(p.stdout.strip())


def seg_strip(n, dual, code=None, title=""):
    cells = []
    for i in range(n):
        if i not in dual:
            c, t = "#dadce0", f"segment {i}: single (unmarked)"
        elif code is None:
            c, t = "#f9ab00", f"segment {i}: stored as A and B"
        else:
            b = code.get(str(i), code.get(i))
            c, t = ("#1a73e8", f"segment {i}: variant A") if b == 0 else ("#e8710a", f"segment {i}: variant B")
        cells.append(f'<span class="seg" style="background:{c}" title="{t}"></span>')
    st.markdown(f"<div><b>{html.escape(title)}</b><br>{''.join(cells)}</div>", unsafe_allow_html=True)


def show_gates(steps_passed, failed_msg=None):
    out = []
    for i, g in enumerate(GATES):
        if i < steps_passed:
            out.append(f'<div class="gate ok">✅ {g}</div>')
        elif i == steps_passed and failed_msg:
            out.append(f'<div class="gate bad">⛔ {g}<br><small>{html.escape(failed_msg)}</small></div>')
        else:
            out.append(f'<div class="gate todo">◻ {g}</div>')
    st.markdown("".join(out), unsafe_allow_html=True)


def master_record():
    s = sender()
    if not os.path.exists(P("master.kpf")):
        return None, None
    h, *_ = container.read(P("master.kpf"))
    rec, _, _ = s._record(h["video_id"])
    return rec, h


def face_input(key, label, allow_turn=True):
    """Returns dict(mode, straight, turned) from camera or upload."""
    src = st.radio(f"{label}: face source", ["Camera", "Upload photos", "Simulated"], horizontal=True, key=key + "_src",
                   help="Simulated uses random vectors, as in the original reference code.")
    out = {"mode": src}
    if src == "Camera":
        out["straight"] = st.camera_input("Look straight at the camera", key=key + "_c1")
        if allow_turn:
            out["turned"] = st.camera_input("Now turn your head a little to one side", key=key + "_c2")
    elif src == "Upload photos":
        out["straight"] = st.file_uploader("Photo looking straight", type=["jpg", "jpeg", "png"], key=key + "_u1")
        if allow_turn:
            out["turned"] = st.file_uploader("Photo with head turned", type=["jpg", "jpeg", "png"], key=key + "_u2")
    return out


def live_face_for(name, fi, m):
    """Turn a face_input() result into (embedding, live_ok, details) for Receiver.open."""
    p = m["people"][name]
    if fi["mode"] == "Simulated" or p["face_mode"] == "sim":
        who = st.session_state.get("sim_who_" + name, name)
        return face.simulated_embedding(who, .15, int(time.time()) % 1000), True, {"mode": "simulated", "as": who}
    if not fi.get("straight"):
        return None, False, {"error": "no face picture given"}
    s_bytes = fi["straight"].getvalue()
    emb = face_real.embedding(s_bytes)
    if fi.get("turned"):
        enrolled = face.np.array(json.load(open(P("people", name, "face.json"))))
        ok, d = face_real.liveness_check(enrolled, s_bytes, fi["turned"].getvalue())
        return emb, ok and d["same_person"], d
    return emb, False, {"error": "liveness needs the second (turned) picture"}


# ---------------------------------------------------------------------------- pages
def page_overview():
    st.title("KeyPrint: secure video sharing with embedded identity")
    st.caption("Samsung PRISM worklet - working demo of the sender-side architecture, running the reference code live")
    c1, c2 = st.columns([3, 2])
    with c1:
        st.image(os.path.join(ROOT, "docs", "png", "arch.png"), caption="Architecture (PRD section 4)")
    with c2:
        st.markdown("""
**The problem.** A shared video should be unreadable to outsiders, open only for the intended person on the
intended phone, refuse tampering, and point back to the recipient if it leaks.

**The flow in this demo**
1. **Protect** - the sender encodes 1-second segments; chosen segments get two invisibly marked variants (A/B); the
   whole container is encrypted and signed.
2. **Enrol** - recipients' keys are pinned with a 6-digit code check; phone number and face are registered.
3. **Share** - one file per recipient, holding *their* A/B pattern, sealed to their phone key and number.
4. **Open** - the receiver passes seven gates in order, face before any content key is used.
5. **Leak & trace** - a leaked, re-encoded copy is matched back to the recipient.
6. **Compare** - the same attacks against methods used today, measured live.
""")
    st.subheader("What is real in this demo and what is a stand-in")
    st.table(pd.DataFrame([
        ["Segmenting, two-variant encoding, splicing", "Real (FFmpeg / x264)", "Android MediaCodec"],
        ["Whole-container encryption, signatures, Merkle root", "Real (AES-GCM STREAM, ECDSA P-256, RFC 6962)", "Tink + Keystore"],
        ["Capsules bound to device key + phone number", "Real crypto; device key is a file (emulation)", "StrongBox / Keystore"],
        ["Face check", "Real face models (YuNet + SFace) on camera or photos", "BiometricPrompt + EdgeFace"],
        ["Liveness", "Basic two-pose head-turn check (not certified)", "Platform strong biometric"],
        ["Watermark", "Classical spread-spectrum stand-in", "Learned KP-Mark model"],
        ["Segment scheduler", "Heuristic (detail + motion)", "Learned KP-Place model"],
        ["Timings", "This laptop, software encoder", "To be measured on phones"],
    ], columns=["Part", "In this demo", "Planned product"]))
    with st.expander("Mentor requirements and where they are shown"):
        st.table(pd.DataFrame([
            ["No live feed", "Recorded files only (Protect page)"],
            ["Face ID as top layer", "Gate 4, before any content key is used (Open page)"],
            ["Contact necessary", "Phone number mixed into the capsule key (Open page, wrong-SIM attack)"],
            ["Single share at a time", "One exported file per recipient (Share page)"],
            ["Whole container encrypted", "ffprobe cannot read anything (Protect page, Compare page)"],
            ["Container not vulnerable", "Tamper, truncation, header edit, capsule swap refused (Attacks page)"],
            ["Comparison with current methods", "Compare page, measured live"],
        ], columns=["Requirement", "Where in the demo"]))
    if st.button("Reset demo (delete all demo files)", type="secondary"):
        shutil.rmtree(WORK, ignore_errors=True)
        st.success("Reset. Start at Protect.")


def page_protect():
    st.header("1 · Protect (sender phone)")
    st.write("The sender records a video. KeyPrint cuts it into 1-second segments, picks which ones are stored in two "
             "invisibly marked variants, encrypts the **whole container** and signs it. This master file never leaves the sender.")
    c1, c2 = st.columns(2)
    with c1:
        src = st.radio("Video", ["Built-in 60 s test clip", "Upload my own video"], horizontal=True)
        up = st.file_uploader("Video file (first 60 s used, scaled to 640x360)", type=["mp4", "mov", "mkv", "avi", "3gp"]) \
            if src.startswith("Upload") else None
    with c2:
        frac = st.slider("Share of segments stored as A/B (dual)", 0.2, 1.0, 0.65, 0.05,
                         help="Light 0.4, balanced 0.65, strict 1.0 (PRD section 11)")
    if st.button("Protect video", type="primary"):
        shutil.rmtree(WORK, ignore_errors=True)
        os.makedirs(WORK)
        with st.spinner("Encoding two variants, sealing segments, encrypting the container..."):
            if up:
                raw = P("upload" + os.path.splitext(up.name)[1])
                open(raw, "wb").write(up.getvalue())
                subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", raw, "-t", "60", "-vf",
                                "scale=640:360,fps=30", "-an", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
                                P("recorded.mp4")], check=True)
            else:
                video.synth_clip(P("recorded.mp4"), 60)
            info = sender().protect(P("recorded.mp4"), P("master.kpf"), fraction=frac)
        save_meta({"people": {}, "shares": {}, "protect": info})
        st.success("Protected.")
    m = meta()
    if "protect" not in m:
        st.info("Press **Protect video** to start.")
        return
    info = m["protect"]
    rec, h = master_record()
    a, b, c, d = st.columns(4)
    a.metric("Segments", info["segments"])
    b.metric("Dual (A/B) segments", info["dual"])
    c.metric("Master size", f"{info['bytes'] / 1e6:.1f} MB", f"original {os.path.getsize(P('recorded.mp4')) / 1e6:.1f} MB", delta_color="off")
    d.metric("Sender time", f"{info['t_read_schedule'] + info['t_encode'] + info['t_seal']:.1f} s",
             f"seal only {info['t_seal']:.2f} s", delta_color="off")
    seg_strip(rec["n"], set(rec["dual"]), title="Segment map (grey = single, orange = stored as A and B)")
    st.subheader("Can anyone read the protected file?")
    c1, c2 = st.columns(2)
    t1, ok1 = probe(P("recorded.mp4"))
    t2, ok2 = probe(P("master.kpf"))
    with c1:
        st.markdown("**Original video - `ffprobe`**")
        st.code(t1)
        st.video(P("recorded.mp4"))
    with c2:
        st.markdown("**Protected master - `ffprobe`**")
        st.code(t2 if ok2 else "ffprobe: Invalid data found when processing input\n(no codec, resolution, duration or structure visible)")
        raw = open(P("master.kpf"), "rb").read()
        hl = int.from_bytes(raw[4:8], "big")
        st.markdown("**What is in clear:** only the signed header (keys, Merkle root, lengths):")
        hdr = json.loads(raw[8:8 + hl])
        st.json({k: (v[:24] + "..." if isinstance(v, str) and len(v) > 28 else v) for k, v in hdr.items()})
        st.markdown("**First bytes of the encrypted body:**")
        st.markdown(f'<div class="hex">{raw[16 + hl:16 + hl + 160].hex(" ")}</div>', unsafe_allow_html=True)


def page_enrol():
    st.header("2 · Enrol recipients (on their own phones)")
    st.write("Each recipient's phone makes a hardware key pair and registers the owner's face **locally**. "
             "The key reaches the sender by QR or message; both people read a 6-digit code aloud, so a swapped key is caught.")
    m = meta()
    if "protect" not in m:
        st.warning("Protect a video first.")
        return
    s = sender()
    c1, c2 = st.columns(2)
    name = c1.text_input("Recipient name", "Ravi" if "Ravi" not in m["people"] else "Meera")
    number = c2.text_input("Recipient phone number (SIM)", dict(DEFAULT_PEOPLE).get(name, "+91 98450 33333"))
    fi = face_input("enrol", "Enrolment", allow_turn=False)
    swap = st.checkbox("Simulate an attacker swapping the key on the way (code will not match)")
    go = st.button("Enrol", type="primary")
    if go:
        try:
            if fi["mode"] != "Simulated" and not fi.get("straight"):
                st.error("Give a face picture, or choose Simulated.")
                return
            mode = "sim" if fi["mode"] == "Simulated" else "real"
            m["people"][name] = {"number": number, "face_mode": mode}
            rc = receiver(name, m=m)
            if mode == "real":
                emb, turn, box, n = face_real.analyse(fi["straight"].getvalue())
                rc.face.enrol(emb)
            else:
                rc.face.enrol(face.simulated_embedding(name, 0.0))
            rc.pin_sender(s.card(), s.card()["code"])
            card = rc.card()
            typed = "000000" if swap else card["code"]
            st.write(f"Code shown on {name}'s phone: **{card['code']}** · code typed on the sender's phone: **{typed}**")
            s.add_contact(name, number, card, typed)
            save_meta(m)
            st.success(f"{name} enrolled. Key pinned, number {number} stored, face template kept on {name}'s phone only.")
        except PermissionError as e:
            m["people"].pop(name, None)
            st.error(f"Refused: {e}")
        except face_real.FaceError as e:
            m["people"].pop(name, None)
            st.error(f"Face problem: {e}")
    if m["people"]:
        st.subheader("Enrolled")
        st.table(pd.DataFrame([[n, p["number"], "real (camera/photo)" if p["face_mode"] == "real" else "simulated"]
                               for n, p in m["people"].items()], columns=["Name", "Phone number", "Face"]))


def page_share():
    st.header("3 · Share (one file per recipient)")
    st.write("Each share exports a **separate file** holding one variant of every segment, chosen by that person's secret "
             "code word, re-encrypted under a fresh key, plus a capsule sealed to their phone key and number. No re-encode.")
    m = meta()
    rec, _ = master_record()
    if not rec or not m["people"]:
        st.warning("Protect a video and enrol at least one recipient first.")
        return
    who = st.selectbox("Share with", list(m["people"]))
    if st.button("Export file for " + who, type="primary"):
        try:
            t = time.time()
            r = sender().share(P("master.kpf"), who, P(f"{who}.kpf"))
            r["seconds"] = round(time.time() - t, 3)
            m["shares"][who] = r
            save_meta(m)
            st.success(f"{who}.kpf created in {r['seconds']} s")
        except ValueError as e:
            st.warning(str(e))
    rec, _ = master_record()
    if m["shares"]:
        st.subheader("Shared files")
        rows = []
        for n, r in m["shares"].items():
            rows.append([n, f"{r['file_bytes'] / 1e6:.2f} MB", f"{os.path.getsize(P('master.kpf')) / 1e6:.2f} MB",
                         f"{r['capsule_bytes']} B", f"{r.get('seconds', 0)} s", r["copy_id"]])
        st.table(pd.DataFrame(rows, columns=["Recipient", "File size", "Master size", "Capsule", "Export time", "Copy id"]))
        st.subheader("Each person's hidden A/B pattern (what makes a leak traceable)")
        st.caption("Blue = variant A, orange = variant B, grey = single segment. The recipient's own file does not say which "
                   "segments were dual, and they never receive the other variant.")
        for n in m["shares"]:
            seg_strip(rec["n"], set(rec["dual"]), rec["recipients"][n]["code"], title=n)


def page_open():
    st.header("4 · Open (receiver phone): seven gates in order")
    m = meta()
    if not m["shares"]:
        st.warning("Share a file first.")
        return
    c1, c2 = st.columns([2, 3])
    with c1:
        files = sorted(f for f in os.listdir(WORK) if f.endswith(".kpf") and f != "master.kpf")
        f = st.selectbox("File received", files)
        device = st.selectbox("Opened on whose phone", list(m["people"]))
        num = st.text_input("SIM number in that phone", m["people"][device]["number"])
        if m["people"][device]["face_mode"] == "sim":
            st.session_state["sim_who_" + device] = st.selectbox("Simulated face in front of the camera",
                                                                 [device, "someone else"], key="simsel")
            fi = {"mode": "Simulated"}
        else:
            fi = face_input("open", "Face at open")
        go = st.button("Open video", type="primary")
    with c2:
        if go:
            steps, err, res, d = 0, None, None, {}
            try:
                emb, live, d = live_face_for(device, fi, m)
                rc = receiver(device, num, m)
                res = rc.open(P(f), emb, live_ok=live, out_mp4=P("view.mp4"))
                steps = len(GATES)
            except GateError as e:
                err = str(e)
                steps = {"container": 0, "sender": 0, "header-signature": 0, "capsule": 1, "capsule-signature": 1,
                         "contact+hardware": 2, "expiry": 2, "face": 3, "integrity": 5, "segment": 6}.get(e.gate, 0)
                if e.gate == "container" and "authentication" in err:
                    steps = 4
            except face_real.FaceError as e:
                err, steps = f"[face] {e}", 3
            show_gates(steps, err)
            if d:
                with st.expander("Face check details"):
                    st.json(d)
            if res:
                st.success("All gates passed. Playing (keys in memory only; on Android with FLAG_SECURE).")
                st.video(P("view.mp4"))


def page_attacks():
    st.header("5 · Attacks that must fail")
    st.write("Each row runs a real attack against the real file. The container must refuse **before** any frame is produced.")
    m = meta()
    names = list(m["shares"])
    if len(names) < 2:
        st.warning("Share with two recipients (e.g. Ravi and Meera) first.")
        return
    a, b = names[0], names[1]
    if st.button("Run all attacks", type="primary"):
        raw = open(P(f"{a}.kpf"), "rb").read()
        _, body, caps, toff = container.read(P(f"{a}.kpf"))
        hl = int.from_bytes(raw[4:8], "big")
        flip = bytearray(raw); flip[8 + hl + 8 + len(body) // 2] ^= 1
        open(P("atk_flip.kpf"), "wb").write(flip)
        open(P("atk_trunc.kpf"), "wb").write(raw[:toff - 20000] + raw[toff:])
        hdr = bytearray(raw); i = raw.find(b'"chunk"'); hdr[i + 9] = ord("9") if hdr[i + 9] != ord("9") else ord("8")
        open(P("atk_header.kpf"), "wb").write(hdr)
        hb, bb, cb, _ = container.read(P(f"{b}.kpf"))
        ha, ba, _, _ = container.read(P(f"{a}.kpf"))
        container.write(P("atk_swap.kpf"), ha, ba, cb)
        good_face = lambda who: (face.simulated_embedding(who, .15, 3) if m["people"][who]["face_mode"] == "sim" else
                                 face.np.array(json.load(open(P("people", who, "face.json")))))
        cases = [
            (f"{a}'s file forwarded to {b}", lambda: receiver(b).open(P(f"{a}.kpf"), good_face(b))),
            (f"{a}'s phone, but a different SIM number", lambda: receiver(a, "+91 90000 99999").open(P(f"{a}.kpf"), good_face(a))),
            (f"{a}'s phone, someone else's face", lambda: receiver(a).open(P(f"{a}.kpf"), face.simulated_embedding("intruder", .1, 1))),
            (f"{a}'s face from a photo (liveness fails)", lambda: receiver(a).open(P(f"{a}.kpf"), good_face(a), live_ok=False)),
            ("One flipped bit in the encrypted body", lambda: receiver(a).open(P("atk_flip.kpf"), good_face(a))),
            ("20 KB cut out of the body", lambda: receiver(a).open(P("atk_trunc.kpf"), good_face(a))),
            ("Header edited (chunk size changed)", lambda: receiver(a).open(P("atk_header.kpf"), good_face(a))),
            (f"{b}'s capsule pasted onto {a}'s body", lambda: receiver(b).open(P("atk_swap.kpf"), good_face(b))),
            (f"Control: {a} opens own file normally", lambda: receiver(a).open(P(f"{a}.kpf"), good_face(a))),
        ]
        rows = []
        for n, fn in cases:
            try:
                fn()
                rows.append([n, "✅ opened" if n.startswith("Control") else "❌ OPENED (bad)", ""])
            except Exception as e:
                rows.append([n, "⛔ refused" if not n.startswith("Control") else "❌ refused (bad)", str(e)])
        st.session_state["attacks"] = rows
    if "attacks" in st.session_state:
        st.table(pd.DataFrame(st.session_state["attacks"], columns=["Attack", "Result", "Which gate stopped it"]))


def page_trace():
    st.header("6 · A recipient leaks the video: trace it")
    st.write("The recipient plays their file, records or re-encodes it, and posts it. The sender aligns the leaked clip, reads "
             "the A/B mark in each dual segment, and scores every recipient. Someone is named only above a threshold set for a "
             "one-in-a-million chance of accusing an innocent person.")
    m = meta()
    names = list(m["shares"])
    if not names:
        st.warning("Share with at least one recipient first.")
        return
    c1, c2 = st.columns(2)
    leaker = c1.selectbox("Who leaks", names + (["Two people average their copies"] if len(names) > 1 else []))
    atk = c2.selectbox("What they do to it", ["Re-encode at lower quality (CRF 30)", "Shrink to half size and back, CRF 30",
                                              "Brightness, contrast and noise, CRF 30", "Upload my own leaked file"])
    up = st.file_uploader("Leaked video", type=["mp4", "mov", "mkv"]) if atk.startswith("Upload") else None
    if st.button("Leak and trace", type="primary"):
        with st.spinner("Making the leaked copy and tracing..."):
            ff = lambda args: subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + args, check=True)
            face_of = lambda who: (face.simulated_embedding(who, .15, 3) if m["people"][who]["face_mode"] == "sim" else
                                   face.np.array(json.load(open(P("people", who, "face.json")))))
            if up:
                open(P("leak.mp4"), "wb").write(up.getvalue())
                truth = "unknown"
            else:
                vf = {"Re": "null", "Sh": "scale=320:180,scale=640:360", "Br": "eq=brightness=0.06:contrast=1.15,noise=alls=6:allf=t"}[atk[:2]]
                if leaker.startswith("Two"):
                    x, y = names[0], names[1]
                    receiver(x).open(P(f"{x}.kpf"), face_of(x), out_mp4=P("lx.mp4"))
                    receiver(y).open(P(f"{y}.kpf"), face_of(y), out_mp4=P("ly.mp4"))
                    ff(["-i", P("lx.mp4"), "-i", P("ly.mp4"), "-filter_complex", f"[0:v][1:v]blend=all_mode=average,{vf}",
                        "-c:v", "libx264", "-crf", "30", "-preset", "veryfast", P("leak.mp4")])
                    truth = f"{x} + {y}"
                else:
                    receiver(leaker).open(P(f"{leaker}.kpf"), face_of(leaker), out_mp4=P("lx.mp4"))
                    ff(["-i", P("lx.mp4"), "-vf", vf, "-c:v", "libx264", "-crf", "30", "-preset", "veryfast", P("leak.mp4")])
                    truth = leaker
            t = time.time()
            out = sender().trace(P("master.kpf"), P("leak.mp4"))
            out["seconds"] = round(time.time() - t, 1)
            out["truth"] = truth
            st.session_state["trace"] = out
    out = st.session_state.get("trace")
    if not out:
        return
    a, b, c, d = st.columns(4)
    a.metric("Accused", ", ".join(out["accused"]) or "nobody")
    b.metric("Actually leaked by", out["truth"])
    c.metric("Dual segments read", f"{out['segments_used']}/{out['segments_total']}")
    d.metric("Trace time", f"{out['seconds']} s")
    df = pd.DataFrame([{"Recipient": r["user"], "z score": round(r["z"], 2), "Segments matching": r["matched"]} for r in out["ranking"]])
    thr = out["threshold_z"]
    bars = alt.Chart(df).mark_bar().encode(
        x=alt.X("Recipient:N", sort="-y"), y=alt.Y("z score:Q", title="z score"),
        color=alt.condition(alt.datum["z score"] >= thr, alt.value("#c5221f"), alt.value("#9aa0a6")),
        tooltip=list(df.columns))
    rule = alt.Chart(pd.DataFrame({"t": [thr]})).mark_rule(strokeDash=[6, 4], color="black").encode(y=alt.Y("t:Q", title="z score"))
    label = alt.Chart(pd.DataFrame({"t": [thr], "txt": [f"accusation threshold z = {thr:.2f}"]})).mark_text(
        align="left", dx=5, dy=-8).encode(y="t:Q", text="txt:N", x=alt.value(5))
    st.altair_chart((bars + rule + label).properties(height=320), width="stretch")
    st.dataframe(df, hide_index=True)
    c1, c2 = st.columns(2)
    if os.path.exists(P("lx.mp4")):
        c1.markdown("**Recipient's decrypted view**"); c1.video(P("lx.mp4"))
    c2.markdown("**Leaked copy**"); c2.video(P("leak.mp4"))
    st.caption("Two colluders averaging copies: with a 60 s clip both usually rank at the top, but a formal accusation needs "
               "far more segments (PRD 11.3, weakness W3). This is stated, not hidden.")


def page_compare():
    st.header("7 · Methods used today vs KeyPrint (measured live)")
    st.write("All five schemes are built from the **same clip** and hit with the **same attacks**. Every cell below is the "
             "result of actually running the attack, not a claim.")
    with st.expander("What the baselines are (minimal implementations written for this comparison)"):
        st.markdown("""
- **S0 Plain MP4** - what a messaging app sends today.
- **S1 One key over the whole file** - password-style encryption. The key travels with the file or by message,
  as the seed file does in the reference design.
- **S2 CENC-style DRM** - AES-CTR on the media payload only, MP4 structure left readable, no integrity check
  (as in Common Encryption 'cenc'). In real products a licence server delivers the key.
- **S3 Forensic watermark** - every recipient gets a full re-encode with their own mark (the server-side A/B approach), then S1 encryption.
- **KP KeyPrint** - this project. (Faces in this table are simulated so the run is unattended.)
""")
    src_opt = st.radio("Clip", ["Same clip as the Protect page", "Built-in test clip"], horizontal=True)
    if st.button("Run comparison (about 1 minute)", type="primary"):
        src = P("recorded.mp4") if src_opt.startswith("Same") and os.path.exists(P("recorded.mp4")) else None
        os.makedirs(WORK, exist_ok=True)
        if not src:
            src = P("cmp_src.mp4")
            video.synth_clip(src, 60)
        with st.status("Running...", expanded=True) as stt:
            res = compare_live.run(src, P("cmp"), log=lambda s: stt.write(s))
            stt.update(label="Done", state="complete")
        res["trace"] = {k: {"accused": v["accused"], "threshold_z": v["threshold_z"]} for k, v in res["trace"].items()}
        json.dump(res, open(P("compare.json"), "w"), indent=1)
    path = P("compare.json")
    fallback = os.path.join(ROOT, "results", "compare_live.json")
    if not os.path.exists(path) and os.path.exists(fallback):
        path = fallback
        st.info("Showing the last saved run. Press the button to run it again live.")
    if not os.path.exists(path):
        return
    res = json.load(open(path))
    S = compare_live.SCHEMES
    st.subheader("Security: does the attack succeed?")
    head = "".join(f"<th>{html.escape(compare_live.NAMES[s])}</th>" for s in S)
    body = ""
    for test, r in res["rows"].items():
        tds = "".join(
            f'<td style="background:{"#e6f4ea" if r[s]["good"] else "#fce8e6"}">{"✅" if r[s]["good"] else "❌"} '
            f'{html.escape(r[s]["text"])}</td>' for s in S)
        body += f"<tr><td><b>{html.escape(test)}</b></td>{tds}</tr>"
    held = "".join(f"<td><b>{sum(r[s]['good'] for r in res['rows'].values())} / {len(res['rows'])}</b></td>" for s in S)
    st.markdown(f"""<table style="width:100%;border-collapse:collapse;font-size:13px">
<tr style="background:#f1f3f4"><th style="width:16%">Attack / property</th>{head}</tr>{body}
<tr style="background:#f1f3f4"><td><b>Protections that held</b></td>{held}</tr></table>
<style>td,th{{border:1px solid #dadce0;padding:6px;vertical-align:top;text-align:left}}</style>""", unsafe_allow_html=True)
    st.subheader("Cost (this laptop, software encoder, 60 s clip)")
    c = res["cost"]
    st.dataframe(pd.DataFrame([[compare_live.NAMES[s], c[s]["sender_s"], c[s]["file_mb"], c[s]["x_plain_size"], c[s]["add_recipient_s"],
                                c[s]["storage_mb"], c[s]["server"]] for s in S],
                              columns=["Scheme", "Sender time (s)", "File sent (MB)", "x plain size", "Add a recipient (s)",
                                       "Sender storage (MB)", "Server needed"]), hide_index=True, width="stretch")
    st.markdown(f"""
**How to read it**
- Only S3 and KeyPrint can name a leaker. S3 pays a **full re-encode for every recipient**
  ({c['S3']['add_recipient_s']} s each here, and in practice a server); KeyPrint pays one larger encode once and then
  **{c['KP']['add_recipient_s']} s** per recipient, with no server.
- KeyPrint's costs: about {c['KP']['x_plain_size']}x file size and a master of {c['KP']['storage_mb']} MB kept on the sender phone.
- S3 traces with a higher score because *every* segment carries a mark; KeyPrint marks {res['dual']} of {res['segments']}.
- None of these stops someone filming the screen with another camera. KeyPrint can only try to trace such a copy (untested).
""")


def page_correct():
    st.header("8 · Is it correct? Automated test suite")
    st.write("31 tests cover the crypto, the container and the attacks. Each one is an attack or a property from the PRD.")
    st.table(pd.DataFrame([
        ["Random bit flips anywhere never change what plays", "test_fuzz_bitflips_never_change_output"],
        ["Truncation, reordering, tampering, wrong context refused", "test_stream_detects_truncation_reorder_tamper_wrongaad"],
        ["Capsule swap / forged sender / header edit refused", "test_capsule_swap_rejected, test_forged_sender_rejected, test_header_edit_rejected"],
        ["Capsule only opens with the right phone number", "test_contact_binding_and_normalisation"],
        ["No content key is used before the face check", "test_no_decrypt_before_face"],
        ["Protected files are opaque to ffprobe", "test_protected_files_are_opaque"],
        ["Export hides which segments were dual", "test_export_is_smaller_and_hides_dual_positions"],
        ["Spliced A/B stream is bit-exact", "test_splice_is_bit_exact"],
        ["Leaker identified after re-encode", "test_trace_identifies_leaker_after_reencode"],
        ["Innocent scores behave as the threshold assumes", "test_innocent_scores_are_standardised"],
    ], columns=["Property", "Test"]))
    if st.button("Run the test suite now", type="primary"):
        with st.spinner("Running pytest (about 20-40 s)..."):
            p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"], cwd=ROOT,
                               capture_output=True, text=True, env={**os.environ, "PYTHONPATH": ROOT})
        (st.success if p.returncode == 0 else st.error)(p.stdout.strip().splitlines()[-1] if p.stdout.strip() else "no output")
        st.code(p.stdout[-3000:] + p.stderr[-1000:])


PAGES = {"Overview": page_overview, "1 · Protect": page_protect, "2 · Enrol": page_enrol, "3 · Share": page_share,
         "4 · Open": page_open, "5 · Attacks": page_attacks, "6 · Leak & trace": page_trace,
         "7 · Compare": page_compare, "8 · Correctness": page_correct}
with st.sidebar:
    st.markdown("### 🔐 KeyPrint demo")
    page = st.radio("Step", list(PAGES), label_visibility="collapsed")
    st.caption("Sender: Asha · reference implementation · not phone timings")
    if not face_real.available():
        st.warning("Face models missing in models/: real face check disabled, use Simulated.")
PAGES[page]()
