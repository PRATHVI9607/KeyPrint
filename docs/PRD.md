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
| Sender time, 60 s clip, balanced profile | at most 2.5 times a plain encode | 2.59 times (Linux) |
| Transfer size, balanced profile | at most 1.5 times a plain encode | 1.29 times |
| Export time per added recipient | under 1 s | 0.016 s |
| Quality loss versus a plain encode | under 3 dB PSNR | 2.3 dB |
| Leaker ranked first after re-encode (CRF 30), balanced | 100% | 12 of 12 |
| Innocent users accused | 0 | 0 in 39 trials |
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

| Scheme | Sender time (s) | Per-recipient file (MB) | Extra work to add one recipient | Metadata exposed | Can name a leaker |
|---|---|---|---|---|---|
| S1 one key over whole file | 3.3 | 3.1 | none | no | no |
| S2 CENC-style | 3.3 | 3.1 | none | yes | no |
| S3 re-encode per recipient | 4.1 each | 4.3 | 4.1 s encode | depends | yes (needs a server or a phone encode per person) |
| KeyPrint light | 7.5 once | 3.7 | 0.014 s export | no | yes, see 11.2 |
| KeyPrint balanced | 8.6 once | 4.0 | 0.016 s export | no | yes, see 11.2 |
| KeyPrint strict | 9.6 once | 4.3 | 0.016 s export | no | yes, see 11.2 |

S1 to S3 are minimal implementations I wrote for this comparison, not the commercial products they are named after.

---

## 4. Architecture

```mermaid
flowchart LR
  classDef sender fill:#e8f1ff,stroke:#2b5cab,color:#111
  classDef store fill:#fff4d6,stroke:#a67c00,color:#111
  classDef recv fill:#e9f7ec,stroke:#2e7d32,color:#111
  classDef gate fill:#fde8e8,stroke:#b42318,color:#111
  subgraph S["Sender phone (this project)"]
    direction TB
    CAP["Camera frames"] --> PLC["M2 KP-Place<br/>choose dual segments"]
    PLC --> MRK["M3 KP-Mark<br/>one-bit mark, variant A or B"]
    MRK --> ENC["M1 Encoder<br/>closed 1 s GOPs"]
    ENC --> SEG["M6 Seal each variant<br/>AES-128-GCM, master file"]
    SEG --> CON["M6 Container sealer<br/>whole-file AEAD, Merkle root, signature"]
    MS[("Master secret MS<br/>wrapped by Keystore")]
    ID["M4 Identity<br/>contact + recipient hardware key"] --> CAPS["M5 Capsule builder<br/>one per recipient"]
    MS --> SEG
    MS --> CAPS
    CAPS --> SHR["M7 Share manager<br/>export one file per recipient, keep ledger"]
    CON --> SHR
  end
  SHR --> FILE[["KPF1 recipient file<br/>fully encrypted body"]]
  FILE --> G1
  subgraph R["Receiver phone (teammate)"]
    direction TB
    G1["R1 Header signature"] --> G2["R2 Find own capsule"] --> G3["R3 Contact + hardware key"] --> G4["R4 Face + liveness"] --> G5["R5 Decrypt + verify"] --> G6["R6 Play, FLAG_SECURE"]
  end
  LEAK(["Leaked copy"]) --> TR["M8 Tracer<br/>read marks, score recipients"]
  MS --> TR
  SHR -. "code words" .-> TR
  class CAP,PLC,MRK,ENC,SEG,CON,ID,CAPS,SHR,TR sender
  class MS,FILE store
  class G1,G2,G3,G4,G5,G6 recv
  class G3,G4 gate
```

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

