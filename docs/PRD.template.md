# KeyPrint: Product Requirements Document

**Sender-side secure video sharing with embedded recipient identity**
Samsung PRISM worklet, "Secure Encryption System with Embedded Identity for Tamper-Resistant Content"

| | |
|---|---|
| Owner | Rakshak S (sender side: capture, encoding, encryption, sharing, leak tracing) |
| Teammate | Receiver side: player, face check, SIM reader |
| Version | 1.0, 10 December 2026 |
| Status | Linux reference implementation built and tested. Android app not built. |
| Companion files | `keyprint/` (code), `tests/`, `bench/`, `docs/mmd/` (diagram sources) |

---

## 0. Read this first

### 0.1 What exists today

| Item | State |
|---|---|
| Encoder with closed 1-second GOPs, two variants per chosen segment | Built, tested (Linux, x264) |
| Segment scheduler (which segments get two variants) | Built as a **heuristic**; learned model not built |
| Watermark (one bit per segment) | Built as a **classical spread-spectrum stand-in**; learned mark not built |
| Whole-container authenticated encryption, signed header, Merkle root | Built, tested |
| Per-recipient capsules bound to a hardware key and a phone number | Built, tested (hardware key is a **software emulation** on Linux) |
| Face gate | Built with **real face models** (OpenCV YuNet detector + SFace embedding) on camera or photos, in `face_real.py` and the demo app; basic two-pose liveness (not certified). Simulated vectors kept for unattended tests. |
| Per-recipient export, leak tracing with accusation threshold | Built, tested |
| Live comparison against current methods (plain MP4, one-key file, CENC-style, re-encode per recipient) | Built: `keyprint/compare_live.py`, every cell measured by running the attack |
| Visual demo app | Built: `app.py` (Streamlit), runs the reference code live |
| Android app, StrongBox keys, MediaCodec, fMP4 muxer, LiteRT models | **Not built.** Specified in sections 4 to 10 and 14. |
| Timings on a phone | **Not measured.** All timings below are from a 2-core Linux machine. |

### 0.2 What this PRD claims, and what it does not

**Claim.** KeyPrint adapts per-segment variant tracing to phone-captured video. Everything runs on the sender's phone with no server, keys are bound to the recipient's hardware and phone number, a face check gates playback, the whole file is encrypted, and a scheduler decides which seconds are stored in two variants. Costs are measured.

**Not claimed.**
- The principle is not new. Per-segment variants encrypted under different keys, with each device able to open one variant per segment, is the AACS sequence-key idea from the Blu-ray era (reference [1]). Joint fingerprinting and decryption, content individualisation and server-side A/B watermarking are also prior art (section 3).
- Nobody has searched every patent and paper. Four web searches and the references below are the extent of the prior-art check. A real patent search is a pending task (section 15).
- "No weaknesses" is not claimed. Section 8.4 lists the weaknesses that remain, with the evidence for each.

---

## 1. Mentor requirements and how the design answers them

| # | Requirement from mentors | Decision | Where |
|---|---|---|---|
| 1 | No live feed needed | Recorded files only. Segments are sealed after capture. | 4 |
| 2 | Target mobile; Linux acceptable; support Android | Android is the product. The Linux reference is the executable specification and the demo. | 10, 14 |
| 3 | Face ID is the top layer | Receiver gate R4 after the capsule opens and before any content key is used. On Android the receiver's key is created so that using it needs a fresh strong biometric (see 8.2). | 7.3, 8 |
| 4 | Contact is necessary, top layer | The sender picks a contact. The phone number is mixed into the capsule's key, so a capsule opens only on that number's device. | 5, 6 |
| 5 | A to B to C to D, single share at a time is fine | Each share produces its own file holding only that recipient's variants. Nothing is shared with everyone at once. | 6.3 |
| 6 | Encrypting the entire container is mandatory | The whole body (manifest, structure, every segment) sits inside one chunked authenticated envelope. Only a short signed header and the capsule table stay readable. | 6 |
| 7 | Face ID can be put into any frame; check at the first frame | The check runs on the first frame at open. The face reference stays on the recipient's phone. **No face image is put inside the video.** | 7.3, 8 |
| 8 | Design an architecture | Section 4 | 4 |
| 9 | Ensure the container is not vulnerable | Tamper, truncation, reorder, downgrade, swap and forgery tests | 8, 12 |
| 10 | Comparison with prior art | Qualitative table and measured benchmark | 3, 11 |
| 11 | Demo for the module | Six-minute script, runs offline | 13 |
| 12 | Novelty | Honest claim in 0.2 | 0 |

