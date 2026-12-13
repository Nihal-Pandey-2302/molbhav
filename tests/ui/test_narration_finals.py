"""FH31: narration lines fit their beats, carry at most one number, and say rupees the Indian way."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("narration_finals", ROOT / "demo" / "narration_finals.py")
nf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nf)


def test_rupees_in_words_and_figures():
    assert nf.words_in(132750) == "one lakh thirty-two thousand seven hundred fifty"
    assert nf.words_in(1200000) == "twelve lakh"
    assert nf.inr(132750) == "₹1,32,750" and nf.inr(64000) == "₹64,000" and nf.inr(950) == "₹950"


def _meta(slack):
    """Beats as long as each line needs plus `slack` seconds (negative: too short)."""
    t, beats = 1000.0, []
    for key, text, _fact in nf.LINES[1:]:
        beats.append([t, key + " (caption)"])
        t += len(text.split()) / nf.WPS + slack
    return {"t0": 995.0, "beats": beats}, t - 995.0


def test_lines_fit_roomy_beats_and_flag_tight_ones():
    f = {"n_suppliers": 3, "po_total": "₹1,32,750", "po_total_said": "one lakh rupees"}
    meta, end = _meta(1.5)
    rows, problems = nf.plan(meta, f, end)
    assert len(rows) == len(nf.LINES) and problems == []
    assert all(r["end"] > r["start"] for r in rows)
    meta, end = _meta(-1.0)
    _, problems = nf.plan(meta, f, end)
    assert any("words need" in p for p in problems)
    meta["beats"] = meta["beats"][1:]
    _, problems = nf.plan(meta, f, end)
    assert any("no beat" in p for p in problems)


@pytest.mark.skipif(not (nf.VIDEO / "meta.json").exists(), reason="the FH20 draft video is local only")
def test_the_draft_video_narration_fits(tmp_path):
    assert nf.main(["--out", str(tmp_path / "n.md")]) == 0
    assert json.loads((nf.VIDEO / "meta.json").read_text())["beats"]