```mermaid
flowchart TD
  classDef secret fill:#fff4d6,stroke:#a67c00,color:#111
  classDef derived fill:#e8f1ff,stroke:#2b5cab,color:#111
  classDef hw fill:#fde8e8,stroke:#b42318,color:#111
  MS["MS: 256-bit random per video<br/>stored wrapped by Keystore"]:::secret
  MS -->|"HKDF KP1/container"| CK["Master container key"]:::derived
  MS -->|"HKDF KP1/k, video, i, v"| SK["Segment keys K(i,v)"]:::derived
  MS -->|"HKDF KP1/wm, video, i"| WS["Mark seed for segment i"]:::derived
  CK --> MBODY["Master body (STREAM AEAD)"]:::secret
  SK --> MBLOBS["Master blobs: both variants"]:::secret
  MBLOBS -->|"export: open the recipient's variant"| EXP["Per-recipient export"]:::derived
  RK["Fresh random key CK_r per export"]:::secret
  RK -->|"HKDF KP1/seg, video, i"| RSK["Recipient segment keys"]:::derived
  RSK --> EXP
  RK --> RBODY["Recipient body (STREAM AEAD)"]:::secret
  SDH["Sender DH key (hardware)"]:::hw
  RPUB["Recipient public key (hardware)"]:::hw
  SDH -->|"static ECDH"| ST["Static secret"]:::derived
  RPUB --> ST
  ST -->|"HKDF KP1/tag"| TAG["Lookup tag, 16 bytes"]:::derived
  ST -->|"HKDF KP1/contact + phone number"| BND["Contact binding"]:::derived
  EPH["Ephemeral key"] -->|"ECDH with recipient key"| SH["Shared secret"]:::derived
  SH --> WK["Capsule wrap key"]:::derived
  BND --> WK
  WK --> CAPS["Capsule carries CK_r, face flag, expiry"]:::secret
  RK --> CAPS
```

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

```mermaid
flowchart LR
  classDef clear fill:#fde8e8,stroke:#b42318,color:#111
  classDef enc fill:#e9f7ec,stroke:#2e7d32,color:#111
  A["magic KPF1"]:::clear --> B["Header JSON, signed<br/>video id, sender public keys,<br/>Merkle root, chunk size, body length"]:::clear
  B --> C["Body: STREAM AEAD chunks<br/>manifest, then all segment blobs<br/>last chunk flagged"]:::enc
  C --> D["Capsule table (one entry in a recipient file)<br/>tag 16 B, signature 64 B, blob"]:::clear
  D --> E["Trailer: count, table offset, KPE1"]:::clear
```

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

```mermaid
flowchart TD
  classDef a fill:#e8f1ff,stroke:#2b5cab,color:#111
  classDef b fill:#fff4d6,stroke:#a67c00,color:#111
  IN["Frames, 1 s segments"] --> SC["Score segments<br/>detail, motion, learned robustness"]
  SC --> PICK["Pick dual set D, fraction p"]
  PICK --> LOOP{"Segment i in D?"}
  LOOP -->|"no"| X0["Encode once<br/>no mark"]
  LOOP -->|"yes"| MK["Pattern from MS and i"]
  MK --> VA["Variant 0: +alpha"]
  MK --> VB["Variant 1: -alpha"]
  VA --> E0["Encoder session 0"]
  X0 --> E0
  VB --> E1["Encoder session 1<br/>filler frames outside D"]
  E0 --> GOP0["GOP list 0"]
  E1 --> GOP1["GOP list 1, only D used"]
  GOP0 --> SEAL["Seal each blob: AES-GCM, key K(i,v), AAD video id, i, v"]
  GOP1 --> SEAL
  SEAL --> MAN["Manifest: sizes, dual set"]
  SEAL --> MRK["Merkle root over blobs"]
  MAN --> BODY["Body = STREAM AEAD over manifest + blobs"]
  MRK --> HDR["Header + ECDSA signature"]
  BODY --> OUT[["Master KPF1 file<br/>both variants, never leaves the sender"]]
  HDR --> OUT
  class X0,VA,VB,E0,E1 a
  class SEAL,BODY,HDR b
```

### 7.2 Enrol and share

```mermaid
sequenceDiagram
  autonumber
  participant R as Ravi phone
  participant A as Asha phone
  R->>R: create hardware key pair, enrol face locally
  R->>A: public key and attestation, by QR or message
  Note over R,A: both read the 6-digit short code aloud
  A->>A: compare code, pin key and phone number, refuse on mismatch
  A->>A: draw Tardos code word for Ravi
  A->>A: export a recipient file: Ravi's variant of each segment, re-sealed under a new key
  A->>A: build capsule with that key, sign it
  A->>R: send the file by any channel
  R->>R: run gates R1 to R6
  Note over A: Later, Meera is added the same way with her own file.<br/>Ravi's file does not change.
```

### 7.3 Open (receiver gates, in this order)

