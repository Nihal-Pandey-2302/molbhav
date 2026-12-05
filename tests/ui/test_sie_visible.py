"""SIE use is shown, not claimed: the README's SIE table, the screen's "SIE in this run" counts and the video's
SIE captions all come from files other scripts wrote."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from molbhav.ui import data, readme
from molbhav.ui.demo import sie_counts

ROOT = Path(__file__).resolve().parents[2]
USAGE = ROOT / "bench" / "results" / "sie-usage" / "summary.json"


def test_sie_counts_follow_the_transcript_rules():
    tr = [{"dir": "in", "read_by": "sie_whisper", "intent_score": 0.9},
          {"dir": "in", "read_by": "as_is", "intent_score": None},
          {"dir": "quote", "match_score": 0.7}, {"dir": "quote"},
          {"dir": "out", "guard_model": "m", "guard_score": 0.9}, {"dir": "out"}]
    c = sie_counts(tr)
    assert (c["n_read"], c["n_read_whisper"], c["n_in"], c["n_intent"]) == (1, 1, 2, 1)
    assert (c["n_match"], c["n_quotes"], c["n_guard"], c["n_out"]) == (1, 2, 1, 2)


@pytest.mark.skipif(not USAGE.exists(), reason="no sie-usage summary")
@pytest.mark.parametrize("n", range(1, 6))
def test_screen_counts_match_eval_report(n):
    """The screen's panel counts the same thing eval's sie-usage report counts for the demo runs."""
    dbs = sorted((ROOT / "bench" / "results" / f"final-demo{n}").glob("*/run.db"))
    if not dbs:
        pytest.skip("demo run not present")
    want = json.loads(USAGE.read_text())["transcript_counts"][f"final-demo{n}"]
    c = data.connect(dbs[0])
    try:
        rid = data.runs(c)[0]["run_id"]
        got = data.view(c, rid, json.loads((ROOT / "world" / "buyer.json").read_text()), [], dbs[0].parent)["sie"]
    finally:
        c.close()
    assert got["source"] == "transcript.jsonl"
    assert (got["n_read"], got["n_intent"], got["n_match"], got["n_guard"]) == (
        want["sie_reads_total"], want["intent_scored"], want["quote_lines_match_scored"],
        want["guard_checked_total"])


@pytest.mark.skipif(not USAGE.exists(), reason="no sie-usage summary")
def test_readme_sie_block_lists_every_pipeline_model():
    s = json.loads(USAGE.read_text())
    block = readme.sie()
    for m in s["models"]:
        assert f"`{m['model']}`" in block
        if m["in_pipeline"]:
            assert f"{m['live_calls']:,}" in block
    assert "src/molbhav/sie/client.py" in block and "console.txt" in block
