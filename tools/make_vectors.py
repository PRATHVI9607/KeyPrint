"""Write cross-implementation test vectors for android/core (uv run python tools/make_vectors.py).

Builds a tiny valid .kpf with the Python primitives exactly as Sender.share does, plus tampered variants.
"""
import hashlib
import json
import os
import struct
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402

from keyprint import container, crypto  # noqa: E402
from keyprint.crypto import hkdf  # noqa: E402

OUT = os.path.join(os.path.dirname(__file__), "..", "android", "core", "src", "test", "resources", "vectors")
CH = 256  # small chunk so the body spans several STREAM chunks
NUMBER = "+15551234567"
NOW = 1_800_000_000
b64 = lambda b: __import__("base64").b64encode(b).decode()

os.makedirs(OUT, exist_ok=True)
gen = lambda: ec.generate_private_key(crypto.CURVE)
pk8 = lambda k: k.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
sign_k, dh_k, rcv_k, other_k, evil_k = (gen() for _ in range(5))


def sign(k, msg):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    r, s = decode_dss_signature(k.sign(msg, ec.ECDSA(hashes.SHA256())))
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def build(sk=sign_k, rk=rcv_k, merkle_override=None):
    vid = os.urandom(16)
    gops = [os.urandom(300 + 97 * i) for i in range(4)]
    ck = os.urandom(32)
    new = [crypto.wrap(crypto.recipient_seg_key(ck, vid, i), g, vid + struct.pack(">I", i)) for i, g in enumerate(gops)]
    man = json.dumps({"v": 2, "n": 4, "fps": 30, "w": 64, "h": 48, "sizes": [len(x) for x in new]}).encode()
    body = crypto.stream_seal(ck, vid, struct.pack(">I", len(man)) + man + b"".join(new), CH)
    root = merkle_override or crypto.merkle_root(new).hex()
    h = {"magic": "KPF1", "v": 2, "video_id": vid.hex(), "copy_id": os.urandom(8).hex(),
         "sender_sign_pub": b64(crypto.pub_bytes(sk.public_key())), "sender_dh_pub": b64(crypto.pub_bytes(dh_k.public_key())),
         "merkle_root": root, "chunk": CH, "body_len": len(body)}
    h["sig"] = sign(sk, container.hdr_msg(h)).hex()
    rpub = crypto.pub_bytes(rk.public_key())
    static = dh_k.exchange(ec.ECDH(), crypto.load_pub(rpub))
    tag = hkdf(static, b"KP1/tag" + vid, 16)
    binding = hkdf(static, b"KP1/contact" + NUMBER.encode() + vid, 32)
    plain = json.dumps({"ck": ck.hex(), "face_required": True, "not_after": NOW + 86400}).encode()
    blob = crypto.capsule_seal(rpub, plain, vid, binding)
    sig = sign(sk, container.cap_msg(h, tag, blob))
    return h, body, [(tag, sig, blob)], b"".join(gops)


def put(name, h, body, caps):
    container.write(os.path.join(OUT, name), h, body, caps)


def flip(b, i):
    return b[:i] + bytes([b[i] ^ 1]) + b[i + 1:]


h, body, caps, plain = build()
put("valid.kpf", h, body, caps)
raw = open(os.path.join(OUT, "valid.kpf"), "rb").read()
step = CH + 16
pieces = [body[7 + o:7 + o + step] for o in range(0, len(body) - 7, step)]
assert len(pieces) >= 3
tag, sig, blob = caps[0]

# tampered variants: each must be rejected
w = lambda n, d: open(os.path.join(OUT, n), "wb").write(d)
w("bad_magic.kpf", b"XXXX" + raw[4:])
w("truncated_file.kpf", raw[:len(raw) // 2])
w("trailing_garbage.kpf", raw + b"\0")
h2 = dict(h, copy_id="00" * 8)
put("bad_header_sig.kpf", h2, body, caps)  # header edited, sig stale
put("bad_capsule_sig.kpf", h, body, [(tag, flip(sig, 3), blob)])
put("bad_capsule_blob.kpf", h, body, [(tag, sig, flip(blob, 100))])
put("body_bitflip.kpf", h, flip(body, 40), caps)
put("body_drop_last_chunk.kpf", h, body[:7] + b"".join(pieces[:-1]), caps)
put("body_swap_chunks.kpf", h, body[:7] + pieces[1] + pieces[0] + b"".join(pieces[2:]), caps)
put("body_empty.kpf", h, body[:7], caps)
eh, ebody, ecaps, _ = build(sk=evil_k)
put("unpinned_sender.kpf", eh, ebody, ecaps)  # internally consistent, wrong signer
mh, mbody, mcaps, _ = build(merkle_override="00" * 32)
put("bad_merkle.kpf", mh, mbody, mcaps)  # re-signed, so only the merkle gate catches it

json.dump({"number": NUMBER, "now": NOW, "sender_sign_pub": h["sender_sign_pub"], "sender_dh_pub": h["sender_dh_pub"],
           "plain_sha256": hashlib.sha256(plain).hexdigest(), "plain_len": len(plain),
           "fps": 30, "w": 64, "h": 48, "n": 4, "chunk": CH}, open(os.path.join(OUT, "vector.json"), "w"), indent=1)
w("receiver.pk8", pk8(rcv_k))
w("wrong_receiver.pk8", pk8(other_k))
w("expected_plain.bin", plain)
print("wrote", sorted(os.listdir(OUT)))
