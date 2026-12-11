import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bench"))
import attacks


def test_attacks_smoke():
    res = attacks.run(seeds=1, seconds=8, recipients=3, only=["reencode_crf30", "noise_sigma5"], log=lambda *_: None)
    assert set(res["summary"]) == {"reencode_crf30", "noise_sigma5"}
    for s in res["summary"].values():
        assert s["trials"] == 1 and s["errors"] == 0 and s["false_accusations"] == 0
    assert res["summary"]["reencode_crf30"]["top1_rate"] == 1.0  # detector alive: leaker ranked first
    assert "| reencode_crf30 |" in attacks.markdown(res)
