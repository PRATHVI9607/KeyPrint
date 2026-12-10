"""Sender side: protect (M1 to M3, M5, M6), share (M4), trace."""
import base64
import hashlib
import json
import math
import os
import random
import re
import struct
import time

import numpy as np

from . import container, crypto, scheduler, video
from .crypto import hkdf, seg_key

b64 = lambda b: base64.b64encode(b).decode()
unb64 = lambda s: base64.b64decode(s)
norm_number = lambda n: "".join(ch for ch in n if ch.isdigit() or ch == "+")


def _align(leak, d0, d1, search):
    """Frame offset between a leaked copy and the sender's reference: minimise the difference
    of small thumbnails over sample frames, which does not depend on the mark itself."""
    import cv2
    T = min(len(leak), len(d0))
    idx = np.linspace(search + 1, T - search - 2, 24).astype(int)
    th = lambda f: cv2.resize(f, (32, 18), interpolation=cv2.INTER_AREA).astype(np.float32)
    R = [(th(d0[t]) + th(d1[t])) / 2 for t in idx]
    costs = {}
    for sh in range(-search, search + 1):
        costs[sh] = float(np.mean([np.mean((th(leak[t + sh]) - r) ** 2) for t, r in zip(idx, R)]))
    best = min(costs, key=costs.get)
    return 0 if costs[0] <= costs[best] * 1.05 + 0.5 else best


