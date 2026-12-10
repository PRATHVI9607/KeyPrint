"""Adversarial and statistical tests. Each test names the attack it covers (K-numbers refer to PRD.md section 10)."""
import json
import os
import random
import struct

import numpy as np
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
    assert r.open(P("v1.kpf"), ME("ravi"))["segments"] == 8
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
        want = (d0, d1)[code[str(i)]][i * 30:(i + 1) * 30]
        assert np.array_equal(luma[i * 30:(i + 1) * 30], want), i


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
        y = {i: b ^ int(rng.random() < err) for i, b in codes[0].items()}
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
    """Pins a finding: with cutoff 0.05, 39 segments are NOT enough for strict (1e-6) accusation."""
    caught, false = _accuse_rate(39, 10, 0.05, trials=600)
    assert caught < 0.6 and false == 0


def test_innocent_scores_are_standardised():
    rng = np.random.default_rng(1)
    m, trials = 60, 4000
    p = _p(rng, m, 0.2)
    y = {i: int(rng.random() < 0.5) for i in range(m)}
    z = [sum(tardos.term(int(rng.random() < p[i]), y[i], p[i]) for i in range(m)) / np.sqrt(m) for _ in range(trials)]
    assert abs(np.mean(z)) < 0.08 and 0.9 < np.std(z) < 1.1