The original brief also asks for a training and inference pipeline, a model review and datasets (Milestone 1). Those are in section 9.

---

## 2. Goals, non-goals, success measures

### 2.1 Goals

1. A recipient who is not the intended person on the intended phone cannot play the video.
2. The shared file is opaque: no codec, duration, resolution or box structure is readable.
3. A tampered, truncated, reordered or downgraded file is refused before any frame is produced.
4. If a recipient leaks a copy, the sender can name the recipient with a stated, measured error rate.
5. The sender needs no server and no network at capture or share time.
6. Adding a recipient later costs well under a second and needs no new encode.

### 2.2 Non-goals

- Live streaming.
- Stopping someone from filming the screen with another camera (the "analog hole"). The design can only try to trace such a copy.
- Revoking a copy that has already been delivered and opened.
- Protecting a video whose sender phone is compromised.
- Replacing the teammate's receiver. This PRD defines only the gates the sender relies on.

### 2.3 Success measures

| Measure | Target | Measured so far |
|---|---|---|
| Sender time, 60 s clip, balanced profile | at most 2.5 times a plain encode | {{m:balanced.x_encode_time}} times (Linux) |
| Transfer size, balanced profile | at most 1.5 times a plain encode | {{m:balanced.x_size_recipient}} times |
| Export time per added recipient | under 1 s | {{m:balanced.add_recipient_s}} s |
| Quality loss versus a plain encode | under 3 dB PSNR | {{m:balanced.psnr_loss}} dB |
| Leaker ranked first after re-encode (CRF 30), balanced | 100% | {{m:balanced.rank1_all}} |
| Innocent users accused | 0 | {{m:all.wrong}} |
| Phone timings | to be set after the first phone build | not measured |

The targets are my own working goals, not mentor requirements. The sender-time goal is narrowly missed on Linux (balanced profile). The marks and attacks are mild and the clip is synthetic, so the tracing numbers are a best case for the stand-in mark, not a field result.

---

## 3. Prior art and comparison

### 3.1 What already exists

| Prior work | What it does | What it lacks for this brief | Ref |
|---|---|---|---|
| AACS sequence keys (Blu-ray) | Each segment has several watermarked variants under different keys. Each player can open one variant per segment. | Disc players, not phones. Keys from a licensing authority, no capture-time creation, no face or contact gate. | [1] [2] |
| Content individualisation and variant selection patents (Sony, Cisco/NDS, others) | Server or device selects a watermark variant per section. | Patent text only; not a phone pipeline with hardware-bound capsules. Numbers: US 7,630,497; US 10,177,912; US 10,771,248; US 10,511,885; US 10,638,173. | patents |
| Joint fingerprint embedding and decryption (Lian et al. 2007) and Fingercasting | The receiver's decryption itself leaves a fingerprint. | Broadcast or streaming setting, no recipient hardware or identity gates. | [3] [4] |
| Server-side A/B watermarking in streaming services | The origin or CDN picks variant A or B per viewer request. | Needs a server and per-viewer delivery. | [5] |
| Biometric-keyed content encryption (Uludag and Jain; 2024 face biocryptosystem) | The key or access is tied to a biometric. | No leak tracing, no variant scheme, template handling differs. | [6] [7] |
| Fuzzy commitment | Binds a secret to a noisy biometric without storing it. | A building block, not a video system. Studied as a research option only. | [8] |
| Tardos codes | Collusion-resistant code words for tracing. | Needs a carrier (the mark) and a distribution scheme. | [9] [10] |

