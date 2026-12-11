# KeyPrint explained: what to say and why it works

This file is for the presenter. [DEMO.md](DEMO.md) says **what to click**. This file says **what is happening
underneath** and **how to explain it**, so you can answer follow-up questions with confidence.

---

## 1. The problem in one breath

> "When you send someone a private video today, you lose control of it. They can forward it, someone else can
> watch it on their phone, and if it leaks you can't prove who leaked it. KeyPrint fixes all three, on the
> sender's phone, with no server."

Three promises:

1. **Only the right person, on the right phone, can watch.** (encryption + device key + face check)
2. **A tampered or forwarded file is useless.** (whole-file authentication + per-device capsule)
3. **If it leaks anyway, we can name the leaker.** (invisible per-person fingerprint + tracing)

---

## 2. The big picture

```mermaid
flowchart LR
    A[Asha records] --> P[Protect<br/>encode once, mark, encrypt]
    P --> M[(Master<br/>stays on Asha's phone)]
    M --> S1[Share to Ravi<br/>Ravi's A/B mix + capsule]
    M --> S2[Share to Meera<br/>Meera's A/B mix + capsule]
    S1 --> R[Ravi's phone<br/>gates, then play]
    S2 --> Me[Meera's phone<br/>gates, then play]
    R -. leaks a copy .-> L[Leaked video]
    L --> T[Asha traces<br/>names Ravi]
```

Say:
> "Asha encodes the video **once**. Each person she shares with gets their own file, built in hundredths of a
> second by picking pieces from the master. Each file plays only on that person's phone, and each one carries
> a different invisible pattern, so a leak points back to its owner."

---

## 3. How each part works (plain language)

### 3.1 Protect: segments, two versions, and the invisible mark

```mermaid
flowchart LR
    V[Video] --> C[Cut into 0.5 s segments]
    C --> D{Each segment}
    D --> A[Version A<br/>mark added +]
    D --> B[Version B<br/>mark added −]
    A --> E[Encrypt each piece<br/>with its own key]
    B --> E
    E --> W[Wrap everything in one<br/>encrypted container]
```

- The video is cut into **half-second segments**. Each segment starts with a full picture, so segments can be
  swapped like Lego bricks without breaking playback.
- Each segment is stored twice: **version A** and **version B**. They differ only by a very faint shading pattern,
  added with a **+** sign in A and a **−** sign in B. You cannot see it (picture quality stays about 41 dB PSNR,
  which is visually identical).
- The pattern **follows the motion** in the scene and uses a **different secret key in every segment**, so it can't
  be averaged out or subtracted.
- Every piece is encrypted with its own key. Then the **whole container** (table of contents, structure, every
  piece) is encrypted again as one unit. Only a short signed header stays readable.

Say:
> "Even the file format is hidden. A normal video tool can't tell this is a video at all."

### 3.2 Enrol: proving we have the right person's key

- Ravi's phone creates its own key pair. The private key never leaves the phone (on Android it lives in secure
  hardware).
- Ravi's face template is stored **only on Ravi's phone**. It is never sent to Asha and never put in the video.
- Both phones show a **12-character code** computed from the keys. Asha and Ravi compare it (in person or on a
  call). If an attacker swapped a key in the middle, the codes differ and enrolment is refused. That's the
  Mallory step in the demo.

### 3.3 Share: everyone gets a different mix of A and B

```mermaid
flowchart LR
    M[(Master: A and B<br/>for every segment)] --> X{Ravi's codeword}
    X -->|seg 1: A<br/>seg 2: B<br/>seg 3: B ...| RF[Ravi's file]
    M --> Y{Meera's codeword}
    Y -->|seg 1: B<br/>seg 2: B<br/>seg 3: A ...| MF[Meera's file]
```

- Each recipient gets a secret random **codeword**: one A/B choice per segment.
- Their file contains **only their choices**. Ravi never receives the version he didn't get, so he can't compare
  A and B to find the mark.
- No re-encoding: the file is assembled by copying encrypted pieces. That's why it takes about **0.03 s**.
- The keys for Ravi's pieces go into a small **capsule**, locked to Ravi's device key and phone number and signed
  by Asha.

### 3.4 Open: the gates, in order

```mermaid
flowchart TD
    F[File arrives] --> G1{Header signed<br/>by Asha?}
    G1 -->|no| X[Refused, no frames]
    G1 -->|yes| G2{Capsule opens with<br/>this phone's key + number?}
    G2 -->|no| X
    G2 -->|yes| G3{Face matches<br/>and is live?}
    G3 -->|no| X
    G3 -->|yes| G4{Whole container<br/>authentic?}
    G4 -->|no| X
    G4 -->|yes| P[Decrypt and play]
```

Say:
> "Every check happens **before a single frame is produced**. A forwarded file fails at the capsule. The right
> phone in the wrong hands fails at the face check. One flipped bit fails container authentication."

### 3.5 Trace: how we name the leaker

```mermaid
flowchart LR
    L[Leaked video] --> AL[Line it up with the master<br/>undo crop, scale, dropped frames]
    AL --> RD[For each segment:<br/>looks more like A or B?]
    RD --> SC[Compare with every<br/>recipient's codeword]
    SC --> Z[Score per person]
    Z --> TH{Above the line?}
    TH -->|yes| ACC[Accused]
    TH -->|no| NO[Not accused]
```

