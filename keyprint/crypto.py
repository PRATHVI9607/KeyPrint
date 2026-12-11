"""Cryptographic primitives for KeyPrint (reference implementation).

Everything here uses the `cryptography` package. Nothing is home-made except the
composition, which is documented in PRD.md section 8. This is research code: it has
not been audited and the capsule construction is HPKE-style, not RFC 9180 conformant.
"""
import hashlib
import hmac
import json
import os
import struct
import tempfile

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature, encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

CURVE = ec.SECP256R1()
CHUNK = 64 * 1024


def hkdf(ikm: bytes, info: bytes, n: int = 32, salt: bytes = None) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=n, salt=salt, info=info).derive(ikm)


def seg_key(ms: bytes, vid: bytes, i: int, v: int) -> bytes:
    """128-bit key for segment i, variant v."""
    return hkdf(ms, b"KP1/k" + vid + struct.pack(">IB", i, v), 16)


def recipient_seg_key(ck: bytes, vid: bytes, i: int) -> bytes:
    """Per-recipient key for segment i inside an exported copy."""
    return hkdf(ck, b"KP1/seg" + vid + struct.pack(">I", i), 16)


def container_key(ms: bytes, vid: bytes) -> bytes:
    return hkdf(ms, b"KP1/container" + vid, 32)


def wm_seed(ms: bytes, vid: bytes, i: int) -> bytes:
    return hkdf(ms, b"KP1/wm" + vid + struct.pack(">I", i), 8)


def pub_bytes(pub) -> bytes:
    return pub.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def load_pub(b: bytes):
    return ec.EllipticCurvePublicKey.from_encoded_point(CURVE, b)


def verify_sig(pub: bytes, data: bytes, sig: bytes) -> bool:
    try:
        r, s = int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")
        load_pub(pub).verify(encode_dss_signature(r, s), data, ec.ECDSA(hashes.SHA256()))
        return True
    except Exception:
        return False


def short_code(pub: bytes) -> str:
    """48-bit code (12 hex digits, grouped 4-4-4) both people read out to detect a swapped key.
    ~2^48 keypairs to grind a collision, versus ~1e6 for the old 6-digit code."""
    h = hashlib.sha256(b"KP1/code" + pub).hexdigest()[:12]
    return f"{h[:4]}-{h[4:8]}-{h[8:]}"


def code_matches(a: str, b: str) -> bool:
    """Constant-time comparison, ignoring case, spaces and dashes."""
    n = lambda s: "".join(c for c in str(s).lower() if c not in " -").encode()
    return hmac.compare_digest(n(a), n(b))


def write_private(path: str, data: bytes):
    """Atomic write (tmp + rename), mode 0600."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), suffix=".tmp")   # mkstemp: mode 0600
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def write_json(path: str, obj):
    write_private(path, json.dumps(obj).encode())


class SoftKeystore:
    """Software stand-in for Android Keystore / StrongBox.

    The private key is only reachable through ecdh() and sign(), mirroring the hardware
    API. On a phone this class is replaced by KeyStore + KeyAgreement inside the secure
    element. On Linux it is a PEM file, so it is only as strong as the file permissions.
    """

    def __init__(self, path: str):
        self.path = path
        if os.path.exists(path):
            with open(path, "rb") as f:
                self._k = serialization.load_pem_private_key(f.read(), None)
        else:
            self._k = ec.generate_private_key(CURVE)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(self._k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                              serialization.NoEncryption()))

    def public_bytes(self) -> bytes:
        return pub_bytes(self._k.public_key())

    def ecdh(self, peer_pub) -> bytes:
        return self._k.exchange(ec.ECDH(), peer_pub)

    def sign(self, data: bytes) -> bytes:
        r, s = decode_dss_signature(self._k.sign(data, ec.ECDSA(hashes.SHA256())))
        return r.to_bytes(32, "big") + s.to_bytes(32, "big")

    def attest(self) -> dict:
        return {"level": "software-emulation", "hardware_backed": False}


def wrap(key: bytes, data: bytes, aad: bytes = b"") -> bytes:
    n = os.urandom(12)
    return n + AESGCM(key).encrypt(n, data, aad)


def unwrap(key: bytes, blob: bytes, aad: bytes = b"") -> bytes:
    return AESGCM(key).decrypt(blob[:12], blob[12:], aad)


def stream_seal(key: bytes, aad: bytes, data: bytes, chunk: int = CHUNK) -> bytes:
    """Chunked AEAD (STREAM construction). The last chunk carries a flag in its nonce,
    so truncation, reordering and chunk splicing all fail authentication."""
    prefix = os.urandom(7)
    a = AESGCM(key)
    n = max(1, -(-len(data) // chunk))
    out = [prefix]
    for i in range(n):
        nonce = prefix + struct.pack(">IB", i, 1 if i == n - 1 else 0)
        out.append(a.encrypt(nonce, data[i * chunk:(i + 1) * chunk], aad))
    return b"".join(out)


def stream_open(key: bytes, aad: bytes, blob: bytes, chunk: int = CHUNK) -> bytes:
    prefix, body = blob[:7], blob[7:]
    step = chunk + 16
    pieces = [body[o:o + step] for o in range(0, len(body), step)]
    if not pieces:
        raise ValueError("empty container body")
    a = AESGCM(key)
    out = []
    for i, p in enumerate(pieces):
        nonce = prefix + struct.pack(">IB", i, 1 if i == len(pieces) - 1 else 0)
        out.append(a.decrypt(nonce, p, aad))
    return b"".join(out)


def capsule_seal(recipient_pub: bytes, plaintext: bytes, aad: bytes, binding: bytes, pad: int = 4096) -> bytes:
    """Key capsule: ephemeral-static ECDH (P-256) + HKDF-SHA256 + AES-GCM, padded so the
    size does not reveal how many segments the recipient holds keys for. `binding` is
    mixed into the key, so the capsule only opens with the right contact secret."""
    eph = ec.generate_private_key(CURVE)
    shared = eph.exchange(ec.ECDH(), load_pub(recipient_pub))
    ek = pub_bytes(eph.public_key())
    key = hkdf(shared + binding, b"KP1/capsule" + ek + aad, 32)
    body = struct.pack(">I", len(plaintext)) + plaintext
    body += b"\0" * ((-len(body)) % pad)
    nonce = os.urandom(12)
    return ek + nonce + AESGCM(key).encrypt(nonce, body, aad)


def capsule_open(ecdh_fn, blob: bytes, aad: bytes, binding: bytes) -> bytes:
    ek, nonce, ct = blob[:65], blob[65:77], blob[77:]
    shared = ecdh_fn(load_pub(ek))
    key = hkdf(shared + binding, b"KP1/capsule" + ek + aad, 32)
    body = AESGCM(key).decrypt(nonce, ct, aad)
    (n,) = struct.unpack(">I", body[:4])
    return body[4:4 + n]


def merkle_root(leaves):
    """RFC 6962 Merkle tree hash over a list of byte strings."""
    def mth(xs):
        if len(xs) == 0:
            return hashlib.sha256(b"").digest()
        if len(xs) == 1:
            return hashlib.sha256(b"\x00" + xs[0]).digest()
        k = 1
        while k * 2 < len(xs):
            k *= 2
        return hashlib.sha256(b"\x01" + mth(xs[:k]) + mth(xs[k:])).digest()
    return mth(list(leaves))