### 3.2 What KeyPrint combines

| Property | AACS | Server A/B | Biometric-key file encryption | CENC / DRM licence | **KeyPrint** |
|---|---|---|---|---|---|
| Runs on the capturing phone, no server | no | no | yes | no | **yes** |
| Per-recipient leak tracing | yes | yes | no | no | **yes** |
| Keys sealed to recipient hardware | player keys | no | no | licence server | **yes** |
| Phone-number binding | no | no | no | no | **yes** |
| Face gate | no | no | yes | no | **yes** |
| Whole container encrypted | no | no | yes | no (boxes readable) | **yes** |
| Recipient cannot see which segments are dual | n/a | yes | n/a | n/a | **yes** |
| Added recipient needs a new encode | no | yes | no | no | **no** |

The cells are my reading of abstracts and patent summaries, not a full review of each system. Every row is a combination of known parts. The row that is least covered by what I found is the first: capture-time, serverless, on the phone.

### 3.3 Measured comparison on one clip

{{table:comparison}}

---

## 4. Architecture

{{mmd:arch}}

### 4.1 Modules

| ID | Module | Responsibility | Reference file (Linux) | Android implementation |
|---|---|---|---|---|
| M1 | Encoder | Closed 1-second GOPs, no B-frames, no scene cut, repeated parameter sets, two sessions (variant 0, variant 1) | `video.py` `Encoder` | MediaCodec async mode, I-frame interval 1 s, B-frames 0 |
| M2 | KP-Place | Choose which segments get two variants | `scheduler.py` | LiteRT model (heuristic until trained) |
| M3 | KP-Mark | Embed one bit as variant A or B | `video.py` `embed`, `pattern` | LiteRT INT8 student model |
| M4 | Identity | Contact record, recipient public key, short-code check | `sender.py` `add_contact` | Keystore public key import, ContactsContract picker |
| M5 | Capsule builder | Seal recipient key and flags to the recipient's hardware key and number | `crypto.py` `capsule_seal` | Tink HPKE or equivalent, reviewed |
| M6 | Container sealer | Seal segments, whole-body envelope, Merkle root, signature | `container.py`, `crypto.py` | Tink streaming AEAD, Keystore signing key |
| M7 | Share manager | Export one file per recipient, keep the ledger | `sender.py` `share` | Room database, encrypted at rest |
| M8 | Tracer | Read marks from a leaked clip, score recipients | `sender.py` `trace`, `tardos.py` | Optional on phone; can run on a PC |
| R1 to R6 | Receiver gates | Defined in 7.3 | `receiver.py` | Teammate's module |

### 4.2 Master file and recipient files

The sender keeps one **master** container with both variants of every dual segment. A share exports a **recipient file** that holds one variant per segment, re-sealed under a fresh key for that recipient. The master never leaves the sender's phone. This is why the recipient cannot see which segments were dual and never receives the other variant.

---

## 5. Keys

{{mmd:keys}}

| Key | Made from | Lives | Purpose |
|---|---|---|---|
| MS | 256 random bits per video | Sender only, wrapped by a Keystore key | Root for everything on the sender side |
| Container key | HKDF of MS | Derived when needed | Seals the master body |
| Segment key K(i,v) | HKDF of MS, video id, segment, variant | Derived when needed | Seals variant v of segment i in the master |
| Mark seed | HKDF of MS, video id, segment | Derived when needed | Makes the mark pattern; only the sender can regenerate it |
| Recipient key CK_r | 256 random bits per export | In the recipient's capsule | Seals that recipient's body; segment keys are HKDF of CK_r |
| Hardware key pair | Generated inside the phone's secure hardware | Sender and each recipient | Capsule key agreement and signatures. The private half cannot be exported. |
| Lookup tag | HKDF of the static shared secret | In the capsule table | Lets a device find its capsule without revealing who it is for |
| Contact binding | HKDF of the static shared secret and the phone number | Not stored | Mixed into the capsule's wrap key |

