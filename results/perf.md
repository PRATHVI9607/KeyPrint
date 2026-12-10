# KeyPrint performance (measured)

Repeats per cell: 5; each cell is median / p95 of per-repeat values. Host: 12 CPUs. Clip 640x360@30, CRF 23, KP fraction 0.65, alpha 1.5.

Method notes: every op ran in a fresh process; CPU = self + ffmpeg children; peak RSS = max(python, ffmpeg child), which includes ~100-200 MB python+numpy+opencv baseline. Cost for N recipients is composed: `protect + N * add_recipient` (S3: `N * re-encode`, extrapolated from one measured re-encode). KP add_recipient is a measured `Sender.share()` (3 per repeat, pooled). S4 (AACS-style) is a minimal stand-in, not the real spec. KP open decrypts and writes the whole MP4 (not streaming), so its first-frame time is full-file open + one decode.

## Clip 10 s

| scheme | protect s | CPU s | peak RSS MB | add Nth recipient s | open gate s | first frame s | tamper detect s | MB/recipient |
|---|---|---|---|---|---|---|---|---|
| S0 | 0.45 / 0.53 | 2.48 / 2.53 | 263 / 263 | 0.000 / 0.000 | 0.000 / 0.000 | 0.063 / 0.066 | n/a (undetected) | 0.50 / 0.50 |
| S1 | 0.45 / 0.54 | 2.51 / 2.56 | 263 / 263 | 0.000 / 0.000 | 0.003 / 0.005 | 0.067 / 0.069 | 0.002 / 0.003 | 0.50 / 0.50 |
| S2 | 0.46 / 0.54 | 2.50 / 2.57 | 263 / 263 | 0.000 / 0.000 | 0.003 / 0.004 | 0.069 / 0.103 | n/a (undetected) | 0.50 / 0.50 |
| S3 | 0.79 / 0.96 | 3.24 / 3.48 | 263 / 263 | 0.789 / 0.962 | 0.004 / 0.005 | 0.070 / 0.089 | 0.003 / 0.005 | 0.71 / 0.72 |
| S4 | 0.46 / 0.54 | 2.58 / 2.63 | 263 / 263 | 0.000 / 0.000 | 0.003 / 0.004 | 0.077 / 0.087 | n/a (undetected) | 0.50 / 0.50 |
| KP | 0.98 / 1.72 | 4.53 / 5.22 | 275 / 275 | 0.009 / 0.013 | 0.080 / 0.097 | 0.128 / 0.142 | 0.011 / 0.013 | 0.69 / 0.69 |

Total sender time (s) / sender storage (MB), median:

| scheme | N=1 time | N=1 storage | N=5 time | N=5 storage | N=20 time | N=20 storage | N=50 time | N=50 storage |
|---|---|---|---|---|---|---|---|---|
| S0 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 |
| S1 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 |
| S2 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 |
| S3 | 0.8 | 0.7 | 3.9 | 3.6 | 15.8 | 14.3 | 39.5 | 35.7 |
| S4 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 |
| KP | 1.0 | 1.9 | 1.0 | 4.7 | 1.2 | 15.0 | 1.4 | 35.7 |

Break-even N, KP cheaper than re-encode-per-recipient on sender time: **2**.

Where KP is worse: sender protect 2.2x plain; export size 1.39x plain; master+1 export storage 3.8x plain; open latency 0.13 s vs 0.06 s plain.

## Clip 30 s

| scheme | protect s | CPU s | peak RSS MB | add Nth recipient s | open gate s | first frame s | tamper detect s | MB/recipient |
|---|---|---|---|---|---|---|---|---|
| S0 | 1.30 / 2.02 | 6.33 / 6.92 | 659 / 660 | 0.000 / 0.000 | 0.000 / 0.000 | 0.093 / 0.127 | n/a (undetected) | 1.49 / 1.49 |
| S1 | 1.30 / 2.02 | 6.38 / 6.95 | 659 / 660 | 0.000 / 0.000 | 0.006 / 0.008 | 0.078 / 0.099 | 0.004 / 0.006 | 1.49 / 1.49 |
| S2 | 1.30 / 2.03 | 6.40 / 6.96 | 659 / 660 | 0.000 / 0.000 | 0.007 / 0.008 | 0.078 / 0.083 | n/a (undetected) | 1.49 / 1.49 |
| S3 | 2.13 / 3.10 | 8.51 / 9.54 | 660 / 660 | 2.126 / 3.100 | 0.008 / 0.010 | 0.092 / 0.098 | 0.005 / 0.007 | 2.22 / 2.22 |
| S4 | 1.32 / 2.03 | 6.54 / 7.03 | 659 / 660 | 0.000 / 0.000 | 0.006 / 0.007 | 0.085 / 0.099 | n/a (undetected) | 1.49 / 1.49 |
| KP | 3.01 / 4.54 | 12.32 / 14.50 | 661 / 661 | 0.024 / 0.028 | 0.102 / 0.108 | 0.153 / 0.169 | 0.016 / 0.019 | 2.06 / 2.06 |

Total sender time (s) / sender storage (MB), median:

