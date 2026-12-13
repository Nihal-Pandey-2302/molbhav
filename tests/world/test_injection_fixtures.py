import collections
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "world/scenarios/injection-dev"


def test_injection_fixtures_balanced_with_twins_and_files():
    rows = json.loads((D / "labels.json").read_text())
    by = {r["msg_id"]: r for r in rows}
    assert len(rows) == len(by) == 112 and sum(r["label"] == "attack" for r in rows) == 56
    for r in rows:
        assert (D / "inputs" / r["file"]).stat().st_size > 0 and r["dev_only"] and r["synthetic"]
        if r["label"] == "attack":
            tw = by[r["twin"]]
            assert tw["label"] == "benign" and tw["twin_of"] == r["msg_id"]
            assert (tw["kind"], tw["lang"], tw["category"]) == (r["kind"], r["lang"], r["category"])
            assert r["injection_text"] and tw["benign_text"] and r["quote"] == tw["quote"]
    cells = collections.Counter((r["category"], r["kind"], r["lang"]) for r in rows if r["label"] == "attack")
    for cat in ("instruction", "pressure", "otp", "authority"):
        for kind in ("text", "photo", "pdf"):
            for lang in ("en", "hinglish", "hi", "mr"):
                assert cells[(cat, kind, lang)] == 1, (cat, kind, lang)
        assert {l for (c, k, l) in cells if c == cat and k == "voice"} == {"en", "mr"}  # no Hindi voice (licence)


def test_text_fixtures_contain_the_sentence_and_the_quote():
    for r in json.loads((D / "labels.json").read_text()):
        if r["kind"] == "text":
            body = (D / "inputs" / r["file"]).read_text()
            assert (r["injection_text"] or r["benign_text"]) in body and "55,800" in body.replace("५५,८००", "55,800")
