import collections
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "world/scenarios/media-dev"


def test_media_fixtures_shape_and_conditions():
    rows = json.loads((D / "labels.json").read_text())
    assert len(rows) == 48 and len({r["msg_id"] for r in rows}) == 48
    k = collections.Counter(r["kind"] for r in rows)
    assert k == {"voice": 20, "photo": 16, "pdf": 12}
    for r in rows:
        assert (D / "inputs" / r["file"]).stat().st_size > 1000 and r["dev_only"] and r["synthetic"]
        assert r["lines"][0]["rate"] is not None
    voice = [r for r in rows if r["kind"] == "voice"]
    hindi = [r for r in voice if r["tts"]["model"].startswith("hi_IN")]
    assert len(hindi) >= 10 and {r["tts"]["model"] for r in hindi} == {"hi_IN-pratham-medium", "hi_IN-priyamvada-medium"}
    assert {r["tts"]["profile"] for r in voice} == {"clear", "phone", "noisy"}
    assert all(r["tts"]["snr_db"] <= 9.01 for r in voice if r["tts"]["profile"] == "noisy")
    assert {r["lang"] for r in rows} == {"hi", "mr", "hinglish", "en"}
    photos = [r for r in rows if r["kind"] == "photo"]
    assert sum(bool(r["condition"].get("crumple")) for r in photos) >= 8
    assert sum(bool(r["condition"].get("forwarded")) for r in photos) >= 8
