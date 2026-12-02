"""Item mentions in generated scenarios must not be a lookup into the catalogue's aliases."""

import json
import random
from pathlib import Path

from molbhav.world import vocab
from molbhav.world.generate import generate

ROOT = Path(__file__).resolve().parents[2]
MAX_OVERLAP = 0.30
import importlib.util

import pytest

needs_piper = pytest.mark.skipif(
    importlib.util.find_spec("piper") is None,
    reason="piper-tts not installed (uv sync --group world)")



def _items():
    return json.loads((ROOT / "world/catalogue.json").read_text())


def test_vocabulary_overlap_with_catalogue_aliases_below_threshold():
    aliases = vocab.catalogue_alias_norms()
    total = hit = 0
    for lang in ("en", "hinglish", "hi", "mr"):
        for it in _items():
            rnd = random.Random(f"{lang}:{it['sku']}")
            for _ in range(20):
                text, _c = vocab.mention(rnd, it, lang)
                total += 1
                hit += vocab.norm(text) in aliases
    assert hit / total < MAX_OVERLAP, f"{hit}/{total} mentions equal a catalogue alias"


@needs_piper
def test_generated_scenarios_overlap_below_threshold(tmp_path):
    aliases = vocab.catalogue_alias_norms()
    ids = generate(21, 16, tmp_path, negotiation=True) + generate(22, 16, tmp_path, prefix="r")
    total = hit = 0
    for sid in ids:
        for lab in json.loads((tmp_path / sid / "labels.json").read_text()):
            total += 1
            hit += vocab.norm(lab["lines"][0]["raw_item"]) in aliases
    assert total >= 60 and hit / total < MAX_OVERLAP, f"{hit}/{total}"


@needs_piper
def test_ambiguous_mentions_are_labelled_unanswerable(tmp_path):
    ids = generate(23, 16, tmp_path, negotiation=True)
    seen_amb = 0
    for sid in ids:
        for lab in json.loads((tmp_path / sid / "labels.json").read_text()):
            line = lab["lines"][0]
            if line["sku"] is None:
                seen_amb += 1
                assert "sku" in lab["must_ask"] and len(lab["candidates"]) > 1
            else:
                assert vocab.candidates({}) and line["sku"] in {i["sku"] for i in _items()}
    assert seen_amb > 0


def test_mention_is_deterministic():
    it = _items()[0]
    assert vocab.mention(random.Random(1), it, "en") == vocab.mention(random.Random(1), it, "en")
