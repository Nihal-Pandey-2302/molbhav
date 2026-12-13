import collections
import datetime
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "world/scenarios/owner-requests-dev"


def test_sixty_requests_with_expected_parses_and_fifteen_voice():
    rows = json.loads((D / "labels.json").read_text())
    assert len(rows) == 60 and {r["lang"] for r in rows} == {"en", "hinglish", "hi", "mr"}
    assert collections.Counter(r["lang"] for r in rows) == {"en": 15, "hinglish": 15, "hi": 15, "mr": 15}
    skus = {i["sku"] for i in json.loads((ROOT / "world/catalogue.json").read_text())}
    flags = collections.Counter(r["expected"]["flags"][0] for r in rows)
    assert {"vague_date", "nickname", "history", "two_items", "missing_qty", "plain", "price"} <= set(flags)
    today = datetime.date.fromisoformat(rows[0]["today"])
    assert today.strftime("%A") == "Monday"
    for r in rows:
        e = r["expected"]
        for it in e["items"]:
            assert it["sku"] in skus and (it["qty"] is None) == (it["unit"] is None)
        if e["need_by"]:
            assert datetime.date.fromisoformat(e["need_by"]) > today
        if r["expected"]["flags"][0] == "missing_qty":
            assert e["clarify"] == ["qty"] and e["items"][0]["qty"] is None
        if r["expected"]["flags"][0] == "history":
            assert e["needs_history"] and e["items"] == []
        if r["expected"]["flags"][0] == "two_items":
            assert len(e["items"]) == 2
    voice = [r for r in rows if "voice_file" in r]
    assert len(voice) == 15 and all((D / "inputs" / r["voice_file"]).stat().st_size > 1000 for r in voice)
    assert sum(r["tts"]["model"].startswith("hi_IN") for r in voice) == 6  # Hindi voice rows are dev-only licence
