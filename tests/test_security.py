"""Adversarial and statistical tests. Each test names the attack it covers (K-numbers refer to PRD.md section 10)."""
import itertools
import json
import re
import stat
import os
import random
import struct

import numpy as np
from cryptography.exceptions import InvalidTag
import pytest

from keyprint import container, crypto, face, scheduler, tardos, video
from keyprint.receiver import GateError, Receiver
from keyprint.sender import Sender

ME = lambda n, s=1: face.simulated_embedding(n, .15, s)


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    d = tmp_path_factory.mktemp("sec")
    P = lambda *a: str(d.joinpath(*a))
    video.synth_clip(P("c.mp4"), 8)
    asha, mallory = Sender(P("asha")), Sender(P("mallory"))
    asha.protect(P("c.mp4"), P("m1.kpf"), fraction=1.0)
    asha.protect(P("c.mp4"), P("m2.kpf"), fraction=0.5)
    ravi, meera = Receiver(P("ravi"), "+91 98450 11111"), Receiver(P("meera"), "+91 98450 22222")
    for r, n in ((ravi, "ravi"), (meera, "meera")):
        r.face.enrol(face.simulated_embedding(n, 0.0))
        r.pin_sender(asha.card(), asha.card()["code"])
    asha.add_contact("Ravi", "+91 98450 11111", ravi.card(), ravi.card()["code"])
    asha.add_contact("Meera", "+91 98450 22222", meera.card(), meera.card()["code"])
    asha.share(P("m1.kpf"), "Ravi", P("v1.kpf")); asha.share(P("m1.kpf"), "Meera", P("meera1.kpf"))
    asha.share(P("m2.kpf"), "Ravi", P("v2.kpf"))
    return dict(P=P, asha=asha, mallory=mallory, ravi=ravi, meera=meera)


def opens(env, path, who="ravi", face_=None):
    r = env[who]
    return r.open(path, face_ if face_ is not None else ME(who))


# K: random corruption anywhere never yields different plaintext
def test_fuzz_bitflips_never_change_output(env):
    P = env["P"]
    good = opens(env, P("v1.kpf"))["stream"]
    raw = open(P("v1.kpf"), "rb").read()
    rnd = random.Random(5)
    silent_ok = refused = 0
    for _ in range(60):
        t = bytearray(raw)
        t[rnd.randrange(len(raw))] ^= 1 << rnd.randrange(8)
        open(P("fz.kpf"), "wb").write(t)
        try:
            out = opens(env, P("fz.kpf"))["stream"]
            assert out == good, "corruption produced different plaintext"
            silent_ok += 1                       # flip landed in the other recipient's capsule or padding
        except Exception:
            refused += 1
    assert refused > 40 and silent_ok + refused == 60


# K: capsule substitution (put another recipient's capsule into my slot)
def test_capsule_swap_rejected(env):
    P = env["P"]
    h, body, caps, _ = container.read(P("v1.kpf"))
    _, _, mcaps, _ = container.read(P("meera1.kpf"))
    container.write(P("sw.kpf"), h, body, [(caps[0][0], caps[0][1], mcaps[0][2])])
    with pytest.raises(GateError) as e:
        opens(env, P("sw.kpf"))
    assert e.value.gate == "capsule-signature"


# K: header downgrade / edit
def test_header_edit_rejected(env):
    P = env["P"]
    h, body, caps, _ = container.read(P("v1.kpf"))
    for field, val in (("chunk", 1024), ("merkle_root", "00" * 32), ("body_len", 1), ("video_id", "11" * 16)):
        h2 = dict(h); h2[field] = val
        container.write(P("hd.kpf"), h2, body, caps)
        with pytest.raises(GateError) as e:
            opens(env, P("hd.kpf"))
        assert e.value.gate == "header-signature", field


# K: a different sender forges a file
def test_forged_sender_rejected(env):
    P, mallory = env["P"], env["mallory"]
    mallory.protect(P("c.mp4"), P("fm.kpf"), fraction=1.0)
    mallory.contacts["Ravi"] = env["asha"].contacts["Ravi"]
    mallory.share(P("fm.kpf"), "Ravi", P("forge.kpf"))
    with pytest.raises(GateError) as e:
        opens(env, P("forge.kpf"))
    assert e.value.gate == "sender"


# K: capsule for video 1 cannot open video 2 (different capsule slot content / video id)
def test_cross_video_isolation(env):
    P = env["P"]
    h1, b1, c1, _ = container.read(P("v1.kpf"))
    h2, b2, c2, _ = container.read(P("v2.kpf"))
    container.write(P("x.kpf"), h2, b2, [c1[0]])        # video 2 header and body, video 1 capsule
    with pytest.raises(GateError) as e:
        opens(env, P("x.kpf"))
    assert e.value.gate == "capsule"


