# Attack robustness

5 seeds x 5 recipients, 20 s clip (= 20 dual segments), alpha=1.5, false-accuse target 1e-06. Collusion rows: culprit = any colluder; z = best colluder. BER = observed bits matching no culprit.

| attack | trials | top1 | accused | false acc. | mean z | BER | erased | PSNR dB | errors |
|---|---|---|---|---|---|---|---|---|---|
| reencode_crf23 | 5 | 1.00 | 0.00 | 0 | 4.47 | 0.00 | 0.00 | 44.1 | 0 |
| reencode_crf30 | 5 | 1.00 | 0.00 | 0 | 4.47 | 0.00 | 0.00 | 38.6 | 0 |
| reencode_crf35 | 5 | 1.00 | 0.00 | 0 | 4.47 | 0.00 | 0.00 | 35.0 | 0 |
| reencode_crf40 | 5 | 1.00 | 0.00 | 0 | 4.47 | 0.00 | 0.00 | 31.3 | 0 |
| downscale50_upscale | 5 | 1.00 | 0.00 | 0 | 4.47 | 0.00 | 0.00 | 40.9 | 0 |
| crop10_resize | 5 | 0.80 | 0.00 | 0 | 1.74 | 0.29 | 0.16 | 18.5 | 0 |
| crop20_resize | 5 | 0.40 | 0.00 | 0 | 0.46 | 0.44 | 0.17 | 16.2 | 0 |
| noise_sigma5 | 5 | 1.00 | 0.00 | 0 | 4.47 | 0.00 | 0.00 | 37.9 | 0 |
| noise_sigma10 | 5 | 1.00 | 0.00 | 0 | 4.47 | 0.00 | 0.00 | 29.5 | 0 |
| gaussian_blur_s2 | 5 | 1.00 | 0.00 | 0 | 4.47 | 0.00 | 0.00 | 33.6 | 0 |
| brightness_contrast | 5 | 1.00 | 0.00 | 0 | 4.47 | 0.00 | 0.00 | 17.3 | 0 |
| fps_30_to_24 | 5 | 1.00 | 0.00 | 0 | 4.47 | 0.00 | 0.00 | 31.0 | 0 |
| frame_drop10 | 5 | 1.00 | 0.00 | 0 | 1.91 | 0.25 | 0.25 | 13.7 | 0 |
| collusion2_avg | 5 | 1.00 | 0.00 | 0 | 3.41 | 0.00 | 0.31 | 43.4 | 0 |
| collusion2_min | 5 | 1.00 | 0.00 | 0 | 3.55 | 0.00 | 0.33 | 42.6 | 0 |
| collusion2_max | 5 | 1.00 | 0.00 | 0 | 3.58 | 0.00 | 0.32 | 42.5 | 0 |
| collusion2_interleave | 5 | 1.00 | 0.00 | 0 | 3.81 | 0.00 | 0.27 | 42.8 | 0 |
| collusion3_avg | 5 | 1.00 | 0.00 | 0 | 3.40 | 0.00 | 0.00 | 42.8 | 0 |
| collusion3_min | 5 | 1.00 | 0.00 | 0 | 2.51 | 0.00 | 0.17 | 41.5 | 0 |
| collusion3_max | 5 | 1.00 | 0.00 | 0 | 2.74 | 0.00 | 0.25 | 41.3 | 0 |
| collusion3_interleave | 5 | 1.00 | 0.00 | 0 | 3.40 | 0.00 | 0.00 | 42.1 | 0 |
| collusion3_majority | 5 | 1.00 | 0.00 | 0 | 3.40 | 0.00 | 0.00 | 42.6 | 0 |
| removal_estimate_subtract | 5 | 1.00 | 0.00 | 0 | 4.47 | 0.00 | 0.00 | 38.8 | 0 |
| removal_nlm_denoise | 5 | 1.00 | 0.00 | 0 | 4.47 | 0.00 | 0.00 | 34.9 | 0 |
