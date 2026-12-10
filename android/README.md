# KeyPrint Android

Build: `JAVA_HOME=<jdk17> ANDROID_HOME=<sdk> ./gradlew :core:test :app:assembleDebug`
Regenerate vectors (Python reference sender primitives): `uv run python tools/make_vectors.py` from the repo root.

## Built and verified
- `:core` (pure JVM): KPF1 parse with bounds, header + capsule signature checks (domain separated), capsule open
  (ECDH P-256 + HKDF + AES-GCM), STREAM container decrypt (truncation/reorder/splice detected), Merkle root, segment
  unwrap. All failures are `GateError`.
- `:core` tests: Python-made `valid.kpf` opens byte-identical; 11 tampered files, wrong receiver key, wrong number,
  expiry and 300 random corruptions are all rejected with the expected gate.

## Built, not run on a device
- `:app` compiles to a debug APK. Not executed anywhere (no emulator/device test).
- `DeviceKey`: Keystore EC P-256 (StrongBox, falling back to TEE), user auth required, strong biometric only,
  invalidated on new enrolment. ECDH runs in the Keystore, so the face/biometric gate cannot be skipped by patching the app.
- `PlayerActivity`: FLAG_SECURE, Media3 ExoPlayer over `ByteArrayDataSource` (no plaintext on disk).

## Gaps
- Key auth uses a 10 s biometric window, not per-use (timeout 0): `BiometricPrompt.CryptoObject` has no KeyAgreement
  variant, and the open needs two ECDH calls. A rooted attacker inside the window could use the key.
- Needs Android 12+ (API 31, `PURPOSE_AGREE_KEY`) although minSdk is 28.
- The Python format yields a raw H.264 Annex-B stream; ExoPlayer cannot sniff that. A muxer (or sender-side fMP4) is missing.
- Pinning/enrolment UI is a bare text field; no short-code exchange, no face enrolment (key gate replaces it).
- Whole file read into memory (256 MB cap); not streamed.
