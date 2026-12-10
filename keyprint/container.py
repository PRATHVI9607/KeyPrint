"""KPF1 container file.

    magic "KPF1" | u32 hlen | header JSON (plaintext, signed) | u64 blen | body (STREAM AEAD)
    | capsule table | u32 count | u64 table_offset | "KPE1"

Plaintext fields are limited to the header and the capsule table. The body holds the
manifest, the segment list and every segment blob, all inside one authenticated
encryption envelope, so box structure, duration and codec are not visible.
Capsules can be appended later without touching the body.
"""
import json
import struct

MAGIC, END = b"KPF1", b"KPE1"
ENTRY_FIXED = 16 + 64 + 4  # tag, signature, blob length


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


def read(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] != MAGIC or data[-4:] != END:
        raise ValueError("not a KPF1 file or trailer damaged")
    try:
        (hlen,) = struct.unpack(">I", data[4:8])
        header = json.loads(data[8:8 + hlen])
        o = 8 + hlen
        (blen,) = struct.unpack(">Q", data[o:o + 8])
        body = data[o + 8:o + 8 + blen]
        count, toff = struct.unpack(">IQ", data[-16:-4])
        if len(body) != blen or toff != o + 8 + blen:
            raise ValueError("lengths do not add up")
    except (struct.error, ValueError, KeyError) as e:
        raise ValueError(f"file truncated or damaged: {e}")
    caps, p = [], toff
    for _ in range(count):
        tag, sig = data[p:p + 16], data[p + 16:p + 80]
        (n,) = struct.unpack(">I", data[p + 80:p + 84])
        caps.append((tag, sig, data[p + 84:p + 84 + n]))
        p += 84 + n
    return header, body, caps, toff


def append_capsule(path, entry):
    header, body, caps, toff = read(path)
    with open(path, "r+b") as f:
        f.seek(toff)
        f.truncate()
        _write_table(f, caps + [entry])
