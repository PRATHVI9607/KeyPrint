# KeyPrint results and verdict

Measured on 11 December 2026 on a 12-core Linux laptop, software x264, 640x360 at 30 fps. **Not a phone.**
Raw tables: [results/perf.md](../results/perf.md), [results/attacks.md](../results/attacks.md),
[results/segments.md](../results/segments.md). Reproduce with `uv run python -m bench.perf` and
`uv run python -m bench.attacks`.

## Verdict per claim

| # | Claim | Verdict | Evidence |
|---|---|---|---|
| 1 | Outsider can't read the protected file | **Holds** | `ffprobe` reads nothing; only a signed header is in clear |
| 2 | Forwarded file won't play on another phone | **Holds** | Refused at capsule gate (tests, demo, Kotlin vectors) |
| 3 | Wrong person on the right phone is stopped | **Holds in the demo; enforced only on Android** | Python face gate is software policy; Android binds the key to a strong biometric (built, not run on a device) |
| 4 | Tampered / truncated / swapped file refused before any frame | **Holds** | 9 attack tests, 2000-mutation fuzz, 11 tampered vectors also rejected by the Kotlin reader |
| 5 | Single leaker named after re-encode, scale, crop, noise, blur, fps change, frame drop, removal attempts | **Holds** | 3/3 trials accused for every single-leaker attack, mean z 8.98 vs threshold about 5 |
| 6 | Innocent recipient never accused | **Holds** | 0 false accusations in all trials; threshold is an exact Chernoff bound at 1e-6 |
| 7 | Colluders (2 or 3 merging copies) named | **Weak on 60 s clips** | Always ranked first, but formally accused in only 0 to 67% of trials; needs several minutes of video |
| 8 | Adding a recipient costs well under a second | **Holds** | 0.031 s (60 s clip) vs 8.9 s to re-encode a marked copy |
| 9 | Cheaper than re-encoding per recipient | **Holds from N = 1** | 50 recipients, 60 s clip: 8.0 s vs 447 s |
| 10 | Overhead is small | **Partly** | Protect 4.2x a plain encode, export 1.45x plain size, master + 1 export 3.9x plain storage |
| 11 | Runs on a phone | **Not shown** | Android `:core` reader passes cross-implementation tests; `:app` builds but never ran on a device |

## How leak tracing works

```mermaid
flowchart LR
    L[Leaked video] --> F[Undo mirror / flip]
    F --> R[Register against master<br/>ORB + RANSAC + ECC]
    R --> T[Per-segment time search<br/>handles drops, fps change]
    T --> U[Read A-or-B per segment<br/>soft score vs decoys]
    U --> S[Soft Tardos score<br/>per recipient]
    S --> C{Chernoff bound<br/>FP at most 1e-6}
    C -->|above| A[Accuse]
    C -->|below| N[Rank only]
```

## Attack robustness (watermark v2, 0.5 s segments)

3 seeds x 5 recipients, 60 s clip (120 marked half-second segments). "accused" = leaker formally named.

| Attack | Leaker ranked 1st | Leaker accused | False accusations | Mean z |
|---|---|---|---|---|
| Re-encode CRF 23 / 30 / 35 / 40 | 3/3 | 3/3 | 0 | 8.98 |
| Downscale 50% and back | 3/3 | 3/3 | 0 | 8.98 |
| Crop 10% / 20% and resize | 3/3 | 3/3 | 0 | 8.98 |
| Gaussian noise sigma 5 / 10 | 3/3 | 3/3 | 0 | 8.98 |
| Gaussian blur sigma 2 | 3/3 | 3/3 | 0 | 8.98 |
| Brightness and contrast change | 3/3 | 3/3 | 0 | 8.98 |
| Frame rate 30 to 24 fps | 3/3 | 3/3 | 0 | 8.96 |
| Drop 10% of frames | 3/3 | 3/3 | 0 | 8.98 |
| Estimate-and-subtract removal | 3/3 | 3/3 | 0 | 8.98 |
| Non-local-means denoise removal | 3/3 | 3/3 | 0 | 8.98 |
| 2 colluders: average / min / max / interleave | 3/3 | 2/3 / 0/3 / 1/3 / 0/3 | 0 | 4.4 to 5.2 |
| 3 colluders: average / min / max / interleave / majority | 3/3 | 1/3 / 0/3 / 0/3 / 1/3 / 1/3 | 0 | 3.1 to 4.0 |

