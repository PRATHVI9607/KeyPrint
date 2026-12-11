import os
import subprocess

import numpy as np
import pytest
from cryptography.exceptions import InvalidTag

from keyprint import container, crypto, face, tardos, video
from keyprint.receiver import GateError, Receiver
from keyprint.sender import Sender


# ---------------------------------------------------------------- crypto
def test_stream_roundtrip_and_sizes():
    k = os.urandom(32)
    for n in (0, 1, 1000, 65536, 65537, 200000):
        d = os.urandom(n)
        assert crypto.stream_open(k, b"a", crypto.stream_seal(k, b"a", d)) == d


def test_stream_detects_truncation_reorder_tamper_wrongaad():
    k = os.urandom(32)
    d = os.urandom(65536 * 3 + 10)
    blob = crypto.stream_seal(k, b"a", d)
    step = 65536 + 16
    with pytest.raises(InvalidTag):
        crypto.stream_open(k, b"a", blob[:-step])           # drop last chunk
    with pytest.raises(InvalidTag):
        crypto.stream_open(k, b"a", blob[:-5])               # cut inside a chunk
    t = bytearray(blob); t[100] ^= 1
    with pytest.raises(InvalidTag):
        crypto.stream_open(k, b"a", bytes(t))
    p, body = blob[:7], blob[7:]
    swapped = p + body[step:2 * step] + body[:step] + body[2 * step:]
    with pytest.raises(InvalidTag):
        crypto.stream_open(k, b"a", swapped)                # reorder chunks
    with pytest.raises(InvalidTag):
        crypto.stream_open(k, b"b", blob)                    # wrong associated data


def test_capsule_binding_and_key():
    ks, other = crypto.SoftKeystore("/tmp/kp_t/a.pem"), crypto.SoftKeystore("/tmp/kp_t/b.pem")
    pub = ks.public_bytes()
    blob = crypto.capsule_seal(pub, b"secret", b"vid", b"bind")
    assert crypto.capsule_open(ks.ecdh, blob, b"vid", b"bind") == b"secret"
    with pytest.raises(InvalidTag):
        crypto.capsule_open(ks.ecdh, blob, b"vid", b"other-bind")
    with pytest.raises(InvalidTag):
        crypto.capsule_open(other.ecdh, blob, b"vid", b"bind")
    assert len(crypto.capsule_seal(pub, b"x", b"v", b"b")) == len(crypto.capsule_seal(pub, b"x" * 3000, b"v", b"b"))


def test_signature_and_short_code():
    ks = crypto.SoftKeystore("/tmp/kp_t/s.pem")
    sig = ks.sign(b"data")
    assert crypto.verify_sig(ks.public_bytes(), b"data", sig)
    assert not crypto.verify_sig(ks.public_bytes(), b"datb", sig)
    assert crypto.short_code(ks.public_bytes()) != crypto.short_code(crypto.SoftKeystore("/tmp/kp_t/s2.pem").public_bytes())


def test_merkle_changes_on_any_leaf():
    a = [os.urandom(10) for _ in range(7)]
    r = crypto.merkle_root(a)
    b = list(a); b[3] = os.urandom(10)
    assert crypto.merkle_root(b) != r and crypto.merkle_root(a[:-1]) != r


# ---------------------------------------------------------------- tardos
def test_tardos_innocent_scores_are_standardised():
    rng = np.random.default_rng(1)
    m, trials = 60, 4000
    p = {i: float(rng.uniform(0.05, 0.95)) for i in range(m)}
    y = {i: 2 * int(rng.random() < 0.5) - 1 for i in range(m)}
    z = []
    for _ in range(trials):
        code = {i: int(rng.random() < p[i]) for i in range(m)}
        z.append(sum(tardos.term(code[i], y[i], p[i]) for i in range(m)) / np.sqrt(m))
    assert abs(np.mean(z)) < 0.08 and 0.9 < np.std(z) < 1.1