```mermaid
flowchart TD
  classDef ok fill:#e9f7ec,stroke:#2e7d32,color:#111
  classDef bad fill:#fde8e8,stroke:#b42318,color:#111
  S0["Open file"] --> R1{"R1 Header signature valid<br/>and sender pinned?"}
  R1 -->|"no"| F1["Refuse"]:::bad
  R1 -->|"yes"| R2{"R2 Capsule with my lookup tag<br/>and sender signature?"}
  R2 -->|"no"| F2["Refuse: not shared with this device"]:::bad
  R2 -->|"yes"| R3{"R3 Capsule opens?<br/>hardware key + phone number"}
  R3 -->|"no"| F3["Refuse"]:::bad
  R3 -->|"yes"| R3b{"Not expired?"}
  R3b -->|"no"| F3b["Refuse"]:::bad
  R3b -->|"yes"| R4{"R4 Face match and liveness<br/>on first frame?"}
  R4 -->|"no"| F4["Refuse, count attempt"]:::bad
  R4 -->|"yes"| R5{"R5 Container AEAD ok?<br/>Merkle root equals signed root?"}
  R5 -->|"no"| F5["Refuse: tampered or truncated"]:::bad
  R5 -->|"yes"| R5b["Decrypt own variant of every segment"]
  R5b --> R6["R6 Play with FLAG_SECURE<br/>keys kept in memory only"]:::ok
```

The order matters. The face check comes before the container key is used, and the container is authenticated before any segment is decrypted.

### 7.4 Trace (after a leak)

```mermaid
flowchart TD
  L["Leaked clip"] --> AL["Align to reference<br/>thumbnail matching, frame offset"]
  KPF["Own KPF1 file"] --> DEC["Decrypt both variants<br/>of every dual segment"]
  MS[("MS")] --> DEC
  MS --> PAT["Regenerate mark patterns"]
  DEC --> REF["Reference = mean of variants 0 and 1"]
  AL --> SCR["Per segment: correlate leaked minus reference<br/>with pattern"]
  REF --> SCR
  PAT --> SCR
  SCR --> ERA{"Score magnitude large enough?"}
  ERA -->|"no"| SKIP["Erasure, segment skipped"]
  ERA -->|"yes"| BIT["Observed bit y(i): positive = variant 0"]
  BIT --> ACC["Tardos symmetric score<br/>per recipient"]
  LED[("Ledger: code words<br/>and biases")] --> ACC
  ACC --> THR{"z above threshold<br/>for false accusation 1e-6 / users?"}
  THR -->|"yes"| NAME["Name the recipient(s)"]
  THR -->|"no"| NONE["Accuse nobody, report ranking"]
```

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

```mermaid
flowchart TD
  classDef stop fill:#e9f7ec,stroke:#2e7d32,color:#111
  classDef trace fill:#fff4d6,stroke:#a67c00,color:#111
  classDef open fill:#fde8e8,stroke:#b42318,color:#111
  GOAL(["Attacker wants a clean, shareable copy"])
  GOAL --> P1["Get the file without being a recipient"]
  GOAL --> P2["Be a recipient and copy the video"]
  GOAL --> P3["Attack the keys or the app"]
  P1 --> C1["Whole file is AEAD encrypted;<br/>no capsule for this device"]:::stop
  P1 --> C2["Steal a recipient phone"]
  C2 --> C2a["Hardware key + phone number + face needed"]:::stop
  P2 --> D1["Screenshot or screen record"]
  D1 --> D1a["FLAG_SECURE blocks it on device"]:::stop
  P2 --> D2["Film the screen with another camera"]
  D2 --> D2a["Mark may survive: trace by A/B pattern<br/>(not yet measured)"]:::trace
  P2 --> D3["Hook the decoder, dump frames"]
  D3 --> D3a["Needs rooted phone: copy is traceable,<br/>not prevented"]:::trace
  P2 --> D4["Two recipients average their copies"]
  D4 --> D4a["Tardos code, c = 2 tested; larger groups<br/>need more segments"]:::trace
  P2 --> D5["Strip or overwrite the mark"]
  D5 --> D5a["Classical mark broken by strong subtraction<br/>in toy test: OPEN until learned mark"]:::open
  P3 --> E1["Swap key at enrolment"]
  E1 --> E1a["6-digit short code compared aloud"]:::stop
  P3 --> E2["Tamper, truncate, reorder, downgrade"]
  E2 --> E2a["STREAM AEAD + signed header + Merkle root"]:::stop
  P3 --> E3["Compromise the sender phone"]
  E3 --> E3a["MS exposed: everything for that video lost"]:::open
```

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