The reference derives with HKDF-SHA-256 and seals with AES-GCM. Reference code is for specification and testing. The phone build should use a maintained library (see 10).

---

## 6. Data formats

{{mmd:layout}}

### 6.1 Header (plaintext, signed)

| Field | Content |
|---|---|
| magic, v | "KPF1", format version |
| video_id | 16 random bytes, same for master and every export |
| copy_id | 8 random bytes, different for every export |
| sender_sign_pub, sender_dh_pub | Sender public keys, pinned by recipients at enrolment |
| merkle_root | RFC 6962 style root over the segment blobs |
| chunk, body_len | Envelope chunk size and length |
| sig | ECDSA P-256 over all other header fields |

What an outsider can learn: it is a KeyPrint file, the sender's public keys, a rough length (from `body_len`), and the number of capsules (one for a recipient file). Nothing about codec, resolution, duration or structure.

### 6.2 Body (encrypted)

One chunked authenticated envelope (STREAM construction with a final-chunk flag in the nonce). Inside: a manifest, then segment blobs. A recipient file's manifest holds only frame size, rate, segment count and blob sizes. The master's manifest also lists the dual set and variant labels.

### 6.3 Capsule

`tag (16) | sender signature (64) | blob`. The blob is an ephemeral key, a nonce and padded ciphertext. Plaintext: recipient key CK_r, face-required flag, expiry time. The padding is to a fixed size so the capsule does not reveal its contents.

---

## 7. Flows

### 7.1 Protect (at capture)

{{mmd:protect}}

### 7.2 Enrol and share

{{mmd:enrol}}

### 7.3 Open (receiver gates, in this order)

{{mmd:open}}

The order matters. The face check comes before the container key is used, and the container is authenticated before any segment is decrypted.

### 7.4 Trace (after a leak)

{{mmd:trace}}

Alignment uses thumbnails, so it does not depend on the mark. Segments whose correlation is too weak are skipped, not guessed.

---

## 8. Security design

### 8.1 Layers

| Layer | Control | Stops | State |
|---|---|---|---|
| File | Whole-body authenticated encryption; signed header; Merkle root; final-chunk flag | Reading, editing, truncating, reordering, downgrading | Tested |
| Capsule | Sealed to the recipient's hardware public key; phone number mixed into the key; sender signature on tag and blob | Forwarding the file, capsule swapping, forged capsules | Tested (key is emulated on Linux) |
| Enrolment | Six-digit code compared aloud or in person | Key swapped on the way (man in the middle) | Tested |
| Gate | Face match and liveness on the first frame | A borrowed phone, a photo | Tested with simulated face; lockout after repeated failures is planned |
| Playback | FLAG_SECURE; keys held in memory only; wiped after use | Screenshots and on-device screen recording | Planned (Android) |
| Deterrence | Per-recipient A/B pattern, signed ledger | A recipient leaking the decrypted video | Tested with the stand-in mark |

### 8.2 How the face gate is made strong on Android

The face check is software in the reference. On Android the plan is stronger and has three parts.

1. The recipient's capsule key is created in the Keystore so that **using it requires a recent strong biometric** (a short validity window). If the phone's face unlock is certified as strong, the secure hardware itself refuses the key agreement until the face is verified. Whether a given phone's face unlock counts as strong must be checked per model; the Samsung developer thread in reference [11] is the starting point.
2. On phones whose face unlock is only "weak", the app uses fingerprint or device credential for the hardware gate and an on-device face model (for example EdgeFace through LiteRT) as an extra software check.
3. The face template never leaves the recipient's phone and is never put in the video.

This design point is not yet tested on a real device.

### 8.3 Attack paths

{{mmd:attack}}

### 8.4 Residual weaknesses

These are the weaknesses I know. None is hidden. "Evidence" says what supports the statement.

