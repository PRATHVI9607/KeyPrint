# KeyPrint performance (measured)

Repeats per cell: 3; each cell is median / p95 of per-repeat values. Host: 12 CPUs. Clip 640x360@30, CRF 23, KP fraction 0.65, alpha 1.5.

Method notes: every op ran in a fresh process; CPU = self + ffmpeg children; peak RSS = max(python, ffmpeg child), which includes ~100-200 MB python+numpy+opencv baseline. Cost for N recipients is composed: `protect + N * add_recipient` (S3: `N * re-encode`, extrapolated from one measured re-encode). KP add_recipient is a measured `Sender.share()` (3 per repeat, pooled). S4 (AACS-style) is a minimal stand-in, not the real spec. KP open decrypts and writes the whole MP4 (not streaming), so its first-frame time is full-file open + one decode.

## Clip 10 s

| scheme | protect s | CPU s | peak RSS MB | add Nth recipient s | open gate s | first frame s | tamper detect s | MB/recipient |
|---|---|---|---|---|---|---|---|---|
| S0 | 0.39 / 0.40 | 2.35 / 2.39 | 305 / 305 | 0.000 / 0.000 | 0.000 / 0.000 | 0.058 / 0.062 | n/a (undetected) | 0.50 / 0.50 |
| S1 | 0.39 / 0.40 | 2.39 / 2.42 | 305 / 305 | 0.000 / 0.000 | 0.003 / 0.003 | 0.060 / 0.061 | 0.002 / 0.002 | 0.50 / 0.50 |
| S2 | 0.39 / 0.40 | 2.37 / 2.42 | 305 / 305 | 0.000 / 0.000 | 0.003 / 0.003 | 0.060 / 0.062 | n/a (undetected) | 0.50 / 0.50 |
| S3 | 1.63 / 1.64 | 6.85 / 6.87 | 336 / 337 | 1.633 / 1.637 | 0.003 / 0.003 | 0.063 / 0.065 | 0.002 / 0.002 | 0.56 / 0.57 |
| S4 | 0.39 / 0.40 | 2.37 / 2.42 | 305 / 305 | 0.000 / 0.000 | 0.003 / 0.003 | 0.059 / 0.060 | n/a (undetected) | 0.50 / 0.50 |
| KP | 1.18 / 1.21 | 10.40 / 10.41 | 666 / 697 | 0.010 / 0.010 | 0.066 / 0.072 | 0.115 / 0.118 | 0.006 / 0.006 | 0.72 / 0.72 |

Total sender time (s) / sender storage (MB), median:

| scheme | N=1 time | N=1 storage | N=5 time | N=5 storage | N=20 time | N=20 storage | N=50 time | N=50 storage |
|---|---|---|---|---|---|---|---|---|
| S0 | 0.4 | 0.5 | 0.4 | 0.5 | 0.4 | 0.5 | 0.4 | 0.5 |
| S1 | 0.4 | 0.5 | 0.4 | 0.5 | 0.4 | 0.5 | 0.4 | 0.5 |
| S2 | 0.4 | 0.5 | 0.4 | 0.5 | 0.4 | 0.5 | 0.4 | 0.5 |
| S3 | 1.6 | 0.6 | 8.2 | 2.8 | 32.7 | 11.3 | 81.6 | 28.2 |
| S4 | 0.4 | 0.5 | 0.4 | 0.5 | 0.4 | 0.5 | 0.4 | 0.5 |
| KP | 1.2 | 1.9 | 1.2 | 4.8 | 1.4 | 15.5 | 1.7 | 37.0 |

Break-even N, KP cheaper than re-encode-per-recipient on sender time: **1**.

Where KP is worse: sender protect 3.0x plain; export size 1.44x plain; master+1 export storage 3.8x plain; open latency 0.12 s vs 0.06 s plain.

## Clip 60 s

| scheme | protect s | CPU s | peak RSS MB | add Nth recipient s | open gate s | first frame s | tamper detect s | MB/recipient |
|---|---|---|---|---|---|---|---|---|
| S0 | 1.52 / 1.54 | 8.42 / 8.48 | 1296 / 1296 | 0.000 / 0.000 | 0.000 / 0.000 | 0.059 / 0.059 | n/a (undetected) | 2.96 / 2.96 |
| S1 | 1.53 / 1.54 | 8.49 / 8.55 | 1296 / 1296 | 0.000 / 0.000 | 0.009 / 0.009 | 0.068 / 0.069 | 0.005 / 0.006 | 2.96 / 2.96 |
| S2 | 1.53 / 1.55 | 8.51 / 8.58 | 1296 / 1296 | 0.000 / 0.000 | 0.008 / 0.009 | 0.068 / 0.069 | n/a (undetected) | 2.96 / 2.96 |
| S3 | 8.95 / 9.01 | 35.69 / 35.95 | 1296 / 1296 | 8.948 / 9.012 | 0.010 / 0.010 | 0.069 / 0.070 | 0.005 / 0.006 | 3.36 / 3.36 |
| S4 | 1.53 / 1.55 | 8.51 / 8.58 | 1296 / 1296 | 0.000 / 0.000 | 0.009 / 0.009 | 0.067 / 0.068 | n/a (undetected) | 2.96 / 2.96 |
| KP | 6.36 / 7.17 | 63.05 / 67.67 | 1298 / 1298 | 0.031 / 0.032 | 0.095 / 0.097 | 0.135 / 0.137 | 0.011 / 0.011 | 4.28 / 4.28 |

Total sender time (s) / sender storage (MB), median:

| scheme | N=1 time | N=1 storage | N=5 time | N=5 storage | N=20 time | N=20 storage | N=50 time | N=50 storage |
|---|---|---|---|---|---|---|---|---|
| S0 | 1.5 | 3.0 | 1.5 | 3.0 | 1.5 | 3.0 | 1.5 | 3.0 |
| S1 | 1.5 | 3.0 | 1.5 | 3.0 | 1.5 | 3.0 | 1.5 | 3.0 |
| S2 | 1.5 | 3.0 | 1.5 | 3.0 | 1.5 | 3.0 | 1.5 | 3.0 |
| S3 | 8.9 | 3.4 | 44.7 | 16.8 | 179.0 | 67.2 | 447.4 | 168.0 |
| S4 | 1.5 | 3.0 | 1.5 | 3.0 | 1.5 | 3.0 | 1.5 | 3.0 |
| KP | 6.4 | 11.5 | 6.5 | 28.7 | 7.0 | 92.9 | 8.0 | 221.5 |

Break-even N, KP cheaper than re-encode-per-recipient on sender time: **1**.

Where KP is worse: sender protect 4.2x plain; export size 1.45x plain; master+1 export storage 3.9x plain; open latency 0.14 s vs 0.06 s plain.

## Security properties held (OK = held)

| property | S0 | S1 | S2 | S3 | S4 | KP |
|---|---|---|---|---|---|---|
| An outsider can read codec, size, duration | NO | OK | OK | OK | NO * | OK |
| A forwarded copy plays for someone else | NO | NO | NO | NO | OK * | OK |
| Someone else on the recipient's unlocked phone | NO | NO | NO | NO | NO * | OK |
| A tampered file is refused before playing | NO | OK | NO | OK | NO * | OK |
| Leaker named after re-encoding (CRF 30) | NO | NO | NO | OK | NO * | OK |

`*` = by construction, not run. All others run live by `keyprint.compare_live` on a 30 s clip.

Charts: `perf_time_vs_n.svg`, `perf_storage_vs_n.svg` (storage = KP master + every export kept; S3 = one file per recipient).