# ---------------------------------------------------------------- container
def test_append_capsule_keeps_body(tmp_path):
    h = {"video_id": "00", "sig": "00"}
    container.write(str(tmp_path / "f.kpf"), h, b"BODY", [])
    container.append_capsule(str(tmp_path / "f.kpf"), (b"t" * 16, b"s" * 64, b"blob1"))
    container.append_capsule(str(tmp_path / "f.kpf"), (b"u" * 16, b"s" * 64, b"blob22"))
    hh, body, caps, _ = container.read(str(tmp_path / "f.kpf"))
    assert body == b"BODY" and [c[2] for c in caps] == [b"blob1", b"blob22"]


# ---------------------------------------------------------------- end to end (short clip)
@pytest.fixture(scope="module")
def world(tmp_path_factory):
    d = tmp_path_factory.mktemp("w")
    P = lambda *a: str(d.joinpath(*a))
    video.synth_clip(P("c.mp4"), 12)
    asha = Sender(P("asha"))
    info = asha.protect(P("c.mp4"), P("m.kpf"), fraction=1.0)
    ravi, meera = Receiver(P("ravi"), "+91 98450 11111"), Receiver(P("meera"), "+91 98450 22222")
    for r, n in ((ravi, "ravi"), (meera, "meera")):
        r.face.enrol(face.simulated_embedding(n, 0.0))
        r.pin_sender(asha.card(), asha.card()["code"])
    asha.add_contact("Ravi", "+91 98450 11111", ravi.card(), ravi.card()["code"])
    asha.add_contact("Meera", "+91 98450 22222", meera.card(), meera.card()["code"])
    asha.share(P("m.kpf"), "Ravi", P("ravi.kpf"))
    return dict(P=P, asha=asha, ravi=ravi, meera=meera, info=info)


def test_protected_files_are_opaque(world):
    P = world["P"]
    for f in ("m.kpf", "ravi.kpf"):
        assert subprocess.run(["ffprobe", "-v", "error", "-show_format", P(f)], capture_output=True).returncode != 0
        raw = open(P(f), "rb").read()
        for needle in (b"ftyp", b"moov", b"mdat", b"avc1", b"\x00\x00\x00\x01\x67"):
            assert needle not in raw


def test_export_is_smaller_and_hides_dual_positions(world):
    P = world["P"]
    assert os.path.getsize(P("ravi.kpf")) < 0.65 * os.path.getsize(P("m.kpf"))   # one variant, not two
    me = face.simulated_embedding("ravi", .15, 1)
    man = world["ravi"].open(P("ravi.kpf"), me)["manifest"]
    assert "dual" not in man and "blobs" not in man and man["v"] == 2


def test_gates(world):
    P, asha, ravi, meera = world["P"], world["asha"], world["ravi"], world["meera"]
    me = face.simulated_embedding("ravi", .15, 1)
    res = ravi.open(P("ravi.kpf"), me, out_mp4=P("r.mp4"))
    assert res["steps"][-1] == "segments decrypted"
    with pytest.raises(GateError) as e:
        ravi.open(P("ravi.kpf"), face.simulated_embedding("kiran", .15, 3))
    assert e.value.gate == "face"
    with pytest.raises(GateError) as e:
        ravi.open(P("ravi.kpf"), me, live_ok=False)
    assert e.value.gate == "face"
    with pytest.raises(GateError) as e:
        Receiver(P("ravi"), "+91 90000 99999").open(P("ravi.kpf"), me)
    assert e.value.gate == "contact+hardware"
    with pytest.raises(GateError) as e:
        meera.open(P("ravi.kpf"), face.simulated_embedding("meera", .15, 2))   # forwarded file
    assert e.value.gate == "capsule"
    with pytest.raises(ValueError):
        asha.share(P("m.kpf"), "Ravi", P("again.kpf"))                           # duplicate share refused