| # | Weakness | Evidence | Mitigation or plan |
|---|---|---|---|
| W1 | **Filming the screen** with another camera defeats on-device blocking. | By design; not tested. | Tracing only. Measure mark survival on screen recapture. |
| W2 | **The classical mark can be removed** by a recipient who estimates it and subtracts it, at a quality cost. | Toy test: strong subtraction flipped 31 to 32 of 32 segments at about 28 dB PSNR. | Learned, keyed mark; per-frame variation; still open research. |
| W3 | **Collusion**: two recipients combining copies. | Averaging two copies: both colluders were the top two in 4, 2 and 4 of 4 trials at 24, 39 and 60 dual segments (noisy: 4 trials each); both were formally named in 2 of 4 trials at 60 segments and in none at 24 or 39. Formal accusation of a colluder needs about 190 to 300 segments (table 11.3). | Longer clips, or accept ranking-only evidence for short clips. |
| W4 | **Short clips cannot give strict-confidence accusation.** | 24 dual segments cannot reach the threshold; about 28 to 78 are needed (table 11.3). | Use the strict profile or longer videos; report ranking with a stated confidence. |
| W5 | **A rooted or hooked phone** can read keys and frames during playback. | By design. | Cannot be prevented; the copy stays traceable. |
| W6 | **Weak face unlock** on some phones. | Per-model. | Fallback in 8.2. |
| W7 | **Phone numbers are not secret.** Knowing a number does not open a capsule (the hardware key is still needed), but the binding alone is weak. | By construction. | Number binding is a second factor, not the main one. |
| W8 | **No revocation** after delivery. Expiry is enforced by the app only. | By design. | Share short-lived; tell users. |
| W9 | **Sender compromise** exposes MS for that video and the ledger. | By design. | Keystore wrapping; short retention of masters. |
| W10 | **Master storage** is 1.8 to 2.8 times the plain file on the sender phone. | Table 11.1. | Keep masters only while recipients may still be added. |
| W11 | **Alignment** handles a constant frame offset, same size and rate. Heavy crops, rotations and variable-rate edits are not handled. | Reference code limit; toy tests with crop and rescale were not rerun in the final pipeline. | Add a resynchronisation signal. |
| W12 | **Splice compatibility on hardware decoders** (joining GOPs from two encodes) is not tested; software ffmpeg decodes bit-exactly. | Test `test_splice_is_bit_exact`. | Test on three phones; rewrite slice IDs if needed. |
| W13 | **Unaudited crypto composition** in the reference. | Not reviewed. | Use Tink or platform primitives; external review before release. |
| W14 | **Linux "hardware" key is a file.** | `SoftKeystore`. | TPM 2.0 where available; label demos as emulation. |
| W15 | **Face data law** (consent, retention) applies in some regions. | Not assessed. | Template stays on-device; get a review before release. |
| W16 | **Heuristic scheduler and mark** are stand-ins. | Section 0.1. | Section 9. |

---

## 9. Learned components: training and inference pipeline

This is the Milestone 1 pipeline for the two models. The Linux reference uses heuristics in their place and the interfaces will not change.

{{mmd:learn}}

### 9.1 Model review

| Model | Role | Why | Source |
|---|---|---|---|
| Video Seal (Meta) | Teacher for the mark | Open video watermarking with strong robustness reported on a server GPU | [12] |
| Student mark network | One bit per segment on the phone | Must run at capture rate on a phone with INT8; to be distilled | to build |
| EdgeFace | Optional on-device face model | Designed for edge devices | [13] |
| Segment robustness predictor | Scheduler | Predicts how well a mark will survive attacks in a segment, from cheap features | to build |

### 9.2 Datasets (candidates; check licences first)

| Use | Candidates |
|---|---|
| Mark and scheduler training clips | DAVIS 2017, Vimeo-90K, UCF101 |
| Attack suite | Generated: H.264 and H.265 at CRF 23 to 36, resize, crop, brightness and contrast, noise, screen recapture |
| Face verification check | LFW for a sanity check; real enrolment is on-device and not a dataset |

