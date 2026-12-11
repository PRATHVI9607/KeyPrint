# Segment length vs tracing margin (60 s synthetic clip, 640x360@30, fraction 1.0, CRF 23)

Leaks: re-encode CRF 30; 10% crop (5% per side) + resize back, CRF 30; same crop at CRF 40.
Plain = one encode of the clip at CRF 23 with the default 30-frame GOP (4.13 MB / 5.27 MB are the
plain encodes with a 15 / 10-frame GOP, i.e. the unavoidable keyframe cost). Single run per row;
z depends on the random per-recipient code, so +-1 is noise.

| seg_frames | segments | export MB | vs plain 30-GOP | vs plain same GOP | PSNR dB | protect s | Ravi z (CRF30) | thr z | margin | Meera z |
|---|---|---|---|---|---|---|---|---|---|---|
| 30 | 60  | 3.44 | 1.17x | 1.17x | 41.1 | 8.4 | 7.11  | 4.95 | +2.2 | -0.48 |
| 15 | 120 | 4.34 | 1.47x | 1.05x | 41.0 | 8.7 | 9.54  | 5.05 | +4.5 | 1.05  |
| 10 | 180 | 5.24 | 1.78x | 0.99x | 41.0 | 8.8 | 11.16 | 5.08 | +6.1 | 0.57  |

Crop 10% + resize gave the same z as the plain re-encode in all three rows (every segment
registered and decoded, soft bits saturated). Harsher leak (crop + CRF 40):

| seg_frames | Ravi z | thr z | accused | Meera z |
|---|---|---|---|---|
| 30 | 7.11  | 4.95 | Ravi | -0.48 |
| 15 | 9.30  | 5.03 | Ravi | 1.11  |
| 10 | 10.22 | 5.14 | Ravi | -0.14 |

All 60 / 120 / 180 segments were usable in every case: per-segment detection holds at 10 frames.
Registration is already estimated once per clip (detect_bits), so no change was needed there.

Default: 15 frames (0.5 s). 10 frames exceeds the 1.6x size budget (1.78x); 30 has the thinnest margin.
At 15 frames a given number of marked segments needs half the video (about 20 s for the ~40 a single leaker needs).

## Protect time (same clip, seg 30, 2 runs each)

| version | protect s |
|---|---|
| before (serial mark_field, gray filler to enc1) | 14.5 / 14.7 |
| after (ThreadPoolExecutor, enc1 only gets dual segments) | 8.4 / 8.5 |

1.7x faster. Plain encode of the same clip is 0.9 s, so protect is still ~9x plain: the per-frame
DIS flow + mask cost is the floor, and threads stop scaling past ~4 workers on this machine
(a process pool did no better). The mask smoothing was moved to 1/4 resolution (corr 0.9996 with the old mask).
