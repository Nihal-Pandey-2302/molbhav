"""F5 rehearsal driver: the card it approves, the bots it plays, and the recorder's blur of the public address."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "demo"))

import rehearsal_round
import screen_record


def test_only_a_live_unanswered_order_card_is_approved():
    inbox = [{"kind": "po", "status": "awaiting_approval", "ref": "a", "superseded": True},
             {"kind": "po", "status": "awaiting_approval", "ref": "b", "blocked": True},
             {"kind": "po", "status": "awaiting_approval", "ref": "c", "decision": "approve"},
             {"kind": "ask", "status": "awaiting_approval", "ref": "d"},
             {"kind": "po", "status": "awaiting_approval", "ref": "e"}]
    assert rehearsal_round.order_card({"inbox": inbox})["ref"] == "e"
    assert rehearsal_round.order_card({"inbox": inbox[:4]}) is None


def test_the_default_bots_never_play_the_whatsapp_seat():
    from molbhav.world import judge_bots as jb

    sups = {jb.SUPPLIERS[b] for b in rehearsal_round.BOTS.split(",")}
    assert len(sups) == 4 and "S02" not in sups


def test_the_recording_blurs_the_qr_and_the_address_under_it():
    js = screen_record.HIDE_PUBLIC_JS
    assert ".qr img" in js and ".qr code" in js and "blur" in js
    assert "RE=" in screen_record.redact_js()  # phone numbers and GSTINs boxed as in the video build
