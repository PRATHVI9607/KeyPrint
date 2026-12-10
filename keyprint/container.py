"""KPF1 container file.

    magic "KPF1" | u32 hlen | header JSON (plaintext, signed) | u64 blen | body (STREAM AEAD)
    | capsule table | u32 count | u64 table_offset | "KPE1"

Plaintext fields are limited to the header and the capsule table. The body holds the
manifest, the segment list and every segment blob, all inside one authenticated
encryption envelope, so box structure, duration and codec are not visible.
Capsules can be appended later without touching the body.
"""
import hashlib
import json
import struct

MAGIC, END = b"KPF1", b"KPE1"
ENTRY_OVERHEAD = 16 + 64 + 4  # tag, signature, blob length


def canon(header: dict) -> bytes:
    return json.dumps({k: v for k, v in header.items() if k != "sig"}, sort_keys=True, separators=(",", ":")).encode()


def write(path, header: dict, body: bytes, capsules):
    h = json.dumps(header, sort_keys=True).encode()
    with open(path, "wb") as f:
        f.write(MAGIC + struct.pack(">I", len(h)) + h + struct.pack(">Q", len(body)) + body)
        _write_table(f, capsules)


def _write_table(f, capsules):
    off = f.tell()
    for tag, sig, blob in capsules:
        f.write(tag + sig + struct.pack(">I", len(blob)) + blob)
    f.write(struct.pack(">IQ", len(capsules), off) + END)


def hdr_msg(header: dict) -> bytes:
    """What the header signature covers (domain separated)."""
    return b"KP1/hdr" + canon(header)


def cap_msg(header: dict, tag: bytes, blob: bytes) -> bytes:
    """What a capsule signature covers: bound to the header and this copy."""
    return b"KP1/cap" + hashlib.sha256(canon(header)).digest() + bytes.fromhex(header.get("copy_id", "")) + tag + blob


def read(path):
    """Parse a KPF1 file. Every malformation raises ValueError, never anything else."""
    try:
        return _read(path)
    except ValueError:
        raise
    except (struct.error, RecursionError, MemoryError, OverflowError, TypeError, KeyError, IndexError) as e:
        raise ValueError(f"file truncated or damaged: {type(e).__name__}")


def _read(path):
    with open(path, "rb") as f:
        data = f.read()
    size = len(data)
    if size < 8 + 8 + 16 or data[:4] != MAGIC or data[-4:] != END:
        raise ValueError("not a KPF1 file or trailer damaged")
    (hlen,) = struct.unpack(">I", data[4:8])
    if hlen > size - 32:
        raise ValueError("header length exceeds file")
    header = json.loads(data[8:8 + hlen])
    if not isinstance(header, dict):
        raise ValueError("header is not an object")
    o = 8 + hlen
    (blen,) = struct.unpack(">Q", data[o:o + 8])
    body = data[o + 8:o + 8 + blen]
    count, toff = struct.unpack(">IQ", data[-16:-4])
    end = size - 16
    if len(body) != blen or toff != o + 8 + blen or count > (end - toff) // ENTRY_OVERHEAD:
        raise ValueError("lengths do not add up")
    caps, p = [], toff
    for _ in range(count):
        if p + ENTRY_OVERHEAD > end:
            raise ValueError("capsule table truncated")
        tag, sig = data[p:p + 16], data[p + 16:p + 80]
        (n,) = struct.unpack(">I", data[p + 80:p + 84])
        if p + ENTRY_OVERHEAD + n > end:
            raise ValueError("capsule length exceeds file")
        caps.append((tag, sig, data[p + 84:p + 84 + n]))
        p += ENTRY_OVERHEAD + n
    if p != end:
        raise ValueError("trailing bytes after capsule table")
    return header, body, caps, toff


def append_capsule(path, entry):
    header, body, caps, toff = read(path)
    with open(path, "r+b") as f:
        f.seek(toff)
        f.truncate()
        _write_table(f, caps + [entry])