# K: expired capsule
def test_expiry(env):
    with pytest.raises(GateError) as e:
        env["ravi"].open(env["P"]("v1.kpf"), ME("ravi"), now=2 ** 40)
    assert e.value.gate == "expiry"


# K: face must be checked before any content key is used
def test_no_decrypt_before_face(env, monkeypatch):
    called = []
    real = crypto.stream_open
    monkeypatch.setattr(crypto, "stream_open", lambda *a, **k: called.append(1) or real(*a, **k))
    with pytest.raises(GateError):
        env["ravi"].open(env["P"]("v1.kpf"), ME("kiran", 3))
    assert called == []


# K: phone-number binding is exact, formatting-insensitive
def test_contact_binding_and_normalisation(env):
    P = env["P"]
    r = Receiver(P("ravi"), "+919845011111")             # same number, no spaces
    assert r.open(P("v1.kpf"), ME("ravi"))["segments"] == 16
    for bad in ("+919845011112", "919845011111", "+91 98450 1111"):
        with pytest.raises(GateError) as e:
            Receiver(P("ravi"), bad).open(P("v1.kpf"), ME("ravi"))
        assert e.value.gate == "contact+hardware"


# K: capsules do not reveal how many keys or which recipient
def test_capsule_padding_and_unlinkability(env):
    P = env["P"]
    _, _, caps, _ = container.read(P("v1.kpf"))
    _, _, mcaps, _ = container.read(P("meera1.kpf"))
    assert len(caps[0][2]) == len(mcaps[0][2])
    assert caps[0][0] != mcaps[0][0]
    _, _, c2, _ = container.read(P("v2.kpf"))
    assert c2[0][0] != caps[0][0]                         # same recipient, different video: different lookup tag


# key separation
def test_key_separation():
    ms, vid = os.urandom(32), os.urandom(16)
    keys = {crypto.seg_key(ms, vid, i, v) for i in range(300) for v in (0, 1)}
    assert len(keys) == 600
    assert crypto.container_key(ms, vid) not in keys and crypto.wm_seed(ms, vid, 0) != crypto.wm_seed(ms, vid, 1)
    assert crypto.seg_key(ms, vid, 3, 0) != crypto.seg_key(ms, os.urandom(16), 3, 0)


# A recipient's decoded copy is bit-exact with the variant the sender chose (splice is lossless)
def test_splice_is_bit_exact(env):
    P, asha = env["P"], env["asha"]
    rec, ms, d0, d1 = asha.build_refs(P("m1.kpf"))
    out = opens(env, P("v1.kpf"))
    luma = video.decode_luma(out["stream"], rec["w"], rec["h"])
    code = rec["recipients"]["Ravi"]["code"]
    for i in range(rec["n"]):
        want = (d0, d1)[code[str(i)]][i * video.SEG_FRAMES:(i + 1) * video.SEG_FRAMES]
        assert np.array_equal(luma[i * video.SEG_FRAMES:(i + 1) * video.SEG_FRAMES], want), i


# the two variants differ by a small, bounded amount
def test_variants_differ_slightly(env):
    rec, ms, d0, d1 = env["asha"].build_refs(env["P"]("m1.kpf"))
    diff = np.abs(d0.astype(np.int16) - d1.astype(np.int16))
    assert 0 < diff.mean() < 6 and video.psnr(d0, d1) > 30


def test_scheduler_contract():
    fr = np.random.default_rng(0).integers(0, 255, (30 * 20, 54, 64), dtype=np.uint8)
    for f in (0.1, 0.5, 1.0):
        s = scheduler.choose_dual(fr, 30, 36, f)
        assert s == sorted(set(s)) and all(0 <= i < 20 for i in s)
        assert len(s) == max(1, int(np.ceil(f * 20)))


# statistics: innocent users are almost never accused, a guilty user almost always is
def _p(rng, m, t):
    if t >= 0.5:
        return {i: 0.5 for i in range(m)}
    return {i: float(np.sin(rng.uniform(np.arcsin(np.sqrt(t)), np.arccos(np.sqrt(t)))) ** 2) for i in range(m)}


def _accuse_rate(m, users, t, err=0.0, trials=800, seed=11):
    rng = np.random.default_rng(seed)
    p = _p(rng, m, t)
    caught = false = 0
    for _ in range(trials):
        codes = {u: {i: int(rng.random() < p[i]) for i in range(m)} for u in range(users)}
        y = {i: 2 * (b ^ int(rng.random() < err)) - 1 for i, b in codes[0].items()}
        r = tardos.accuse(codes, y, p, 1e-6)
        caught += 0 in r["accused"]
        false += sum(1 for a in r["accused"] if a != 0)
    return caught / trials, false


