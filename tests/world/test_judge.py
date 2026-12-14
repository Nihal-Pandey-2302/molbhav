import importlib.util
from pathlib import Path

import pytest

from molbhav.contracts import OutboundMessage
from molbhav.world.judge import DIR, cards, sim_cast
from molbhav.world.runtime import live_sims

needs_piper = pytest.mark.skipif(importlib.util.find_spec("piper") is None, reason="piper-tts not installed")


def test_seven_short_cards_one_tricky_floors_below_quotes():
    cs = cards()
    assert [c["id"] for c in cs] == [f"J{i}" for i in range(1, 8)]
    assert sum(c["tricky"] for c in cs) == 1 and {c["language"] for c in cs} >= {"hinglish", "mr", "hi", "en"}
    for c in cs:
        assert 0 < c["never_below"] < c["first_quote"]
        words = len((DIR / f"card-{c['id']}.md").read_text().split())
        assert words <= 100, (c["id"], words)  # about 20 seconds on a phone
        assert c["sends"] and c["habits"] and c["town"] and c["name"]


def out(sid, text="Please quote 2 units, delivery Friday."):
    return OutboundMessage(out_id="o", thread_id=f"T-{sid}", supplier_id=sid, lang="en", text=text, purpose="enquiry")


def test_matching_simulators_send_what_the_card_says(tmp_path):
    for pid, kind in (("J1", "text"), ("J2", "photo"), ("J4", "photo"), ("J5", "text"), ("J7", "pdf")):
        sc = sim_cast(pid)
        r = live_sims(sc["sku"], backend="scripted", cast=sc["cast"], supplier_ids=[sc["supplier_id"]],
                      out_dir=tmp_path, mix=0.0)
        m = r["sims"][sc["supplier_id"]].reply(out(sc["supplier_id"]), "2026-12-14T10:00:00+05:30")
        assert m.kind == kind, (pid, m.kind)


@needs_piper
def test_voice_personas_send_voice_notes(tmp_path):
    for pid in ("J3", "J6"):
        sc = sim_cast(pid)
        r = live_sims(sc["sku"], backend="scripted", cast=sc["cast"], supplier_ids=[sc["supplier_id"]],
                      out_dir=tmp_path, mix=0.0)
        m = r["sims"][sc["supplier_id"]].reply(out(sc["supplier_id"]), "2026-12-14T10:00:00+05:30")
        assert m.kind == "voice" and Path(m.raw_path).stat().st_size > 1000
