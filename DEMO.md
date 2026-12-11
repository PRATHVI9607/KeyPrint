# KeyPrint demo guide

How to set up, run and present the KeyPrint demo: a working model of the sender-side architecture, plus a live
comparison with methods used today.

**Length:** about 8 to 10 minutes, plus questions.
**What it proves:** the architecture works end to end (protect → enrol → share → open → trace), the container
refuses every attack we throw at it, and KeyPrint holds protections that current methods do not.
**How it works and what to say:** [EXPLANATION.md](EXPLANATION.md).
**What it is not:** the Android app. It runs the reference implementation in Python on a laptop.

---

## 1. Setup (do this the night before)

### 1.1 Get the code

```
git clone https://github.com/PRATHVI9607/KeyPrint
cd KeyPrint
uv sync
```

Use Python 3.10 or newer and [uv](https://docs.astral.sh/uv/). `uv sync` creates `.venv` and installs everything; always start tools with `uv run`.

### 1.2 Get FFmpeg (needed for every video step)

**Easiest, with no PATH changes:**
1. Download **ffmpeg-release-essentials.zip** from https://www.gyan.dev/ffmpeg/builds/
2. Unzip it and copy its `bin` folder into the project:
   ```
   KeyPrint\ffmpeg\bin\ffmpeg.exe
   KeyPrint\ffmpeg\bin\ffprobe.exe
   ```
   The app finds it there automatically. The folder is git-ignored.

Other options: `winget install Gyan.FFmpeg` (the app also checks winget's folder), `brew install ffmpeg` on macOS,
or `sudo apt install ffmpeg` on Linux.

### 1.3 Check that everything works

```
uv run pytest -q
```
It should print **51 passed** (about 2 minutes). If it does, the crypto, the video pipeline and FFmpeg all work.

### 1.4 Start the app

```
uv run streamlit run app.py
```
A browser tab opens at http://localhost:8501. **Allow camera access** when the browser asks.

### 1.5 Rehearse once, then warm up

1. Go through every step in section 3 once.
2. On **7 · Compare**, press **Run comparison** (about 1 minute). A fresh result is saved, so if anything fails on
   the day the page still shows a result.
3. **Overview → Reset demo**, so you start clean in front of the audience.

---

## 2. Before you present: checklist

- [ ] `uv run pytest -q` says 51 passed on the presenting laptop
- [ ] App open in the browser, camera allowed, laptop on charge
- [ ] Overview page showing, demo reset
- [ ] A teammate ready to be "Meera" on camera (and someone to be the "intruder")
- [ ] Optional: a 20 to 60 s video from your phone copied to the laptop (looks better than the built-in clip)
- [ ] Notifications off, browser zoom at 100% or 110%

---

## 3. The demo, step by step

Each step lists **Do** (the exact clicks), **You should see** (what appeared in our test runs) and **Say**.

### Step 0 · Overview (1 min)

**Do:** Stay on **Overview**. Point at the diagram, then the "What is real" table.

**Say:**
> "This is the KeyPrint reference implementation running live. Every button calls the real sender and receiver
> code. The encryption, container, splicing, face check and tracing are real. Three parts are stand-ins: the phone's
> secure key is a file, and the watermark and segment chooser are simple versions of the models we'll train."

### Step 1 · Protect (1 min)

**Do:** **1 · Protect** → pick *Built-in 60 s test clip* (or *Upload my own video*) → keep the slider at **1.0** →
**Protect video**. It takes about 10 to 15 s.

**You should see:**
- 120 half-second segments, all **dual (A/B)** at slider 1.0
- Master about **8.7 MB**, against an original of about 3 MB (protect takes about 6 to 10 s)
- A segment strip: grey = single, orange = stored as A and B
- Left: `ffprobe` reads codec, size and duration of the original. Right: **nothing readable** from the protected file
- Only a signed header in clear (keys, Merkle root, lengths), then random-looking bytes

**Say:**
> "The sender cuts the video into one-second segments. About two thirds are stored in two invisibly different
> versions. Then the **whole container** is encrypted, as the mentors required. A normal tool can't even tell it's
> a video. This master never leaves the sender's phone."

### Step 2 · Enrol (1.5 min)

**Do:**
1. **2 · Enrol** → name **Ravi**, number `+91 98450 11111` → face source **Camera** → take a picture of yourself
   → **Enrol**.
2. Name **Meera**, number `+91 98450 22222` → Camera → your teammate's face → **Enrol**.
3. Name **Mallory** → Simulated → tick **"Simulate an attacker swapping the key"** → **Enrol**.

**You should see:** a 12-character code (4-4-4) for each person and "enrolled" for Ravi and Meera. For Mallory:
**Refused: short code mismatch**.

**Say:**
> "Each recipient's phone makes its own key and keeps the face template **on that phone only**. The face is never put
> inside the video. Both people compare a 12-character code, so if someone swaps the key on the way, like Mallory here,
> enrolment is refused."

*If the camera fails:* use **Upload photos** or **Simulated**. The rest of the demo works the same.

### Step 3 · Share (1 min)

**Do:** **3 · Share** → choose **Ravi** → **Export file for Ravi** → choose **Meera** → **Export file for Meera**.

**You should see:**
- Each file about **4.3 MB** (about 1.45× a plain encode), made in about **0.03 s**
- A capsule of a few hundred bytes
- Two coloured strips (blue = A, orange = B) that are **different** for Ravi and Meera

**Say:**
> "Single share at a time: each person gets their **own file** with their own hidden pattern of A and B, sealed to
> their phone's key and phone number. No re-encoding, so it takes hundredths of a second. Ravi's file doesn't say
> which segments were doubled, and he never gets the other version."

### Step 4 · Open (1.5 min)

**Do:**
1. **4 · Open** → file **Ravi.kpf** → phone **Ravi** → Camera: one picture looking straight, one with your head
   turned → **Open video**.
2. File **Ravi.kpf** → phone **Meera** → **Open video**.
3. File **Ravi.kpf** → phone **Ravi** → someone else's face on camera → **Open video**.

**You should see:**
1. All **7 gates green**, and the video plays
2. Stops at gate 2: **no capsule for this device**
3. Stops at gate 4: **face check failed**

**Say:**
> "Seven checks, in order. The face is checked **before** any content key is used, and the whole container is
> authenticated before anything is decrypted. A forwarded file stops at gate two. The right phone with the wrong
> person stops at gate four."

### Step 5 · Attacks (1 min)

**Do:** **5 · Attacks** → **Run all attacks**.

**You should see:** eight attacks **refused**, and the control row **opened**:

| Attack | Stopped by |
|---|---|
| Ravi's file forwarded to Meera | capsule |
| Ravi's phone, different SIM number | contact + hardware key |
| Ravi's phone, someone else's face | face |
| Face from a photo (liveness fails) | face |
| One flipped bit in the body | container authentication |
| 20 KB cut out | container |
| Header edited | header signature |
| Meera's capsule pasted onto Ravi's body | container authentication |

**Say:**
> "Each row is a real attack on the real file. Every one is refused **before a single frame is produced**. The last
> row shows the normal case still works."

### Step 6 · Leak & trace (1.5 min)

**Do:** **6 · Leak & trace** → who leaks **Ravi** → **Re-encode at lower quality (CRF 30)** → **Leak and trace**.
It takes about 10 to 20 s.

**You should see:** **Accused: Ravi**, and actually leaked by Ravi. In the bar chart, Ravi is about
about **z = 9**, well above the dashed threshold line (about 5.0), and Meera is around 0.

**Say:**
> "Ravi plays his copy, re-encodes it and posts it. The sender reads the hidden mark in each doubled segment and
> scores everyone. Someone is named only above a line set so the chance of accusing an innocent person is one in a
> million. Only Ravi crosses it."

*Optional:* choose **Two people average their copies**. Usually nobody is formally accused with 60 s.
> "That's a known limit: catching two people working together needs a few hundred marked segments, so longer
> videos. It's in the PRD as weakness W3."

### Step 7 · Compare (1.5 min)

**Do:** **7 · Compare** → show the saved table, or press **Run comparison** live (about 1 minute).

**You should see** (our last run):

| | Plain MP4 | One key over file | CENC-style DRM | Re-encode per person | **KeyPrint** |
|---|---|---|---|---|---|
| Nothing readable to an outsider | ❌ | ✅ | ❌ | ✅ | ✅ |
| Forwarded copy won't play | ❌ | ❌ | ❌ | ❌ | ✅ |
| Wrong person on the phone stopped | ❌ | ❌ | ❌ | ❌ | ✅ |
| Tampered file refused | ❌ | ✅ | ❌ | ✅ | ✅ |
| Leaker named after re-encode | ❌ | ❌ | ❌ | ✅ | ✅ |
| **Protections held** | 0/5 | 2/5 | 0/5 | 3/5 | **5/5** |
| Time to add one recipient | 0 s | 0 s | 0 s | ~8.9 s (full encode) | **~0.03 s** |

**Say:**
> "Same clip, same attacks, all run live. A plain MP4, a password-protected file and CENC-style DRM can't stop a
> forwarded copy or name a leaker, and CENC doesn't even notice tampering. Re-encoding a marked copy per person can
> trace, but it costs a full encode for every recipient, and in practice a server. KeyPrint holds all five, adds a
> recipient in hundredths of a second, and needs no server."

**Be fair about costs:** KeyPrint files are about 1.45× plain size, protecting is about 4× a plain encode, the master plus one
export is about 3.9× plain storage, and the per-person re-encode scores higher when tracing because every segment carries a mark.

### Step 8 · Correctness (30 s)

**Do:** **8 · Correctness** → **Run the test suite now**.

**You should see:** **51 passed**.

**Say:**
> "Fifty-one automated tests. Each one is an attack or a property from the PRD: bit flips, truncation, capsule
> swaps, a face check before decryption, tracing. All pass."

---

## 4. Say these out loud (honesty points)

- Timings are from a laptop with a software encoder, **not a phone**.
- The "hardware" key is a **file** here. On Android it lives in Keystore/StrongBox and can't be exported.
- Liveness is a basic **head-turn check**, not certified anti-spoofing.
- The watermark is a **classical stand-in**. Someone who estimates and subtracts it can remove it at a quality
  cost (PRD W2). The learned model is meant to fix that.
- **Filming the screen** with another camera can't be prevented by any design. We can only try to trace that copy,
  and that's untested.
- Per-segment variants under different keys is a known idea (AACS, Blu-ray). Our contribution is doing it **on the
  phone, with no server**, with contact binding, a face gate and whole-container encryption.

---

## 5. Likely questions

**Has this run on a phone?**
No. This is the executable specification. Next comes the Android port: MediaCodec, Keystore and BiometricPrompt.

**What's the biggest risk?**
Whether phone hardware decoders accept segments spliced from two encodes. It works bit-exactly in software, and
it's the first thing to test on real phones.

**Why not just re-encode a marked copy for each person?**
It works, as the comparison shows, but every recipient costs a full encode, and in practice a server. KeyPrint
encodes once and adds a person in about 0.03 s.

**What if someone screen-records?**
On Android, FLAG_SECURE blocks on-device recording. Filming with another camera can't be blocked, so the mark is
meant to survive that and allow tracing. That's still to be measured.

**Where is the face data?**
Only on the recipient's phone, as a template. It's never in the video and never sent to the sender.

**What does "contact binding" do if phone numbers aren't secret?**
The number is mixed into the capsule key as a second factor. The phone's private key is still needed, so knowing
a number alone opens nothing (PRD W7).

**Can two recipients team up?**
Averaging copies is handled by the code design, but formally naming colluders needs far more marked segments,
about 190 to 300 (PRD table 11.3). With short clips we can report a ranking, not an accusation.

---

## 6. If something goes wrong

| Problem | Fix |
|---|---|
| `FileNotFoundError [WinError 2]` or "FFmpeg not found" | Put `ffmpeg.exe` and `ffprobe.exe` in `KeyPrint\ffmpeg\bin\` (section 1.2) and restart |
| `ModuleNotFoundError` (skimage, cv2, ...) | `uv sync`, then start with `uv run streamlit run app.py` |
| Camera shows nothing | Allow camera in the browser (padlock icon in the address bar), or use **Upload photos** or **Simulated** |
| "face models missing" | The two `.onnx` files must be in `models/` (they're in the repo) |
| "no face found" | Face the camera with better light. Only one face in frame |
| Open fails at gate 4 for the right person | Retake both pictures: one straight, one with the head **clearly** turned |
| Trace accuses nobody for a single leaker | Keep the slider at **1.0** and use a clip of at least 20 s |
| Compare run fails or is slow | The saved result from rehearsal is shown automatically |
| Anything stuck | **Overview → Reset demo**, then start again at Protect |

---

## 7. Where things are

| Path | What |
|---|---|
| `app.py` | The demo app (Streamlit) |
| `keyprint/` | Reference implementation: `sender.py`, `receiver.py`, `container.py`, `crypto.py`, `video.py`, `tardos.py` |
| `keyprint/face_real.py` | Real face check (YuNet + SFace) and the head-turn liveness check |
| `keyprint/compare_live.py` | Live comparison against current methods |
| `tests/` | 51 tests |
| `docs/PRD.md` | Product requirements document |
| `results/compare_live.json` | Last saved comparison result |
| `docs/RESULTS.md` | All measured results and the verdict per claim |
| `EXPLANATION.md` | How it works and what to say |
| `demo_assets/` | Ready-made demo videos (local only, not in git) |
