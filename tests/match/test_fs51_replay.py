"""FS51: replay the stored live probe run (bench/results/fs51-2026-12-14/results.json) through the new post-rank rules, offline.
The reranker scores are as recorded; only `_underspecified` / `_shares_word` are new. Zero previously-correct answers may flip."""

import json
from pathlib import Path

import numpy as np
import pytest

from molbhav.intake.dev_eval import load_catalogue
from molbhav.match import Matcher

RES = Path("bench/results/fs51-2026-12-14/results.json")


class Fake:
    def encode(self, model, texts, **kw):
        return [{"dense": np.ones(4, dtype=np.float32)} for _ in texts] if not isinstance(texts, str) else {"dense": np.ones(4)}


@pytest.fixture(scope="module")
def matcher(tmp_path_factory, monkeypatch_module=None):
    import os

    os.environ["MOLBHAV_EMBED_CACHE"] = "off"
    return Matcher(load_catalogue(), Fake())


def _replay(m, row):
    """What the recorded answer becomes under the new rules (same scores, same top item)."""
    if row["got"] is None:
        return None
    if row["reason"] == "matched on size and name" and not m._shares_word(row["text"], row["got"]):
        return None
    return None if m._underspecified(row["text"]) else row["got"]


@pytest.mark.skipif(not RES.exists(), reason="no stored probe run")
def test_no_correct_answer_flips_and_the_wrong_ones_ask(matcher):
    rows = json.loads(RES.read_text())["rows"]
    flipped = [r["text"] for r in rows if r["got"] is not None and r["ok"] and _replay(matcher, r) != r["got"]]
    assert flipped == []
    for text in ("अल्ट्राटेक सिमेंट", "sand", "plywood 18 mm"):
        row = next(r for r in rows if r["text"] == text)
        assert _replay(matcher, row) is None, text


def test_rules_on_their_own(matcher):
    assert matcher._underspecified("sand") and matcher._underspecified("ultratech cement")
    assert matcher._underspecified("अल्ट्राटेक सिमेंट")
    assert not matcher._underspecified("ultratech ppc") and not matcher._underspecified("ultra tech 53 grade")
    assert not matcher._underspecified("acc cement")  # ACC sells one item
    assert not matcher._underspecified("m sand") and not matcher._underspecified("river sand")
    assert not matcher._shares_word("plywood 18 mm", "WIRE-BIND-18G")
    assert matcher._shares_word("sariya 12", "TMT-12-FE500D") and matcher._shares_word("ultratek ppc", "CEM-ULTRATECH-PPC")