### 9.3 Scheduler label

For each 1-second segment: embed the student mark, apply the attack suite, record the bit accuracy. The label is the lowest accuracy over the suite. The model predicts it from fast features (detail, motion, brightness range, block statistics). On the phone it picks the segments predicted to carry the mark most reliably.

### 9.4 Evaluation

Bit accuracy and PSNR per attack; end-to-end tracing accuracy at the section 11 settings; model size, latency and energy on three phones.

---

## 10. Technology stack

| Area | Android (product) | Linux (reference and demo) |
|---|---|---|
| Language | Kotlin, with C++ for the muxer and hot loops if needed | Python 3 |
| Encoding | MediaCodec: I-frame interval 1 s, B-frames off, repeat headers where supported (verify per API level) | FFmpeg and x264 |
| Muxing | Custom fragmented-MP4 writer, one fragment per segment | ffmpeg copy-mux for playback only |
| Hardware keys | Android Keystore, EC P-256, key agreement purpose (API 31 and up), StrongBox where present, attestation, user-authentication-bound keys | `SoftKeystore` (emulation) |
| Symmetric crypto | AES-GCM through Tink; Tink streaming AEAD for the envelope | `cryptography` package |
| Capsule | HPKE through Tink (verify the Tink version in use) | HPKE-style ECDH + HKDF + AES-GCM; not validated against RFC 9180 vectors |
| Biometrics | BiometricPrompt with strong authenticators; optional EdgeFace on LiteRT | Simulated embeddings |
| Models | LiteRT, INT8, GPU or NNAPI delegate | NumPy and OpenCV stand-ins |
| Contacts and number | ContactsContract picker; verified number from the teammate's SIM module | Typed number |
| Playback | Media3 ExoPlayer with a custom decrypting data source; FLAG_SECURE | ffmpeg decode to file (demo only) |
| Storage | Room (encrypted), ledger and master files in app-private storage | JSON files |
| CI | Gradle build and instrumented tests on real devices | pytest, GitHub Actions |

Library versions and API levels above are the plan and must be confirmed against the phones used.

---

## 11. Measured results (Linux, 2 cores, software x264; not phone numbers)

Clip: 60 s, 640 x 360, 30 fps, synthetic from sample photos. Plain encode: CRF 23, veryfast. Mark strength 1.5 luma levels. Eight recipients. Attacks: re-encode at CRF 30, half-size then back up, brightness and contrast plus noise then CRF 30.

{{table:timings}}

{{table:tracing}}

{{table:montecarlo}}

### 11.4 How to read this

- Sender time is dominated by the two encoder sessions. The second session encodes cheap filler frames outside the dual set.
- Recipient files carry one variant per segment, so the transfer size is far below the master.
- Each cell is only 4 trials, and the collusion rows are noisy; do not read a trend into them.
- The attacks are mild and the clip is synthetic, so every real leaker's bits were recovered almost perfectly. Harder attacks (screen recapture, strong removal) are not in this table.
- Tracing never accused an innocent person in any run, including when the leaker was not on the list.
- Whether the leaker is **named** (z above the threshold) depends on how many dual segments exist. Ranking first is easier than naming with 1 in a million false-accusation confidence.

---

## 12. Test plan

### 12.1 Layers

| Layer | What | Where |
|---|---|---|
| Unit | Streaming AEAD (sizes, truncation, reorder, tamper, wrong data), capsule binding and padding, signatures, short code, Merkle root, key separation | `tests/test_keyprint.py`, `tests/test_security.py` |
| Adversarial | 60 random bit flips never change the output; capsule swap; header edits; forged sender; cross-video capsule; expiry; face before decrypt; number binding; truncation | `tests/test_security.py` |
| Property and statistics | Tardos scores are standardised; accusation rates at 39 and 60 segments; pinned finding that the textbook bias needs far more segments | `tests/test_security.py`, `bench/montecarlo.py` |
| Integration | Protect, share, open, tamper, leak, trace on a short clip | `tests/test_keyprint.py` |
| End to end | The six-minute demo | `keyprint/demo.py` |
| Benchmark | Comparison and tracing table | `bench/compare.py` |
| Cross-language | Python-built files must open on Android and the reverse, using fixed test vectors | To build with the Android port |
| Device | Hardware key behaviour, biometric-bound key, splice on hardware decoders, thermal and battery on three phones | To build |
| Review | External crypto review; penetration checklist | Before release |

