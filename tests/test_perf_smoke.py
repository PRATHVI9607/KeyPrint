import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from bench import perf


def test_perf_smoke(tmp_path):
    out = str(tmp_path)
    perf.run(lengths=[6], repeats=1, ns=[1, 2], outdir=out, work=str(tmp_path / "w"), do_security=False, log=lambda *_: None)
    d = json.load(open(os.path.join(out, "perf.json")))
    s = d["perf"]["6"]["schemes"]
    assert set(s) == set(perf.SCHEMES)
    assert s["KP"]["protect_s"]["median"] > 0 and s["KP"]["tamper_detect_s"] is not None
    assert s["S0"]["tamper_detect_s"] is None
    assert "| KP |" in open(os.path.join(out, "perf.md")).read()
    assert os.path.exists(os.path.join(out, "perf_time_vs_n.svg"))
