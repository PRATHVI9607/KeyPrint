# Attack robustness

3 seeds x 5 recipients, 60 s clip (= 120 dual half-second segments), alpha=1.7, false-accuse target 1e-06. Collusion rows: accused/top1 = any colluder; per-colluder caught = mean share of colluders accused; z = best colluder. BER = observed bits matching no culprit.

| attack | trials | top1 | accused | per-colluder caught | false acc. | mean z | BER | erased | PSNR dB | errors |
|---|---|---|---|---|---|---|---|---|---|---|
| reencode_crf23 | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.98 | 0.00 | 0.00 | 44.5 | 0 |
| reencode_crf30 | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.98 | 0.00 | 0.00 | 39.1 | 0 |
| reencode_crf35 | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.98 | 0.00 | 0.00 | 35.7 | 0 |
| reencode_crf40 | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.98 | 0.00 | 0.00 | 32.1 | 0 |
| downscale50_upscale | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.98 | 0.00 | 0.00 | 40.8 | 0 |
| crop10_resize | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.98 | 0.00 | 0.00 | 18.0 | 0 |
| crop20_resize | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.98 | 0.00 | 0.00 | 15.6 | 0 |
| noise_sigma5 | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.98 | 0.00 | 0.00 | 36.9 | 0 |
| noise_sigma10 | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.98 | 0.00 | 0.00 | 29.3 | 0 |
| gaussian_blur_s2 | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.98 | 0.00 | 0.00 | 33.2 | 0 |
| brightness_contrast | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.98 | 0.00 | 0.00 | 17.3 | 0 |
| fps_30_to_24 | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.96 | 0.00 | 0.00 | 44.6 | 0 |
| frame_drop10 | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.98 | 0.00 | 0.00 | 12.7 | 0 |
| collusion2_avg | 3 | 1.00 | 0.67 | 0.33 | 0 | 5.24 | 0.00 | 0.00 | 43.4 | 0 |
| collusion2_min | 3 | 1.00 | 0.00 | 0.00 | 0 | 4.55 | 0.00 | 0.00 | 42.2 | 0 |
| collusion2_max | 3 | 1.00 | 0.33 | 0.17 | 0 | 4.82 | 0.00 | 0.00 | 42.1 | 0 |
| collusion2_interleave | 3 | 1.00 | 0.00 | 0.00 | 0 | 4.36 | 0.00 | 0.00 | 44.0 | 0 |
| collusion3_avg | 3 | 1.00 | 0.33 | 0.11 | 0 | 3.97 | 0.00 | 0.00 | 42.9 | 0 |
| collusion3_min | 3 | 1.00 | 0.00 | 0.00 | 0 | 3.34 | 0.00 | 0.00 | 41.1 | 0 |
| collusion3_max | 3 | 1.00 | 0.00 | 0.00 | 0 | 3.06 | 0.00 | 0.00 | 41.0 | 0 |
| collusion3_interleave | 3 | 1.00 | 0.33 | 0.11 | 0 | 3.97 | 0.00 | 0.00 | 41.6 | 0 |
| collusion3_majority | 3 | 1.00 | 0.33 | 0.11 | 0 | 3.97 | 0.00 | 0.00 | 42.5 | 0 |
| removal_estimate_subtract | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.98 | 0.00 | 0.00 | 36.3 | 0 |
| removal_nlm_denoise | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.98 | 0.00 | 0.00 | 34.9 | 0 |