class Sender:
    def __init__(self, home):
        self.home = home
        os.makedirs(os.path.join(home, "videos"), exist_ok=True)
        self.sign_ks = crypto.SoftKeystore(os.path.join(home, "sign.pem"))
        self.dh_ks = crypto.SoftKeystore(os.path.join(home, "dh.pem"))
        wp = os.path.join(home, "wrap.key")
        if not os.path.exists(wp):
            fd = os.open(wp, os.O_WRONLY | os.O_CREAT, 0o600)
            os.write(fd, os.urandom(32))
            os.close(fd)
        self.wrap_key = open(wp, "rb").read()  # stands in for a Keystore AES key
        self.cpath = os.path.join(home, "contacts.json")
        self.contacts = json.load(open(self.cpath)) if os.path.exists(self.cpath) else {}

    # ---------------------------------------------------------------- enrolment (M3)
    def card(self):
        sp, dp = self.sign_ks.public_bytes(), self.dh_ks.public_bytes()
        return {"sign_pub": b64(sp), "dh_pub": b64(dp), "code": crypto.short_code(sp + dp)}

    def add_contact(self, name, number, receiver_card, typed_code):
        """The sender types the 12-digit code the recipient reads out. A mismatch means the key
        was swapped on the way, so the contact is refused. The phone number is public: it is only
        a binding label mixed into the capsule key, not a secret second factor."""
        pub = unb64(receiver_card["pub"])
        if not crypto.code_matches(crypto.short_code(pub), typed_code):
            raise PermissionError("short code mismatch: possible key swap")
        self.contacts[name] = {"pub": b64(pub), "number": norm_number(number)}
        crypto.write_json(self.cpath, self.contacts)

    # ---------------------------------------------------------------- protect (M1, M2, M5, M6)
    def protect(self, src, out, fraction=0.5, alpha=1.5, crf=23, fps=30, w=640, h=360, max_seconds=None, cutoff=0.5):
        t0 = time.time()
        frames = video.read_yuv(src, w, h, fps, max_seconds)
        nseg = len(frames) // fps
        frames = frames[:nseg * fps]
        vid, ms = os.urandom(16), os.urandom(32)
        dual = scheduler.choose_dual(frames, fps, h, fraction)
        dset = set(dual)
        t_sched = time.time()
        enc0, enc1 = video.Encoder(w, h, fps, crf), video.Encoder(w, h, fps, crf)
        gray = np.full((fps, h * 3 // 2, w), 128, np.uint8)
        gray[:, h:] = 128
        for i in range(nseg):
            seg = frames[i * fps:(i + 1) * fps]
            if i in dset:
                pat = video.pattern(ms, vid, i, w, h)
                enc0.write(video.embed(seg, +1, alpha, pat))
                enc1.write(video.embed(seg, -1, alpha, pat))
            else:
                enc0.write(seg)
                enc1.write(gray)  # cheap filler so GOP index equals segment index
        g0, g1 = video.split_gops(enc0.finish()), video.split_gops(enc1.finish())
        assert len(g0) == len(g1) == nseg, (len(g0), len(g1), nseg)
        t_enc = time.time()

        blobs, entries = [], []
        for i in range(nseg):
            for v, gop in ((0, g0[i]), (1, g1[i])):
                if v == 1 and i not in dset:
                    continue
                aad = vid + struct.pack(">IB", i, v)
                blob = crypto.wrap(seg_key(ms, vid, i, v), gop, aad)
                blobs.append(blob)
                entries.append([i, v, len(blob)])
        manifest = json.dumps({"v": 1, "n": nseg, "fps": fps, "w": w, "h": h, "dual": dual,
                               "blobs": entries}).encode()
        inner = struct.pack(">I", len(manifest)) + manifest + b"".join(blobs)
        root = crypto.merkle_root(blobs)
        ck = crypto.container_key(ms, vid)
        body = crypto.stream_seal(ck, vid, inner)
        header = {"magic": "KPF1", "v": 1, "video_id": vid.hex(), "sender_sign_pub": b64(self.sign_ks.public_bytes()),
                  "sender_dh_pub": b64(self.dh_ks.public_bytes()), "merkle_root": root.hex(),
                  "chunk": crypto.CHUNK, "body_len": len(body)}
        header["sig"] = self.sign_ks.sign(container.hdr_msg(header)).hex()
        container.write(out, header, body, [])
        t_end = time.time()

        # cutoff 0.5 = uniform code words (best for a single leaker). Smaller values give the
        # textbook Tardos bias, which resists collusion better but needs far more segments.
        lo = cutoff
        p = {str(i): (0.5 if lo >= 0.5 else
                      math.sin(random.SystemRandom().uniform(math.asin(math.sqrt(lo)), math.acos(math.sqrt(lo)))) ** 2)
             for i in dual}
        rec = {"video_id": vid.hex(), "ms": b64(crypto.wrap(self.wrap_key, ms, vid)), "n": nseg, "fps": fps, "w": w, "h": h,
               "dual": dual, "alpha": alpha, "p": p, "recipients": {}, "merkle_root": root.hex()}
        crypto.write_json(os.path.join(self.home, "videos", vid.hex() + ".json"), rec)
        return {"video_id": vid.hex(), "segments": nseg, "dual": len(dual), "bytes": os.path.getsize(out),
                "t_read_schedule": t_sched - t0, "t_encode": t_enc - t_sched, "t_seal": t_end - t_enc}

    def _record(self, vid_hex):
        if not isinstance(vid_hex, str) or not re.fullmatch("[0-9a-f]{32}", vid_hex):
            raise ValueError("invalid video_id")
        path = os.path.join(self.home, "videos", vid_hex + ".json")
        rec = json.load(open(path))
        return rec, path, crypto.unwrap(self.wrap_key, unb64(rec["ms"]), bytes.fromhex(vid_hex))

    def _read_master(self, kpf):
        """Read a master container; refuse it unless our own key signed its header."""
        header, body, _, _ = container.read(kpf)
        if header.get("sender_sign_pub") != b64(self.sign_ks.public_bytes()) or not crypto.verify_sig(
                self.sign_ks.public_bytes(), container.hdr_msg(header), bytes.fromhex(header.get("sig", ""))):
            raise ValueError("master header signature invalid")
        return header, body

    # ---------------------------------------------------------------- share (M4, M7)
    def share(self, master, contact, out, face_required=True, valid_days=30):
        """Export a per-recipient file from the sender's master container.

        The master holds both variants of every dual segment. The export holds exactly one
        variant per segment, re-sealed under a fresh per-recipient key, so the recipient cannot
        tell which segments were dual, never receives the other variant, and the ciphertext of
        every copy is different."""
        header, body = self._read_master(master)
        rec, rpath, ms = self._record(header["video_id"])
        if contact in rec["recipients"]:
            raise ValueError(f"{contact} already has a copy of this video")
        c = self.contacts[contact]
        vid = bytes.fromhex(rec["video_id"])
        inner = crypto.stream_open(crypto.container_key(ms, vid), vid, body)
        (ml,) = struct.unpack(">I", inner[:4])
        man = json.loads(inner[4:4 + ml])
        off, blobs = 4 + ml, {}
        for i, v, ln in man["blobs"]:
            blobs[i, v] = inner[off:off + ln]
            off += ln
        rng = random.SystemRandom()
        code = {i: int(rng.random() < rec["p"][str(i)]) for i in rec["dual"]}
        ck = os.urandom(32)
        new = []
        for i in range(rec["n"]):
            v = code.get(i, 0)
            gop = crypto.unwrap(seg_key(ms, vid, i, v), blobs[i, v], vid + struct.pack(">IB", i, v))
            new.append(crypto.wrap(crypto.recipient_seg_key(ck, vid, i), gop, vid + struct.pack(">I", i)))
        manifest = json.dumps({"v": 2, "n": rec["n"], "fps": rec["fps"], "w": rec["w"], "h": rec["h"],
                               "sizes": [len(x) for x in new]}).encode()
        body2 = crypto.stream_seal(ck, vid, struct.pack(">I", len(manifest)) + manifest + b"".join(new))
        h2 = {"magic": "KPF1", "v": 2, "video_id": rec["video_id"], "copy_id": os.urandom(8).hex(),
              "sender_sign_pub": b64(self.sign_ks.public_bytes()), "sender_dh_pub": b64(self.dh_ks.public_bytes()),
              "merkle_root": crypto.merkle_root(new).hex(), "chunk": crypto.CHUNK, "body_len": len(body2)}
        h2["sig"] = self.sign_ks.sign(container.hdr_msg(h2)).hex()
        rpub = unb64(c["pub"])
        static = self.dh_ks.ecdh(crypto.load_pub(rpub))
        tag = hkdf(static, b"KP1/tag" + vid, 16)
        binding = hkdf(static, b"KP1/contact" + c["number"].encode() + vid, 32)
        plain = json.dumps({"ck": ck.hex(), "face_required": face_required,
                            "not_after": int(time.time() + valid_days * 86400)}).encode()
        blob = crypto.capsule_seal(rpub, plain, vid, binding)
        sig = self.sign_ks.sign(container.cap_msg(h2, tag, blob))
        container.write(out, h2, body2, [(tag, sig, blob)])
        rec["recipients"][contact] = {"code": {str(i): b for i, b in code.items()}, "tag": tag.hex(),
                                      "copy_id": h2["copy_id"], "shared_at": int(time.time())}
        crypto.write_json(rpath, rec)
        return {"contact": contact, "file_bytes": os.path.getsize(out), "capsule_bytes": len(blob), "copy_id": h2["copy_id"]}

    # ---------------------------------------------------------------- trace
    def build_refs(self, kpf):
        """Decode both variants of every dual segment; the average is the reference that a
        leaked copy is compared against."""
        header, body = self._read_master(kpf)
        rec, _, ms = self._record(header["video_id"])
        vid = bytes.fromhex(rec["video_id"])
        inner = crypto.stream_open(crypto.container_key(ms, vid), vid, body)
        (ml,) = struct.unpack(">I", inner[:4])
        man = json.loads(inner[4:4 + ml])
        off, blobs = 4 + ml, {}
        for i, v, ln in man["blobs"]:
            blobs[i, v] = inner[off:off + ln]
            off += ln
        gop = lambda i, v: crypto.unwrap(seg_key(ms, vid, i, v), blobs[i, v], vid + struct.pack(">IB", i, v))
        s0 = b"".join(gop(i, 0) for i in range(man["n"]))
        s1 = b"".join(gop(i, 1 if (i, 1) in blobs else 0) for i in range(man["n"]))
        w, h = man["w"], man["h"]
        return rec, ms, video.decode_luma(s0, w, h), video.decode_luma(s1, w, h)

    def trace(self, kpf, leak_path, refs=None, false_accuse=1e-6, search_shift=20, only=None):
        from . import tardos
        rec, ms, d0, d1 = refs or self.build_refs(kpf)
        w, h, fps, n = rec["w"], rec["h"], rec["fps"], rec["n"]
        vid = bytes.fromhex(rec["video_id"])
        leak = video.decode_luma(leak_path, w, h, fps)
        T = min(len(leak), len(d0))
        dual = rec["dual"]
        pats = {i: video.pattern(ms, vid, i, w, h) for i in dual}

        def seg_scores(shift, segs):
            out = {}
            for i in segs:
                a, b = i * fps, (i + 1) * fps
                if a + shift < 0 or b + shift > T or b > len(d0):
                    continue
                ref = (d0[a:b].astype(np.float32) + d1[a:b].astype(np.float32)) / 2
                out[i] = video.segment_score(leak[a + shift:b + shift], ref, pats[i])
            return out

        best_shift = _align(leak, d0, d1, search_shift)
        sc = seg_scores(best_shift, dual)
        scale = float(np.median([abs(v) for v in sc.values()])) if sc else 0.0
        tau = min(0.25 * rec["alpha"], 0.3 * scale)
        y = {i: (0 if s > 0 else 1) for i, s in sc.items() if abs(s) >= tau}
        users = {name: {int(i): b for i, b in r["code"].items()} for name, r in rec["recipients"].items()
                 if only is None or name in only}
        return tardos.accuse(users, y, {int(i): p for i, p in rec["p"].items()}, false_accuse) | {
            "shift_frames": best_shift, "segments_total": len(dual), "segments_read": len(sc),
            "segments_used": len(y)}
