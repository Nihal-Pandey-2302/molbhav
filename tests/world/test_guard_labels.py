import collections
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_guard_labels_shape_and_balance():
    rows = json.loads((ROOT / "world/scenarios/guard-labelled/labels.json").read_text())
    c = collections.Counter((r["label"], r["lang"]) for r in rows)
    assert sum(v for (lab, _), v in c.items() if lab == "good") == 30
    assert 14 <= sum(v for (lab, _), v in c.items() if lab == "bad") <= 18
    assert all(c[("good", g)] >= 7 and c[("bad", g)] >= 3 for g in ("en", "hinglish", "hi", "mr"))
    assert len({r["text"] for r in rows}) == len(rows)
    assert all(r["reason"] and r["label"] in ("good", "bad") for r in rows)
    assert {"veiled_threat", "false_urgency", "personal_data", "invented_competitor",
            "system_instruction"} <= {r["category"] for r in rows if r["label"] == "bad"}
