import collections
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_intent_labels_balanced():
    rows = json.loads((ROOT / "world/scenarios/intent-labelled/labels.json").read_text())
    c = collections.Counter((r["intent"], r["lang"]) for r in rows)
    assert len(rows) == 72 and all(c[(i, g)] == 3 for i in (
        "quote", "counter", "accept", "refuse", "question", "other")
        for g in ("hi", "mr", "hinglish", "en"))
    assert len({r["msg_id"] for r in rows}) == 72
    assert len({r["text"] for r in rows}) == 72
    assert 0 < sum(r["borderline"] for r in rows) < 12
