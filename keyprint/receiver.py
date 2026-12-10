"""Receiver side (reference implementation of the gates; the real receiver is the teammate's
module). The order of checks is the one in PRD.md section 7."""
import base64
import json
import os
import struct
import time

from . import container, crypto, face, video
from .crypto import hkdf

b64 = lambda b: base64.b64encode(b).decode()
unb64 = lambda s: base64.b64decode(s)


class GateError(Exception):
    def __init__(self, gate, msg):
        super().__init__(f"[{gate}] {msg}")
        self.gate = gate


class Receiver:
    def __init__(self, home, number, face_threshold=0.75):
        """face_threshold: 0.75 for the simulated vectors in face.py, face_real.MATCH_THRESHOLD
        (0.363) for real SFace embeddings."""
        self.home, self.number = home, "".join(c for c in number if c.isdigit() or c == "+")
        self.ks = crypto.SoftKeystore(os.path.join(home, "dh.pem"))
        self.face = face.FaceGate(os.path.join(home, "face.json"), face_threshold)
        self.pins = os.path.join(home, "sender_pins.json")

    def card(self):
        pub = self.ks.public_bytes()
        return {"pub": b64(pub), "code": crypto.short_code(pub), "attestation": self.ks.attest()}

    def pin_sender(self, sender_card, typed_code):
        """Recompute the code from the card's keys; never trust the code field on the card."""
        keys = unb64(sender_card["sign_pub"]) + unb64(sender_card["dh_pub"])
        if not crypto.code_matches(crypto.short_code(keys), typed_code):
            raise PermissionError("sender code mismatch")
        crypto.write_json(self.pins, sender_card)

    def open(self, kpf, live_face=None, live_ok=True, out_mp4=None, now=None):
        """Run the gates. Any malformed input surfaces as GateError, never another exception.
        The phone number is public, not a secret factor: it is only a binding label in the
        capsule key (the device key is what actually gates the capsule)."""
        try:
            return self._open(kpf, live_face, live_ok, out_mp4, now)
        except (GateError, PermissionError):
            raise
        except Exception as e:  # incl. RecursionError, MemoryError, struct/JSON/KeyError
            raise GateError("parse", f"malformed file: {type(e).__name__}")

    def _open(self, kpf, live_face=None, live_ok=True, out_mp4=None, now=None):
        steps = []

        def ok(name):
            steps.append(name)

        try:
            header, body, caps, _ = container.read(kpf)
        except ValueError as e:
            raise GateError("container", str(e))
        pin = json.load(open(self.pins))
        if header["sender_sign_pub"] != pin["sign_pub"] or header["sender_dh_pub"] != pin["dh_pub"]:
            raise GateError("sender", "file was not made by the pinned sender")
        if not crypto.verify_sig(unb64(header["sender_sign_pub"]), container.hdr_msg(header), bytes.fromhex(header["sig"])):
            raise GateError("header-signature", "header signature invalid")
        ok("header signature")
        vid = bytes.fromhex(header["video_id"])
        sdh = crypto.load_pub(unb64(header["sender_dh_pub"]))
        static = self.ks.ecdh(sdh)
        tag = hkdf(static, b"KP1/tag" + vid, 16)
        mine = [c for c in caps if c[0] == tag]
        if not mine:
            raise GateError("capsule", "no capsule for this device")
        _, sig, blob = mine[0]
        if not crypto.verify_sig(unb64(header["sender_sign_pub"]), container.cap_msg(header, tag, blob), sig):
            raise GateError("capsule-signature", "capsule not signed by the sender")
        ok("capsule found and signed")
        binding = hkdf(static, b"KP1/contact" + self.number.encode() + vid, 32)
        try:
            plain = json.loads(crypto.capsule_open(self.ks.ecdh, blob, vid, binding))
        except Exception:
            raise GateError("contact+hardware", "capsule did not open: wrong device key or wrong phone number")
        ok("contact and hardware key")
        if (now or time.time()) > plain["not_after"]:
            raise GateError("expiry", "capsule expired")
        # LIMIT (audit item 3): this face gate is software policy, so a patched receiver can skip it.
        # It is only enforceable by gating the key itself on Android Keystore user-auth
        # (setUserAuthenticationRequired + biometric); that cannot be done in Python.
        if plain["face_required"]:
            if live_face is None or not self.face.verify(live_face, live_ok):
                raise GateError("face", "face check failed")
            ok("face")
        ck = bytes.fromhex(plain["ck"])
        try:
            inner = crypto.stream_open(ck, vid, body, header["chunk"])
        except Exception:
            raise GateError("container", "container failed authentication (tampered or truncated)")
        ok("container decrypted")
        (ml,) = struct.unpack(">I", inner[:4])
        man = json.loads(inner[4:4 + ml])
        off, blobs = 4 + ml, []
        for ln in man["sizes"]:
            blobs.append(inner[off:off + ln])
            off += ln
        if crypto.merkle_root(blobs).hex() != header["merkle_root"]:
            raise GateError("integrity", "segment list does not match the signed root")
        ok("merkle root")
        gops = []
        for i, b in enumerate(blobs):
            try:
                gops.append(crypto.unwrap(crypto.recipient_seg_key(ck, vid, i), b, vid + struct.pack(">I", i)))
            except Exception:
                raise GateError("segment", f"segment {i} failed authentication")
        ok("segments decrypted")
        stream = b"".join(gops)
        if out_mp4:
            video.mux_mp4(stream, man["fps"], out_mp4)
        return {"steps": steps, "stream": stream, "fps": man["fps"], "w": man["w"], "h": man["h"],
                "segments": man["n"], "manifest": man}