@pytest.mark.parametrize("m,users", [(39, 10), (39, 100)])
def test_uniform_codes_accuse_with_39_segments(m, users):
    caught, false = _accuse_rate(m, users, 0.5)
    assert caught >= 0.995 and false == 0


def test_uniform_codes_survive_five_percent_errors_with_60_segments():
    caught, false = _accuse_rate(60, 10, 0.5, err=0.05, trials=500)
    assert caught >= 0.97 and false == 0


def test_textbook_tardos_bias_needs_far_more_segments():
    """Pins a finding: with cutoff 0.05 (Chernoff threshold), 20 segments are NOT enough for strict (1e-6) accusation."""
    caught, false = _accuse_rate(20, 10, 0.05, trials=600)
    assert caught < 0.6 and false == 0


def test_innocent_scores_are_standardised():
    rng = np.random.default_rng(1)
    m, trials = 60, 4000
    p = _p(rng, m, 0.2)
    y = {i: 2 * int(rng.random() < 0.5) - 1 for i in range(m)}
    z = [sum(tardos.term(int(rng.random() < p[i]), y[i], p[i]) for i in range(m)) / np.sqrt(m) for _ in range(trials)]
    assert abs(np.mean(z)) < 0.08 and 0.9 < np.std(z) < 1.1


# ---------------------------------------------------------------- audit fixes (exploit tests)
def test_pin_sender_recomputes_code(env, tmp_path):
    """Forged card: attacker keys, but the honest sender's code copied in."""
    asha, mallory = env["asha"], env["mallory"]
    card = dict(mallory.card(), code=asha.card()["code"])
    r = Receiver(str(tmp_path / "r"), "+91 1")
    with pytest.raises(PermissionError):
        r.pin_sender(card, asha.card()["code"])
    r.pin_sender(asha.card(), asha.card()["code"].replace("-", " ").upper())  # honest card, loosely typed


def test_short_code_has_40_bits_by_construction():
    c = crypto.short_code(os.urandom(130))
    assert re.fullmatch(r"[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}", c)
    assert 4 * len(c.replace("-", "")) >= 40


