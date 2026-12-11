"""Frontend + backend end to end: drives the real Streamlit UI (app.py) with button clicks."""
import os

import pytest
from streamlit.testing.v1 import AppTest

APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app.py")


def _btn(at, label):
    return next(b for b in at.button if b.label.startswith(label))


def _text(at):
    return " ".join([m.value for m in at.markdown] + [e.value for e in at.error] + [s.value for s in at.success]
                    + [w.value for w in at.warning])


def _go(at, page):
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception


def _enrol(at, name, number, swap=False):
    at.text_input[0].set_value(name)
    at.text_input[1].set_value(number)
    at.radio(key="enrol_src").set_value("Simulated")
    at.checkbox[0].set_value(swap)
    _btn(at, "Enrol").click().run(timeout=300)
    assert not at.exception


def test_full_ui_flow(tmp_path, monkeypatch):
    monkeypatch.setenv("KEYPRINT_STATE_DIR", str(tmp_path / "state"))
    at = AppTest.from_file(os.path.abspath(APP), default_timeout=300).run()
    assert not at.exception

    # 1 protect (built-in clip, default slider = strict 1.0)
    _go(at, "1 · Protect")
    assert at.slider[0].value == 1.0
    _btn(at, "Protect video").click().run(timeout=300)
    assert not at.exception and "Protected." in _text(at)

    # 2 enrol
    _go(at, "2 · Enrol")
    _enrol(at, "Ravi", "+91 98450 11111")
    assert "Ravi enrolled" in _text(at)
    _enrol(at, "Meera", "+91 98450 22222")
    assert "Meera enrolled" in _text(at)
    _enrol(at, "Mallory", "+91 98450 33333", swap=True)          # key swapped in transit: codes differ
    assert "Refused" in _text(at) and "enrolled." not in _text(at).replace("Meera enrolled.", "")

    # 3 share
    _go(at, "3 · Share")
    for who in ("Ravi", "Meera"):
        assert "Mallory" not in at.selectbox[0].options
        at.selectbox[0].set_value(who).run()
        _btn(at, "Export file for " + who).click().run(timeout=300)
        assert not at.exception, at.exception
        assert f"{who}.kpf created" in _text(at), ([s.value for s in at.success], [w.value for w in at.warning], [e.value for e in at.error])

    # 4 open: owner passes all 7 gates, other phone refused at the capsule gate
    _go(at, "4 · Open")
    sel = {s.label: s for s in at.selectbox}
    sel["File received"].set_value("Ravi.kpf")
    sel["Opened on whose phone"].set_value("Ravi").run()
    at.text_input[0].set_value("+91 98450 11111")
    _btn(at, "Open video").click().run(timeout=300)
    assert not at.exception and "All gates passed" in _text(at) and "⛔" not in _text(at)
    sel = {s.label: s for s in at.selectbox}
    sel["Opened on whose phone"].set_value("Meera").run()
    at.text_input[0].set_value("+91 98450 22222")
    _btn(at, "Open video").click().run(timeout=300)
    t = _text(at)
    assert "All gates passed" not in t and "⛔ Own capsule found" in t and "✅ Header signature" in t
    assert "⛔ Face match" not in t

    # 5 attacks
    _go(at, "5 · Attacks")
    _btn(at, "Run all attacks").click().run(timeout=300)
    rows = at.table[0].value
    atk, ctl = rows[~rows["Attack"].str.startswith("Control")], rows[rows["Attack"].str.startswith("Control")]
    assert len(atk) == 8 and (atk["Result"] == "⛔ refused").all()
    assert len(ctl) == 1 and ctl["Result"].iloc[0] == "✅ opened"

    # 6 leak & trace Ravi, CRF 30
    _go(at, "6 · Leak & trace")
    at.selectbox[0].set_value("Ravi")
    at.selectbox[1].set_value("Re-encode at lower quality (CRF 30)")
    _btn(at, "Leak and trace").click().run(timeout=600)
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Accused"] == "Ravi" and metrics["Actually leaked by"] == "Ravi"