- Asha kept both versions, so for each segment she checks whether the leak looks more like **A** or **B**. This
  works even after re-encoding, scaling, cropping or dropped frames, because she first lines the leak up against
  her master.
- She compares that A/B reading with every recipient's codeword. The leaker's codeword matches; everyone else
  matches only by chance.
- The match becomes a **score**. Someone is accused only if their score crosses a line chosen so an innocent
  person is wrongly accused **at most 1 time in a million**. This is a mathematical bound, not a tuned number.
- The scoring is a **Tardos code**, the standard method for catching leakers who may work together.

Say:
> "Ravi's score is far above the line, Meera's is near zero. We only accuse when the maths says the chance of
> being wrong is below one in a million."

---

## 4. Words you may need

| Term | Meaning in one line |
|---|---|
| Segment / GOP | A half-second piece of video that starts with a full picture, so it can be swapped freely |
| Variant A / B | Two copies of a segment that differ only by an invisible + or − pattern |
| Codeword | A recipient's secret list of A/B choices, one per segment |
| Capsule | Small locked box with the keys to one person's pieces, openable only by their phone |
| Whole-container encryption | Everything except a short signed header is encrypted as one unit |
| Merkle root | A fingerprint of all pieces, signed in the header, so any change is detected |
| Tardos score | A score of how well a person's codeword matches the leak; the leaker's is high |
| z-score / threshold | The score on a standard scale, and the line above which we accuse |
| Collusion | Several recipients combining their copies to hide who leaked |
| PSNR | Picture quality measure; above about 40 dB the difference is invisible |

---

## 5. Numbers to quote

Measured on a laptop with a software encoder (not a phone). Full tables: [results/perf.md](results/perf.md),
[results/attacks.md](results/attacks.md), [results/segments.md](results/segments.md).

| Claim | Number |
|---|---|
| Add one recipient | about **0.03 s** (re-encoding per person: about 9 s) |
| 50 recipients, 60 s clip, total sender time | **8.0 s** vs 447 s for re-encoding per person |
| Cheaper than re-encoding from | the **1st** recipient |
| Protections held in the comparison | **5 of 5** (next best: 3 of 5) |
| Leaker named after re-encode, crop, scale, noise, blur, frame drop, removal (60 s clip) | **3 of 3** trials each, score about **9.0** vs line about **5.0** |
| Wrongly accusing an innocent | bounded at 1 in a million; **0** seen in every test |
| Video needed to name a single leaker | about **20 s** |
| Picture quality loss from the mark | invisible (about 41 dB PSNR) |
| Tampering detected | every attack refused, plus 2000 random file mutations in tests |

---

## 6. Be honest about these (say them before you're asked)

- **Costs.** Each recipient's file is about 1.45x a normal video, and protecting is about 4x slower than a
  plain encode. That is the price of storing two versions and marking them.
- **Not on a phone yet.** Timings are from a laptop. The Android part has a working file reader (tested against
  files made here) but the app hasn't run on a device.
- **The face check** in this Python demo is software. On Android it is enforced by hardware: the phone's key
  physically can't be used without a fresh biometric.
- **Colluders.** Catching 2 or 3 people who merge their copies needs several minutes of video. With a 1-minute
  clip we can rank them, but not formally accuse.
- **Filming the screen** with another camera can't be prevented by any system. We can only try to trace it, and
  that hasn't been measured.
- **Not a brand-new principle.** Per-segment versions under different keys is a known idea (AACS, used for
  Blu-ray). Our contribution is doing it on the capturing phone with no server, plus device and contact binding,
  a face gate and whole-file encryption.

---

## 7. Likely questions and short answers

**Why not just encrypt the file with a password?**
A password can be forwarded with the file, and it doesn't tell you who leaked. Our compare page shows that a
password-protected file holds 2 of 5 protections.

**Why not watermark a separate copy for each person?**
It works, but each person costs a full re-encode (about 9 s per minute of video here, and in practice a server). We
encode once and add a person in 0.03 s.

**Can Ravi remove the mark?**
He only has one version of each segment, so he can't compare A and B to find it. The mark moves with the scene
and changes key every half second. In our tests, denoising and estimate-and-subtract attacks did not remove it.

**What if Ravi crops or re-encodes the video before leaking?**
We line the leak up against the master first, undoing crop, rescaling and dropped frames. Then we read the
marks. In our tests that survived crop up to 40%, shrinking to 160x90, rotation, heavy noise and blur, and mirroring
(after a fix). See docs/RESULTS.md.

**Can two people combine their copies?**
Yes, and the code is designed for that, but it needs longer videos to formally accuse them: a few minutes for
2 to 3 people.

**Where is the face stored?**
Only on the recipient's phone, as a template. Never in the video, never sent to the sender.

**Is the phone number a secret?**
No. It's a binding label so a capsule matches one contact. The real secret is the phone's private key.

**What is the biggest risk for the real product?**
Whether phone hardware decoders accept video spliced from two encodes. It works bit-exactly in software, and
it's the first thing to test on real phones.