def test_tamper_and_truncation(world):
    P, ravi = world["P"], world["ravi"]
    me = face.simulated_embedding("ravi", .15, 1)
    raw = bytearray(open(P("ravi.kpf"), "rb").read())
    for pos in (3000, len(raw) // 2):
        t = bytearray(raw); t[pos] ^= 1
        open(P("t.kpf"), "wb").write(t)
        with pytest.raises(GateError) as e:
            ravi.open(P("t.kpf"), me)
        assert e.value.gate in ("container", "header-signature")
    _, _, _, toff = container.read(P("ravi.kpf"))
    open(P("t.kpf"), "wb").write(bytes(raw[:toff - 5000]) + bytes(raw[toff:]))      # cut 5000 body bytes
    with pytest.raises(GateError) as e:
        ravi.open(P("t.kpf"), me)
    assert e.value.gate == "container"
    open(P("t.kpf"), "wb").write(bytes(raw[:len(raw) // 2]))                          # cut the file in half
    with pytest.raises(GateError):
        ravi.open(P("t.kpf"), me)


def test_variant_pattern_differs_and_stream_decodes_clean(world):
    P, asha, ravi, meera = world["P"], world["asha"], world["ravi"], world["meera"]
    me, ma = face.simulated_embedding("ravi", .15, 1), face.simulated_embedding("meera", .15, 2)
    if not os.path.exists(P("meera.kpf")):
        asha.share(P("m.kpf"), "Meera", P("meera.kpf"))
    rr, mm = ravi.open(P("ravi.kpf"), me), meera.open(P("meera.kpf"), ma)
    assert rr["stream"] != mm["stream"]
    rec = asha._record(container.read(P("m.kpf"))[0]["video_id"])[0]["recipients"]
    assert sum(rec["Ravi"]["code"][k] != rec["Meera"]["code"][k] for k in rec["Ravi"]["code"]) >= 2
    p = subprocess.run(["ffmpeg", "-v", "error", "-f", "h264", "-i", "-", "-f", "null", "-"], input=rr["stream"],
                       capture_output=True)
    assert p.returncode == 0 and p.stderr == b""             # spliced stream decodes with no errors
    luma = video.decode_luma(rr["stream"], rr["w"], rr["h"])
    assert len(luma) == rr["segments"] * video.SEG_FRAMES
    assert rr["manifest"]["seg"] == video.SEG_FRAMES


def test_trace_identifies_leaker_after_reencode(world):
    P, asha, ravi = world["P"], world["asha"], world["ravi"]
    ravi.open(P("ravi.kpf"), face.simulated_embedding("ravi", .15, 1), out_mp4=P("rv.mp4"))
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", P("rv.mp4"), "-c:v", "libx264",
                    "-crf", "30", "-preset", "veryfast", P("leak.mp4")], check=True)
    if not os.path.exists(P("meera.kpf")):
        asha.share(P("m.kpf"), "Meera", P("meera.kpf"))
    out = asha.trace(P("m.kpf"), P("leak.mp4"))
    # 12 segments are too few to cross the 1e-6 accusation threshold (needs ~40+); the accusation
    # itself is proven on a 60 s clip in test_app_e2e.py. Here: ranked first, never an innocent.
    assert "Meera" not in out["accused"]
    assert out["ranking"][0]["user"] == "Ravi"
    assert out["ranking"][0]["matched"] > out["ranking"][1]["matched"]


def test_manifest_without_seg_still_opens_and_traces(tmp_path, monkeypatch):
    """Files written before the "seg" field existed: readers fall back to fps frames per segment."""
    import json
    from keyprint import sender
    real = json.dumps
    monkeypatch.setattr(sender.json, "dumps", lambda o, *a, **k: real({x: y for x, y in o.items() if x != "seg"}, *a, **k)
                        if isinstance(o, dict) else real(o, *a, **k))
    P = lambda *a: str(tmp_path.joinpath(*a))
    video.synth_clip(P("c.mp4"), 4)
    asha, ravi = Sender(P("asha")), Receiver(P("ravi"), "+91 98450 11111")
    asha.protect(P("c.mp4"), P("m.kpf"), fraction=1.0, seg_frames=30)
    ravi.face.enrol(face.simulated_embedding("ravi", 0.0))
    ravi.pin_sender(asha.card(), asha.card()["code"])
    asha.add_contact("Ravi", "+91 98450 11111", ravi.card(), ravi.card()["code"])
    asha.share(P("m.kpf"), "Ravi", P("ravi.kpf"))
    rr = ravi.open(P("ravi.kpf"), face.simulated_embedding("ravi", .15, 1), out_mp4=P("rv.mp4"))
    assert "seg" not in rr["manifest"] and rr["segments"] == 4
    assert asha.trace(P("m.kpf"), P("rv.mp4"))["segments_used"] == 4