### 12.2 Counts

{{tests}}

### 12.3 Run

```bash
cd keyprint
pip install cryptography numpy opencv-python scipy scikit-image pytest   # ffmpeg with libx264 required
PYTHONPATH=. python3 -m pytest -q tests          # about 20 s
PYTHONPATH=. python3 -m keyprint.demo demo_out   # about 40 s
PYTHONPATH=. python3 bench/montecarlo.py         # about 1 min
PYTHONPATH=. python3 -m bench.compare bench_out light,balanced,strict   # about 25 min
```

---

## 13. Demo script (six minutes)

1. **Protect** a 60-second clip. Show the sender timing line and that `ffprobe` cannot read the file.
2. **Enrol** Ravi and Meera. Show the six-digit code check, and the swapped-key attempt being refused.
3. **Share with Ravi only.** Show the recipient file size against the master. Ravi opens it; show the gates passing in order.
4. **Things that must fail**, shown live: forwarded file, wrong face, wrong phone number, photo instead of face, one flipped bit, cut-off body.
5. **Share with Meera.** A different file with a different A/B pattern; Ravi's still opens.
6. **Leak.** Re-encode Ravi's copy at CRF 30, run the tracer, show Ravi's score against Meera's and the accusation line.

Say out loud: the key is a software emulation on Linux; the face is simulated; the mark is a stand-in.

---

## 14. Build process

### 14.1 Plan

{{mmd:gantt}}

### 14.2 Phases and exit criteria

| Phase | Work | Exit criterion |
|---|---|---|
| 0 | Repo, decisions, licences, threat model sign-off | Mentors agree sections 1, 8 and 9 |
| 1 | Linux reference, tests, benchmark | **Done**; all tests pass; benchmark reproduced from a clean checkout |
| 2 | Datasets, attack suite, baselines; train student mark and scheduler | Bit accuracy and PSNR meet the section 2.3 targets on held-out clips |
| 3 | Android capture and MediaCodec with closed GOPs; fMP4 writer; Keystore keys | A 60 s capture produces segments that decode when spliced, on three phones |
| 4 | Port capsule and container; cross-language vectors | Python and Android files open on each other's receivers |
| 5 | Integrate with the teammate's receiver; biometric-bound key; contact flow | All section 13 failure cases refused on a phone |
| 6 | Hardening, phone timings, penetration checklist, report, demo | Residual-weakness table updated with phone evidence; mentor review passed |

### 14.3 Repository layout

```
keyprint/
  keyprint/        crypto.py container.py video.py scheduler.py tardos.py
                   sender.py receiver.py face.py demo.py
  tests/           test_keyprint.py test_security.py
  bench/           compare.py montecarlo.py
  docs/            PRD.md  mmd/*.mmd
  android/         (to create) app, sender, receiver-gates, vectors
  models/          (to create) training code, exported LiteRT files
```

### 14.4 Working rules

- Every change keeps `pytest` green.
- Any new claim in this PRD names the test, benchmark or reference that supports it.
- Crypto code on the phone uses a maintained library. The Python reference is the specification and the test-vector generator.
- Timings are reported with the machine they were measured on.

---

## 15. Risks and open questions