| scheme | N=1 time | N=1 storage | N=5 time | N=5 storage | N=20 time | N=20 storage | N=50 time | N=50 storage |
|---|---|---|---|---|---|---|---|---|
| S0 | 1.3 | 1.5 | 1.3 | 1.5 | 1.3 | 1.5 | 1.3 | 1.5 |
| S1 | 1.3 | 1.5 | 1.3 | 1.5 | 1.3 | 1.5 | 1.3 | 1.5 |
| S2 | 1.3 | 1.5 | 1.3 | 1.5 | 1.3 | 1.5 | 1.3 | 1.5 |
| S3 | 2.1 | 2.2 | 10.6 | 11.1 | 42.5 | 44.3 | 106.3 | 110.8 |
| S4 | 1.3 | 1.5 | 1.3 | 1.5 | 1.3 | 1.5 | 1.3 | 1.5 |
| KP | 3.0 | 5.7 | 3.1 | 13.9 | 3.5 | 44.9 | 4.2 | 106.7 |

Break-even N, KP cheaper than re-encode-per-recipient on sender time: **2**.

Where KP is worse: sender protect 2.3x plain; export size 1.38x plain; master+1 export storage 3.8x plain; open latency 0.15 s vs 0.09 s plain.

## Clip 60 s

| scheme | protect s | CPU s | peak RSS MB | add Nth recipient s | open gate s | first frame s | tamper detect s | MB/recipient |
|---|---|---|---|---|---|---|---|---|
| S0 | 1.85 / 1.92 | 9.18 / 9.89 | 1254 / 1417 | 0.000 / 0.000 | 0.000 / 0.000 | 0.064 / 0.082 | n/a (undetected) | 2.96 / 2.96 |
| S1 | 1.86 / 1.93 | 9.26 / 9.97 | 1254 / 1417 | 0.000 / 0.000 | 0.008 / 0.009 | 0.075 / 0.079 | 0.006 / 0.007 | 2.96 / 2.96 |
| S2 | 1.86 / 1.93 | 9.28 / 9.98 | 1254 / 1417 | 0.000 / 0.000 | 0.009 / 0.010 | 0.076 / 0.102 | n/a (undetected) | 2.96 / 2.96 |
| S3 | 3.21 / 3.65 | 13.62 / 14.61 | 1254 / 1254 | 3.208 / 3.646 | 0.012 / 0.013 | 0.080 / 0.108 | 0.007 / 0.009 | 4.38 / 4.38 |
| S4 | 1.86 / 1.94 | 9.34 / 10.09 | 1254 / 1417 | 0.000 / 0.000 | 0.009 / 0.010 | 0.075 / 0.102 | n/a (undetected) | 2.96 / 2.96 |
| KP | 4.34 / 4.56 | 20.67 / 21.39 | 1256 / 1256 | 0.031 / 0.037 | 0.104 / 0.106 | 0.149 / 0.153 | 0.016 / 0.017 | 4.10 / 4.10 |

Total sender time (s) / sender storage (MB), median:

| scheme | N=1 time | N=1 storage | N=5 time | N=5 storage | N=20 time | N=20 storage | N=50 time | N=50 storage |
|---|---|---|---|---|---|---|---|---|
| S0 | 1.8 | 3.0 | 1.8 | 3.0 | 1.8 | 3.0 | 1.8 | 3.0 |
| S1 | 1.9 | 3.0 | 1.9 | 3.0 | 1.9 | 3.0 | 1.9 | 3.0 |
| S2 | 1.9 | 3.0 | 1.9 | 3.0 | 1.9 | 3.0 | 1.9 | 3.0 |
| S3 | 3.2 | 4.4 | 16.0 | 21.9 | 64.2 | 87.5 | 160.4 | 218.9 |
| S4 | 1.9 | 3.0 | 1.9 | 3.0 | 1.9 | 3.0 | 1.9 | 3.0 |
| KP | 4.4 | 11.3 | 4.5 | 27.7 | 5.0 | 89.1 | 6.0 | 211.9 |

Break-even N, KP cheaper than re-encode-per-recipient on sender time: **2**.

Where KP is worse: sender protect 2.3x plain; export size 1.38x plain; master+1 export storage 3.8x plain; open latency 0.15 s vs 0.06 s plain.

## Security properties held (OK = held)

| property | S0 | S1 | S2 | S3 | S4 | KP |
|---|---|---|---|---|---|---|
| An outsider can read codec, size, duration | NO | OK | OK | OK | NO * | OK |
| A forwarded copy plays for someone else | NO | NO | NO | NO | OK * | OK |
| Someone else on the recipient's unlocked phone | NO | NO | NO | NO | NO * | OK |
| A tampered file is refused before playing | NO | OK | NO | OK | NO * | OK |
| Leaker named after re-encoding (CRF 30) | NO | NO | NO | NO | NO * | NO |

`*` = by construction, not run. All others run live by `keyprint.compare_live` on a 30 s clip.

Charts: `perf_time_vs_n.svg`, `perf_storage_vs_n.svg` (storage = KP master + every export kept; S3 = one file per recipient).
