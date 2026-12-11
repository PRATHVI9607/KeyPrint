# Attack robustness

3 seeds x 5 recipients, 60 s clip (= 120 dual half-second segments), alpha=1.7, false-accuse target 1e-06. Collusion rows: accused/top1 = any colluder; per-colluder caught = mean share of colluders accused; z = best colluder. BER = observed bits matching no culprit.

| attack | trials | top1 | accused | per-colluder caught | false acc. | mean z | BER | erased | PSNR dB | errors |
|---|---|---|---|---|---|---|---|---|---|---|
| hflip_mirror | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.68 | 0.00 | 0.00 | 14.6 | 0 |
| rotate5 | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.68 | 0.00 | 0.00 | 17.4 | 0 |
| crop40_crf40 | 3 | 1.00 | 1.00 | 1.00 | 0 | 7.55 | 0.01 | 0.23 | 14.1 | 0 |
| scale160x90_crf40 | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.68 | 0.00 | 0.00 | 29.7 | 0 |
| noise40_blur4_crf40 | 3 | 1.00 | 1.00 | 1.00 | 0 | 8.68 | 0.00 | 0.00 | 27.4 | 0 |
