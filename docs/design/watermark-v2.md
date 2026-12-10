# Watermark v2 design (from Opus review, 2026-12-11)

## Problems in v1
- `pattern()` is one static smooth field, same in all 30 frames, applied as ±α·pat. A static layer can be separated from moving content (temporal median, pans) and subtracted.
- Default code `cutoff=0.5` gives uniform random codewords. Three colluders voting with the minority drive the average colluder's expected score to exactly 0, so c=3 fails at any length.

## Embed (per dual segment; A and B differ only in sign)
```
embed_seg(Y[T,h,w], s, key, α=1.7, cell=h//15, K=10):
  grids = rng(key).standard_normal((T//K+2, h//cell, w//cell))
  P_t   = time-linear interpolation of cubic-resized grids, unit rms
  Pa_0 = P_0;  Pa_t = unitrms(0.75*remap(Pa_{t-1}, DIS_flow(Y_{t-1},Y_t)) + 0.25*P_t)
  m_t = clip(blur(|Y-blur(Y,2)|,8)/4, .6,1.6) * clip(Ylp/64,.3,1) * (20<Ylp<235);  m_t /= rms(m_t)
  return clip(rint(Y + s*α*m_t*Pa_t))      # s=+1 -> A, s=-1 -> B
```
The detector never regenerates the pattern: it uses the decoded difference D=A-B, so the mark may depend on content/motion freely.

## Detect (per dual segment i; non-blind, sender keeps A and B)
```
M=(A+B)/2, D=A-B   (decoded refs, so codec effects match)
register: ORB(2000)+estimateAffinePartial2D(RANSAC) on ~10 frames vs M, median params,
          refine findTransformECC; warp leak to master coords; valid mask V (eroded 8px)
time:     global offset from _align, then per-segment ±2-frame thumbnail search
Bf(x) = INTER_AREA downsample of GaussianBlur(x, σ=cell/3) to 1/8 res
per frame: l=Bf(L_t)-Bf(M_t); d=Bf(D_t); v=Bf(V)>.99
           fit l ≈ g*Bf(M_t)+o on v and remove from l and d   (brightness/contrast)
u_i  = Σ<l,d>_v / Σ<d,d>_v      # ≈+½ A, ≈-½ B, ≈0 averaged/erased
decoys d_k = (-1)^k * roll(d, offset_k), k=0..7 -> σ_i² = mean(u_k²), floored at .5*median over segments
LLR_i = u_i/σ_i²  (A positive)
ŷ_i = 0 if registration fails or |u_i|>2, else tanh(clip(-LLR_i,±10)/2)   # bit 1 = B
```

## Soft Tardos (Škorić symmetric) with exact Chernoff threshold
```
S_j = Σ_i ŷ_i·ĝ(x_ji,p_i);  ĝ(1)=√((1-p)/p), ĝ(0)=-√(p/(1-p))
ψ(λ) = Σ_i log(p_i e^{λŷ_i ĝ1} + (1-p_i) e^{-λŷ_i ĝ0})
accuse j iff min_{λ∈(0,50]} [ψ(λ) - λS_j] ≤ -log(N/ε)
```
Innocent codewords are independent of ŷ, so the false-positive bound holds even if LLR calibration is wrong.

## Code bias
Use Nuida p ∈ {0.2113, 0.7887} (resists c=3). Estimated segments needed (N=100, ε=1e-6, computed not measured): uniform c=2 147–175, c=3 impossible; Nuida c=2 221–280, c=3 497–585.

## Parameters
1. α=1.7 luma rms (~44 dB mark PSNR). Raise to 2.5 if CRF40+20% crop gives d'<2.
2. cell=h/15, K=10, flow blend 0.75.
3. Bias Nuida as above.
Optional: 0.5 s GOPs double marked segments per minute.