The mean z is identical across most single-leaker attacks because every segment is read with full confidence
(the soft score saturates). The attack did not reduce the signal enough to matter.

### Breaking it ourselves (harsher attacks, 3 seeds after the mirror fix)

| Attack | Leaker accused | False accusations | Mean z |
|---|---|---|---|
| Mirror (horizontal flip) | 3/3 (escaped before the fix) | 0 | 8.68 |
| Rotate 5 degrees | 3/3 | 0 | 8.68 |
| Crop 40% + CRF 40 | 3/3 | 0 | 7.55 (23% of segments unreadable) |
| Downscale to 160x90 + CRF 40 | 3/3 | 0 | 8.68 |
| Noise 40 + blur 4 + CRF 40 | 3/3 | 0 | 8.68 |
| Unmarked original (control, 1 seed) | nobody accused | 0 | 0.53 |

Full table: [results/attacks_harsh.md](../results/attacks_harsh.md). The mirror escape was found by us and fixed:
the tracer now tests the leak as-is, mirrored, upside-down and both, and keeps the best match before reading marks.

### Old watermark (v1) for comparison

v1 used one static pattern per segment and 1 s segments. On 20 s clips it ranked the leaker first after
re-encode, but broke on crop (10%: 80% ranked first; 20%: 40%) and 10% frame drop (25% bit errors), and could
never formally accuse on short clips. v2 fixes all three.

## Cost versus existing methods (60 s clip)

| Scheme | Protect s | Add recipient s | MB per recipient | Open to first frame s | 5 protections held |
|---|---|---|---|---|---|
| Plain MP4 | 1.52 | 0 | 2.96 | 0.059 | 0/5 |
| One key over file | 1.53 | 0 | 2.96 | 0.068 | 2/5 |
| CENC-style DRM | 1.53 | 0 | 2.96 | 0.068 | 0/5 |
| Re-encode per recipient | 8.95 | 8.948 | 3.36 | 0.069 | 3/5 |
| **KeyPrint** | 6.36 | **0.031** | 4.28 | 0.135 | **5/5** |

Total sender time for N recipients (60 s clip): KeyPrint 6.4 / 6.5 / 7.0 / 8.0 s for N = 1 / 5 / 20 / 50;
re-encode per recipient 8.9 / 44.7 / 179 / 447 s.

**Where KeyPrint is worse:** protect is 4.2x a plain encode (the motion-following mark), each export is 1.45x
plain size, master plus one export is 3.9x plain storage, and opening takes 0.14 s against 0.06 s.

## Security review

An independent review found 10 issues. All are fixed with an exploit test first:

| Issue | Fix |
|---|---|
| Sender pinning trusted the typed code without recomputing it | Code recomputed from the keys, constant-time compare |
| 6-digit pairing code (about 20 bits) could be brute-forced | 12 hex characters (48 bits) |
| Tracing threshold used a Gaussian approximation (real false-accuse rate higher) | Exact Chernoff bound, Monte-Carlo checked |
| Record files world-readable, written non-atomically | Atomic writes, mode 0600 |
| Container parser could throw unhandled errors / allocate unbounded memory | All lengths bounded, every error becomes a gate refusal, fuzzed |
| Master header signature not checked on share; `video_id` unvalidated | Both checked |
| Master secret wrapped without binding to the video | Wrapped with the video id as associated data |
| Capsule signature lacked domain separation | Signs a domain tag, header hash and copy id |
| Face gate skippable by calling the capsule code directly | **Not fixable in Python**; Android key needs a fresh biometric |
| Phone number described as a secret factor | Docs corrected: it is a public binding label |

## Known limits

- All timings are laptop timings with a software encoder.
- Collusion needs longer clips: a few minutes of video for 2 to 3 colluders.
- Filming the screen with a second camera is untested.
- Spliced segments decode bit-exactly in software; phone hardware decoders are untested.