```mermaid
flowchart TD
  classDef train fill:#e8f1ff,stroke:#2b5cab,color:#111
  classDef infer fill:#e9f7ec,stroke:#2e7d32,color:#111
  subgraph T["Training pipeline (workstation, offline)"]
    direction TB
    DS["Video clips: DAVIS, Vimeo-90K, UCF101<br/>licences checked"] --> SEGM["Cut into 1 s segments"]
    SEGM --> TEACH["Teacher: Video Seal embeds bits"]
    SEGM --> ATT["Attack suite: H.264/H.265 CRF 23-36,<br/>resize, crop, brightness, noise, screen-grab"]
    TEACH --> DIST["Distil a small student<br/>one bit per segment"]
    ATT --> DIST
    DIST --> EVAL1["Bit accuracy and PSNR per attack"]
    EVAL1 --> LAB["Label each segment:<br/>bit accuracy after attacks"]
    LAB --> SCHED["Train scheduler: features to predicted robustness"]
    SCHED --> QUANT["Export INT8, LiteRT"]
    DIST --> QUANT
  end
  subgraph I["Inference pipeline (phone, at capture)"]
    direction TB
    FR["Segment features, ~ms"] --> SM["Scheduler model"]
    SM --> SEL["Choose dual segments"]
    SEL --> EMB["Student embeds A or B"]
    EMB --> ENC2["Hardware encoder"]
  end
  QUANT --> FR
  QUANT --> EMB
  class DS,SEGM,TEACH,ATT,DIST,EVAL1,LAB,SCHED,QUANT train
  class FR,SM,SEL,EMB,ENC2 infer
```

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

### 11.1 Timings, sizes, quality

| Scheme | Sender time (s) | Master on sender (MB) | File sent per recipient (MB) | Times plain | Add a recipient | Container readable by ffprobe | PSNR vs source (dB) |
|---|---|---|---|---|---|---|---|
| S1 one key over whole file | 3.3 | 3.1 | 3.1 | 1.00 | 0 s | no | n/a |
| S2 CENC-style, payload only | 3.3 | 3.1 | 3.1 | 1.00 | 0 s | **yes** (codec, size, duration visible) | n/a |
| S3 watermark and re-encode per recipient | 4.1 per recipient | none | 4.3 | 1.39 | 4.1 s (a full encode) | depends on wrapper | n/a |
| KeyPrint light (40% dual) | 7.5 | 5.6 | 3.7 | 1.18 | 0.014 s | no | 43.14 (plain: 44.65) |
| KeyPrint balanced (65% dual) | 8.6 | 7.0 | 4.0 | 1.29 | 0.016 s | no | 42.39 (plain: 44.65) |
| KeyPrint strict (100% dual, AACS-style) | 9.6 | 8.6 | 4.3 | 1.39 | 0.016 s | no | 41.58 (plain: 44.65) |

### 11.2 Tracing a leaked copy

Each cell: how often the real leaker was ranked first / named by the accusation rule (threshold in the last column) / innocent people accused, over the trials shown. z values are of the true leaker.

| Profile | Attack | Ranked first | Named | Innocents accused | z of true leaker | Threshold z |
|---|---|---|---|---|---|---|
| light (24 dual) | re-encode CRF 30 | 4/4 | 0/4 | 0 | 4.9, 4.9, 4.9, 4.9 | 5.13 |
| light (24 dual) | half size, scaled back, CRF 30 | 4/4 | 0/4 | 0 | 4.9, 4.9, 4.9, 4.9 | 5.13 |
| light (24 dual) | brightness, contrast, noise, CRF 30 | 4/4 | 0/4 | 0 | 4.8, 4.8, 4.8, 4.6 | 5.13 |
| light | leaker **not** on the list | n/a | n/a | 0 | best innocent z 2.04 | 5.13 |
| light | two recipients average their copies, CRF 30 | both ranked top two: 4/4 | formally accused in 0 of 4 | 0 | n/a | 5.13 |
| balanced (39 dual) | re-encode CRF 30 | 4/4 | 4/4 | 0 | 6.2, 6.2, 6.2, 6.2 | 5.13 |
| balanced (39 dual) | half size, scaled back, CRF 30 | 4/4 | 4/4 | 0 | 6.2, 6.2, 6.2, 6.2 | 5.13 |
| balanced (39 dual) | brightness, contrast, noise, CRF 30 | 4/4 | 4/4 | 0 | 5.8, 5.8, 6.2, 5.7 | 5.13 |
| balanced | leaker **not** on the list | n/a | n/a | 0 | best innocent z 1.12 | 5.13 |
| balanced | two recipients average their copies, CRF 30 | both ranked top two: 2/4 | formally accused in 0 of 4 | 0 | n/a | 5.13 |
| strict (60 dual) | re-encode CRF 30 | 4/4 | 4/4 | 0 | 7.7, 7.7, 7.7, 7.7 | 5.13 |
| strict (60 dual) | half size, scaled back, CRF 30 | 4/4 | 4/4 | 0 | 7.7, 7.7, 7.7, 7.7 | 5.13 |
| strict (60 dual) | brightness, contrast, noise, CRF 30 | 4/4 | 4/4 | 0 | 7.4, 7.5, 7.6, 7.2 | 5.13 |
| strict | leaker **not** on the list | n/a | n/a | 0 | best innocent z 0.77 | 5.13 |
| strict | two recipients average their copies, CRF 30 | both ranked top two: 4/4 | formally accused in 2 of 4 | 0 | n/a | 5.13 |