| # | Question or risk | Plan |
|---|---|---|
| Q1 | Prior-art coverage is thin | Patent search on Google Patents for "sequence keys", "content individualization", "forensic watermarking" with "smartphone"; read the cited papers in full |
| Q2 | Will hardware decoders accept spliced GOPs from two encodes? | Test on three phones in phase 3; rewrite slice IDs in the muxer if needed |
| Q3 | Can a distilled mark meet quality and robustness at phone speed? | Phase 2 gate; fall back to a stronger classical mark if not |
| Q4 | Does the mark survive filming a screen? | Add screen-recapture to the attack suite |
| Q5 | Which phones count face unlock as strong? | Check target models; implement the fallback in 8.2 |
| Q6 | How long must clips be for naming at 1-in-a-million confidence? | Use table 11.3; decide a product rule (for example "ranking only under 60 dual segments") |
| Q7 | What does the receiver need from the sender beyond the capsule? | Agree the interface with the teammate |
| Q8 | Legal handling of face data | Review before release |

Questions to put to the mentors: whether ranking evidence is acceptable for short clips; whether a single per-recipient file is acceptable instead of one file for everyone; which phones are the test targets.

---

## 16. References

I read most of these as excerpts or abstracts, not in full. Items marked (canonical) are standard documents I did not open in this session.

1. Traitor tracing for prerecorded and recordable media (AACS-style variants and keys), ACM DRM workshop. `https://dl.acm.org/doi/pdf/10.1145/1029146.1029160`
2. Jin and Lotspiech, sequence-key tracing, IFIP CMS 2005. `https://dl.ifip.org/index.html/db/conf/cms/cms2005/JinL05.pdf`
3. Lian et al., Joint Fingerprint Embedding and Decryption for Video Distribution, ICME 2007. `https://projet.liris.cnrs.fr/imagine/pub/proceedings/ICME-2007/pdfs/0001523.pdf`
4. Fingerprint multicast in secure video streaming. `https://typeset.io/pdf/fingerprint-multicast-in-secure-video-streaming-3tqc60v60h.pdf`
5. DASH-IF, watermarking. `https://dashif.org/news/watermarking-final`
6. Uludag and Jain, Multimedia content protection via biometrics-based encryption. `https://typeset.io/pdf/multimedia-content-protection-via-biometrics-based-1zoej656eq.pdf`
7. Face-recognition biocryptosystem with AES, 2024. `https://arxiv.org/abs/2412.06927`
8. Juels and Wattenberg, A fuzzy commitment scheme. `https://www.arijuels.com/wp-content/uploads/2013/09/JW99.pdf`
9. Dynamic Tardos traitor tracing schemes. `https://arxiv.org/pdf/1111.3597`
10. Worst case attacks against binary probabilistic traitor tracing codes. `https://arxiv.org/pdf/0903.3480`
11. Samsung developer forum, face unlock and strong biometric class. `https://forum.developer.samsung.com/t/ieee-class-3-face-unlock-strong-biometric/32369`
12. Video Seal. `https://arxiv.org/pdf/2412.09492`
13. EdgeFace. `https://arxiv.org/abs/2307.01838v2`
14. Android Keystore attestation. `https://source.android.com/docs/security/keystore/attestation`
15. Android Keystore overview. `https://developer.android.com/privacy-and-security/keystore`
16. HPKE, RFC 9180 (canonical). `https://www.rfc-editor.org/rfc/rfc9180`
17. Certificate Transparency, RFC 6962, Merkle tree hash (canonical). `https://www.rfc-editor.org/rfc/rfc6962`
18. Traceback for end-to-end encrypted messaging, CCS 2019 (related; message forwarding, not video). `https://eprint.iacr.org/2019/981`

---

## Appendix A. Glossary

| Term | Meaning |
|---|---|
| Segment | One second of video, encoded as a closed GOP |
| Dual segment | A segment stored in two variants, A and B, with different invisible marks |
| Variant | The A or B version of a dual segment |
| Master | The sender's container holding both variants |
| Recipient file | The exported container holding one variant per segment for one person |
| Capsule | The small sealed record that gives one device its key |
| Code word | The pattern of A and B choices for one recipient across the dual segments |
| z | Accusation score, in standard deviations; the threshold depends on the number of recipients |
| GOP | Group of pictures, starting at a keyframe |
