# KeyPrint demo: setup and script

## 1. Set up (once, about 10 minutes)

You need **Python 3.10 or newer** and **FFmpeg with libx264**.

**Windows**
```
winget install Gyan.FFmpeg          (or download from gyan.dev and add its bin folder to PATH)
cd keyprint_pkg
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

**macOS**
```
brew install ffmpeg python
cd keyprint_pkg
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

**Linux**
```
sudo apt install ffmpeg python3-venv
cd keyprint_pkg
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Check it works: `python -m pytest -q tests` should say **31 passed**.
(On Windows run commands from inside `keyprint_pkg`; on macOS/Linux use `PYTHONPATH=. python3 -m pytest -q tests` if imports fail.)

## 2. Run

```
streamlit run app.py
```
A browser tab opens at http://localhost:8501. Allow camera access when asked.
Use the sidebar to move through the steps. **Overview → Reset** starts over.

**Before the presentation:** run through the whole flow once at home, then press **7 · Compare → Run comparison**
so a fresh result is saved (it takes about 1 minute; if anything fails on the day, the saved result is shown).

## 3. Demo script (about 8 minutes)

| Step | Do | Say |
|---|---|---|
| Overview | Show the diagram and the "real vs stand-in" table | "This is the reference implementation running live. The crypto, container, splicing and tracing are real. The phone key is emulated by a file, and the watermark and scheduler are stand-ins for the learned models." |
| 1 · Protect | Built-in clip (or your own phone video), 0.65, **Protect video** | "The sender cuts the video into 1-second segments, stores 39 of 60 as two invisibly different variants, and encrypts the whole container. Left: ffprobe reads the original. Right: it reads nothing from ours. Only a signed header with keys and a hash root is in clear." |
| 2 · Enrol | Enrol **Ravi** with your camera, then **Meera** with a teammate's face. Then tick "swap the key" and enrol Mallory | "Each phone makes its own key and keeps the face template locally. The 6-digit code check catches a key swapped on the way." |
| 3 · Share | Export for Ravi, then Meera | "Each share is its own file, about 1.3x the plain size, made in hundredths of a second with no re-encode. The coloured strips are each person's secret A/B pattern." |
| 4 · Open | Ravi.kpf on Ravi's phone, camera straight + head turned, **Open** | "Seven gates in order. The face is checked before any content key is used. The video plays." Then have Meera open Ravi.kpf (stops at gate 2), and have someone else sit in front of Ravi's camera (stops at gate 4). |
| 5 · Attacks | **Run all attacks** | "Forwarding, wrong SIM, wrong face, a photo, one flipped bit, a cut file, an edited header and a swapped capsule: every one is refused before a frame is produced. The control row still opens." |
| 6 · Leak & trace | Ravi, CRF 30, **Leak and trace** | "Ravi re-encodes and posts his copy. The sender reads the marks and only Ravi crosses the line set for a one-in-a-million false accusation." Optionally show "two people average": "ranked, but not formally accused with 60 seconds. That's a known limit, W3." |
| 7 · Compare | Show the table (or run it live) | "Same clip, same attacks. Plain MP4, one-key files and CENC-style DRM can't stop forwarding or name a leaker. CENC doesn't even notice tampering. Per-recipient re-encoding can trace, but costs a full encode per person and in practice a server. KeyPrint holds all five protections and adds a recipient in about 0.02 s, with no server." |
| 8 · Correctness | **Run the test suite now** | "31 automated tests, each an attack or a property from the PRD. All pass." |

## 4. Say these out loud (honesty points)

- Timings are from a laptop with a software encoder, not a phone.
- The "hardware" key is a file here; on Android it lives in Keystore/StrongBox.
- Liveness is a basic two-pose head-turn check, not certified anti-spoofing.
- The watermark is a classical stand-in. A recipient who estimates and subtracts it can remove it at a quality cost (PRD W2).
- No design stops someone filming the screen with another camera. We can only try to trace that copy, and that's untested.
- The core idea (per-segment variants under different keys) is known from AACS. Our contribution is doing it on the phone, with no server, plus contact, face and whole-container encryption.

## 5. If something goes wrong

- **Camera doesn't work:** choose "Upload photos" (a straight and a turned selfie) or "Simulated".
- **"face models missing":** the two `.onnx` files must be in `models/`.
- **ffmpeg not found:** reopen the terminal after installing, and check that `ffmpeg -version` works.
- **Anything stuck:** Overview → Reset, then start again from Protect.