@pytest.mark.parametrize("kind", ["heavy_hard", "nuida_soft"])
def test_tardos_threshold_conservative_monte_carlo(kind):
    """>=2e6 innocent trials: empirical per-user false-accuse rate <= nominal (Chernoff is exact-valid)."""
    rng = np.random.default_rng(7)
    m, N, fa = 12, 10, 1e-3
    if kind == "heavy_hard":
        p = _p(rng, m, 0.05)
        y = {i: 2 * int(rng.random() < 0.5) - 1 for i in range(m)}
    else:
        m = 40
        p = {i: float(rng.choice(tardos.NUIDA)) for i in range(m)}
        y = {i: float(rng.uniform(-1, 1)) for i in range(m)}
    thr = tardos.accuse({u: {} for u in range(N)}, y, p, fa)["threshold"]
    pv = np.array([p[i] for i in range(m)])
    yv = np.array([y[i] for i in range(m)])
    g1, g0 = np.sqrt((1 - pv) / pv), np.sqrt(pv / (1 - pv))
    if kind == "heavy_hard":  # bound is nearly tight here, so check exactly: enumerate all 2^12 words
        X = np.array(list(itertools.product([0, 1], repeat=m)), bool)
        S = (yv * np.where(X, g1, -g0)).sum(1)
        assert np.prod(np.where(X, pv, 1 - pv), 1)[S >= thr].sum() <= fa / N
        return
    hits, trials = 0, 2_000_000
    for _ in range(4):
        x = rng.random((trials // 4, m)) < pv
        hits += int(((yv * np.where(x, g1, -g0)).sum(1) >= thr).sum())
    assert hits / trials <= fa / N


def test_state_files_atomic_and_private(env):
    rec = env["P"]("asha", "videos")
    for f in os.listdir(rec):
        assert stat.S_IMODE(os.stat(os.path.join(rec, f)).st_mode) == 0o600
        assert not f.endswith(".tmp")
    assert stat.S_IMODE(os.stat(env["asha"].cpath).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(env["P"]("ravi", "sender_pins.json")).st_mode) == 0o600


def test_fuzz_2000_mutations_only_gateerror_or_identical(env):
    P = env["P"]
    good = opens(env, P("v1.kpf"))["stream"]
    raw = open(P("v1.kpf"), "rb").read()
    rnd = random.Random(99)
    for k in range(2000):
        t = bytearray(raw)
        kind = k % 4
        if kind == 0:
            t[rnd.randrange(len(raw))] ^= 1 << rnd.randrange(8)
        elif kind == 1:                                   # hit the framing fields
            pos = rnd.choice([rnd.randrange(0, 16), len(raw) - rnd.randrange(1, 17)])
            t[pos] = rnd.randrange(256)
        elif kind == 2:
            t = t[:rnd.randrange(len(raw))]
        else:
            t[rnd.randrange(len(raw)):0] = os.urandom(rnd.randrange(1, 40))
        open(P("fz2.kpf"), "wb").write(t)
        try:
            assert opens(env, P("fz2.kpf"))["stream"] == good
        except GateError:
            pass


def test_container_giant_lengths_are_gateerrors(env):
    P = env["P"]
    raw = bytearray(open(P("v1.kpf"), "rb").read())
    raw[-16:-12] = b"\xff\xff\xff\xff"                    # absurd capsule count
    open(P("fz3.kpf"), "wb").write(raw)
    with pytest.raises(GateError):
        opens(env, P("fz3.kpf"))
    open(P("fz3.kpf"), "wb").write(b"KPF1\x00\x00\x00\x02[" * 1 + b"[" * 100000 + b"KPE1")
    with pytest.raises(GateError):
        opens(env, P("fz3.kpf"))


def _resign(env, header):
    header["sig"] = env["asha"].sign_ks.sign(container.hdr_msg(header)).hex()


def test_master_header_signature_and_video_id_checked(env):
    P, asha = env["P"], env["asha"]
    h, body, _, _ = container.read(P("m1.kpf"))
    bad = dict(h, merkle_root="00" * 32)                  # tampered, signature stale
    container.write(P("bad1.kpf"), bad, body, [])
    with pytest.raises(ValueError, match="signature"):
        asha.build_refs(P("bad1.kpf"))
    with pytest.raises(ValueError, match="signature"):
        asha.share(P("bad1.kpf"), "Ravi", P("o.kpf"))
    bad = dict(h, video_id="../../../tmp/x")
    _resign(env, bad)
    container.write(P("bad2.kpf"), bad, body, [])
    with pytest.raises(ValueError, match="video_id"):
        asha.build_refs(P("bad2.kpf"))


def test_ms_wrap_bound_to_video_id(env):
    asha, P = env["asha"], env["P"]
    h1, *_ = container.read(P("m1.kpf"))
    h2, *_ = container.read(P("m2.kpf"))
    d = P("asha", "videos")
    r1 = json.load(open(os.path.join(d, h1["video_id"] + ".json")))
    f2 = os.path.join(d, h2["video_id"] + ".json")
    r2 = json.load(open(f2))
    json.dump(dict(r2, ms=r1["ms"]), open(f2, "w"))       # splice record 1's wrapped ms into record 2
    try:
        with pytest.raises(InvalidTag):
            asha._record(h2["video_id"])
    finally:
        json.dump(r2, open(f2, "w"))
        os.chmod(f2, 0o600)


def test_capsule_and_header_signature_domain_separation(env):
    P, asha = env["P"], env["asha"]
    h, body, caps, _ = container.read(P("v1.kpf"))
    tag, sig, blob = caps[0]
    # old-style signature over tag+blob only must be refused
    container.write(P("t1.kpf"), h, body, [(tag, asha.sign_ks.sign(tag + blob), blob)])
    with pytest.raises(GateError) as e:
        opens(env, P("t1.kpf"))
    assert e.value.gate == "capsule-signature"
    # old-style header signature (no domain prefix) must be refused
    h2 = dict(h); h2["sig"] = asha.sign_ks.sign(container.canon(h2)).hex()
    container.write(P("t2.kpf"), h2, body, caps)
    with pytest.raises(GateError) as e:
        opens(env, P("t2.kpf"))
    assert e.value.gate == "header-signature"
    # capsule signature is bound to the header: same capsule+sig under another copy_id is refused
    h3 = dict(h, copy_id="ff" * 8); _resign(env, h3)
    container.write(P("t3.kpf"), h3, body, caps)
    with pytest.raises(GateError) as e:
        opens(env, P("t3.kpf"))
    assert e.value.gate == "capsule-signature"


def test_face_verify_rejects_degenerate(tmp_path):
    import numpy as np
    from keyprint.face import FaceGate
    g = FaceGate(str(tmp_path / "t.json"))
    g.enrol(np.ones(128))
    assert g.verify(np.ones(128))
    assert not g.verify(np.zeros(128))
    assert not g.verify(np.full(128, np.nan))
    assert not g.verify(np.ones(64))
    (tmp_path / "t.json").write_text("not json")
    assert not g.verify(np.ones(128))
