# KeyPrint

Secure video sharing from the sender's phone, with the recipient's identity built into every copy.

The sender records a video and shares it with a contact. Only that person, on that phone, after a face check,
can play it. If a copy leaks, the sender can tell **who** leaked it, even after the leaker re-encodes, crops or
rescales it. No server is involved.

This repo holds the Python reference implementation (the executable specification and demo), a Streamlit demo app,
benchmarks against existing methods, and an Android port of the receiver-side format reader.

## How it works

```mermaid
flowchart LR
    subgraph Sender phone
        R[Record video] --> E[Encode once<br/>1 s closed GOPs]
        E --> D[Chosen segments encoded twice<br/>A and B, invisible mark]
        D --> M[(Encrypted master<br/>never leaves phone)]
        M --> S[Share: pick A/B per segment<br/>from recipient codeword]
        S --> C[Seal capsule to recipient<br/>device key + phone number]
    end
    C -->|.kpf file| RX
    subgraph Recipient phone
        RX[Verify signed header] --> CAP[Open capsule<br/>device key]
        CAP --> F[Face check]
        F --> AUTH[Authenticate whole container]
        AUTH --> P[Play]
    end
    P -.leaked copy.-> T[Sender traces leak<br/>non-blind detection + Tardos score]
```

- **Whole container encrypted.** Only a short signed header and the capsule table are readable. Codec, length and
  resolution are hidden.
- **Per-recipient file.** Each recipient gets their own A/B pattern. Adding a recipient needs no new encode.
- **Gates in order.** Header signature, capsule (device key + number), face, container authentication. A file
  that fails any gate produces no frames.
- **Leak tracing.** The sender keeps both variants, so the leaked copy is registered against them (undoing crop,
  scale, frame drops) and scored with a soft Tardos code. Someone is accused only above a threshold that bounds
  false accusation at 1e-6.

## Quick start

Needs Python 3.10+, [uv](https://docs.astral.sh/uv/) and `ffmpeg` on PATH.

```
uv sync
uv run pytest -q                 # full suite, about 2 minutes
uv run streamlit run app.py      # demo app at http://localhost:8501
uv run python -m keyprint.demo   # same flow, command line
```

Presenter guide: [DEMO.md](DEMO.md) (what to click) and [EXPLANATION.md](EXPLANATION.md) (what to say, how it works). Full requirements and design: [docs/PRD.md](docs/PRD.md).

## Results (measured on a 12-core Linux laptop, software x264)

Against plain MP4, one-key file encryption, CENC-style DRM and re-encoding a marked copy per recipient
([results/perf.md](results/perf.md)):

| | KeyPrint | Re-encode per recipient |
|---|---|---|
| Protections held (outsider, forward, wrong person, tamper, trace) | **5/5** | 3/5 |
| Add one recipient, 60 s clip | **0.031 s** | 8.9 s |
| Total sender time, 60 s clip, 50 recipients | **8.0 s** | 447 s |
| Break-even recipients | KeyPrint cheaper from **N = 1** | |

Costs, stated plainly:

- Protect time is about 4.2x a plain encode.
- Each recipient's file is about 1.45x plain size.
- The sender's master is the largest overhead.
- Opening takes about 0.14 s to first frame, against 0.06 to 0.09 s for plain.

Security: an independent review found 10 issues, all fixed test-first. One exception: the face gate is enforceable
only on Android, through a biometric-bound Keystore key. Full verdict per claim, attack results and diagrams: **[docs/RESULTS.md](docs/RESULTS.md)**. A single leaker
was named in every trial of every single-leaker attack (re-encode, scale, crop, noise, blur, fps change, frame
drop, removal), with 0 false accusations.

## Limits

- Timings are from a laptop, not a phone.
- In Python the "hardware" key is a file, and the face gate is software policy. The Android `:app` module binds the
  key to a strong biometric, but it has not been run on a device.
- Naming a single leaker needs roughly 40 or more marked half-second segments, so a clip of about 20 s or longer. Naming colluders needs a few hundred segments, so videos of several minutes.
- Filming the screen with another camera cannot be prevented; tracing such a copy is untested.
- Per-segment variants under different keys is a known idea (AACS). The contribution is doing it on the
  capturing phone with no server, plus device and contact binding, a face gate and whole-container encryption.

## Layout

| Path | What |
|---|---|
| `keyprint/` | Reference implementation: `sender.py`, `receiver.py`, `container.py`, `crypto.py`, `video.py` (watermark), `tardos.py` |
| `app.py` | Streamlit demo |
| `tests/` | Unit, security, fuzz and end-to-end UI tests |
| `bench/` | `perf.py` (speed and size vs existing methods), `attacks.py` (watermark robustness) |
| `results/` | Saved benchmark output |
| `android/` | Kotlin `:core` format reader (cross-tested against Python-made files) and `:app` skeleton |
| `docs/` | PRD, design notes, diagrams |