### 11.3 How many dual segments are needed (Monte Carlo, no video)

Smallest number of dual segments for which the real leaker is named at least 99% of the time while the chance of accusing any innocent person stays at or below 1 in a million. Uniform code words are `t = 0.5`; smaller `t` is the textbook Tardos bias.

| Code bias t | Recipients | 0% bit errors | 5% | 10% |
|---|---|---|---|---|
| 0.5 | 10 | 28 | 50 | 74 |
| 0.5 | 100 | 32 | 56 | 78 |
| 0.2 | 10 | 42 | 62 | 86 |
| 0.2 | 100 | 48 | 70 | 96 |
| 0.05 | 10 | 64 | 90 | 118 |
| 0.05 | 100 | 72 | 98 | 128 |

Two colluders who pick freely where their copies differ, 5% bit errors, 10 recipients, segments needed to name at least one of them: t=0.5: 186, t=0.2: 212, t=0.05: 296.

With exactly 39 dual segments and no errors, the leaker is named 100% of the time with uniform codes (10 recipients) but only 36% with t = 0.05. This is why the default is uniform codes.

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

31 tests in total.

`tests/test_keyprint.py` (13): `test_stream_roundtrip_and_sizes`, `test_stream_detects_truncation_reorder_tamper_wrongaad`, `test_capsule_binding_and_key`, `test_signature_and_short_code`, `test_merkle_changes_on_any_leaf`, `test_tardos_innocent_scores_are_standardised`, `test_append_capsule_keeps_body`, `test_protected_files_are_opaque`, `test_export_is_smaller_and_hides_dual_positions`, `test_gates`, `test_tamper_and_truncation`, `test_variant_pattern_differs_and_stream_decodes_clean`, `test_trace_identifies_leaker_after_reencode`

`tests/test_security.py` (18): `test_fuzz_bitflips_never_change_output`, `test_capsule_swap_rejected`, `test_header_edit_rejected`, `test_forged_sender_rejected`, `test_cross_video_isolation`, `test_expiry`, `test_no_decrypt_before_face`, `test_contact_binding_and_normalisation`, `test_capsule_padding_and_unlinkability`, `test_key_separation`, `test_splice_is_bit_exact`, `test_variants_differ_slightly`, `test_scheduler_contract`, `test_uniform_codes_accuse_with_39_segments[39-10]`, `test_uniform_codes_accuse_with_39_segments[39-100]`, `test_uniform_codes_survive_five_percent_errors_with_60_segments`, `test_textbook_tardos_bias_needs_far_more_segments`, `test_innocent_scores_are_standardised`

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

```mermaid
gantt
  title Build plan (relative weeks; adjust to the real calendar)
  dateFormat  YYYY-MM-DD
  axisFormat  %b %d
  section Done in this repo
  Linux reference, tests, benchmark   :done, p1, 2026-12-07, 4d
  section Learned components
  Datasets, attack suite, baselines   :p2, 2026-12-14, 10d
  KP-Mark student (distil Video Seal) :p3, after p2, 14d
  KP-Place scheduler training         :p4, after p2, 10d
  section Android sender
  Capture, MediaCodec closed GOP      :p5, 2026-12-21, 10d
  fMP4 writer, Keystore keys          :p6, after p5, 10d
  Capsule + container port            :p7, after p6, 10d
  section Integration
  Cross-language test vectors         :p8, after p7, 5d
  Receiver integration, face gate     :p9, after p8, 10d
  section Hardening
  Pen-test checklist, 3-phone timing  :p10, after p9, 10d
  Report, demo, mentor review         :p11, after p10, 7d
```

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
