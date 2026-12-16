"""The live agent's own messages go out through the WhatsApp bridge (real LiveSession worker, stub engine, mock Meta).

Not the dry-run script: the enquiry, the counters and the accept come from the session itself. Checks that only
status 'sent' rows go out, a held accept goes out only after the owner approves, a simulated supplier's messages never
go to the phone, nothing goes twice, and the first message to a phone that has not written is a template.
"""
import time
from datetime import UTC, datetime

from molbhav.agent.live import start, stop
from molbhav.store import Store
from molbhav.ui import data
from molbhav.world.transport import directory as dr
from molbhav.world.transport.bridge import Bridge
from molbhav.world.transport.whatsapp import MockWhatsApp, WaSettings, WhatsAppCloud

RID = "wa-live-stub"
REQ = {"item": {"sku": "TMT-12-FE500D"}, "qty": 2, "unit": "tonne", "need_by": "2026-12-20", "site": "Hadapsar site",
       "limits": {"target": 64200, "walk_away": 70200}, "suppliers": {"S02": "human", "S04": "sim"},
       "settings": {"engine": "stub", "approve": "ask", "approval_timeout_s": 60, "run_s": 120}}


SCRIPT = ["TMT 12mm 61500 per tonne", "best rate 56800", "theek hai, done", "ok"]  # what the presenter types back


def _events(d):
    s = Store(d / "run.db", RID, live=True)
    try:
        return s.events_since(0)
    finally:
        s.close()


def _rows(d, status=None):
    out = [(e["body"].get("supplier_id"), e["body"].get("purpose"), e["body"].get("text"), e["body"].get("status"),
            e["body"].get("out_id")) for e in _events(d) if e["kind"] == "message_out"]
    return [r for r in out if status is None or r[3] == status]


def _delivered(b):
    return {k for k, v in b.led.execute("select out_id, state from wa_out where out_id not like 'template:%'") if v == "sent"}


def test_the_agents_own_messages_go_out_through_the_bridge(tmp_path):
    start(REQ, tmp_path, RID)
    d = tmp_path / RID
    try:
        for _ in range(100):
            if (d / "run.db").exists():
                break
            time.sleep(0.1)
        dpath = tmp_path / "dir.json"
        dr.add("Presenter", "+91 90000 00022", "S02", dpath, ("S02",))
        mock = MockWhatsApp()
        wa = WhatsAppCloud(WaSettings(mock.phone_number_id, mock.token, mock.app_secret, "vt", {},
                                      media_dir=tmp_path / "m", directory_path=dpath), mock.client())
        b = Bridge(d / "run.db", wa, RID)
        replied = approved = False
        said = 0
        deadline = time.time() + 90
        while time.time() < deadline:
            b.step()
            texts = [m["text"]["body"] for m in mock.sent if m["type"] == "text"]
            if mock.sent and not replied:
                assert mock.sent[0]["type"] == "template" and not texts  # only the template before the phone writes
            if mock.sent and (not replied or len(_delivered(b)) > said) and said < len(SCRIPT):
                s = Store(d / "run.db", RID, live=True)
                tid = s.db.execute("select thread_id from outbound where body like '%\"S02\"%' limit 1").fetchone()[0]
                s.close()
                c = data.connect(d / "run.db")
                data.say(c, RID, tid, SCRIPT[said], datetime.now(UTC).isoformat())
                c.close()
                replied, said = True, said + 1
            held = [r for r in _rows(d, "awaiting_approval") if r[0] == "S02"]
            if replied and held and not approved:
                assert held[0][4] not in _delivered(b)  # a held accept is not on the phone
                s = Store(d / "run.db", RID, live=True)
                ev = [e for e in s.events_since(0) if e["kind"] == "approval_needed"]
                if ev:
                    s.db.execute("insert into approvals values(?,?,?,?,?,?)",
                                 (RID, ev[-1]["body"]["po"]["po_id"], "po", "approve", "t", "owner"))
                    s.db.commit()
                    approved = True
                s.close()
            acc = [r for r in _rows(d, "sent") if r[0] == "S02" and r[1] == "accept"]
            if (approved and acc and acc[0][4] in _delivered(b)) or (said >= len(SCRIPT) and len(_delivered(b)) >= 4):
                break
            time.sleep(0.4)
        sent_s02 = [r for r in _rows(d, "sent") if r[0] == "S02"]
        delivered = _delivered(b)
        assert replied and sent_s02, "the session never sent to the phone supplier"
        assert delivered <= {r[4] for r in sent_s02}  # only the phone supplier's own sent rows
        assert not delivered & {r[4] for r in _rows(d, "sent") if r[0] == "S04"}  # the simulated supplier's never go out
        assert not delivered & {r[4] for r in _rows(d) if r[3] == "awaiting_approval" and r[0] == "S02"}  # a held accept is never on the phone
        assert len(delivered) >= 3  # the enquiry and the agent's follow-ups, all the session's own messages
        accepts = [r for r in sent_s02 if r[1] == "accept"]
        assert not accepts or accepts[0][4] in delivered  # if the session accepted, the approved accept went out too
        assert len([m for m in mock.sent if m["type"] == "text"]) == len(delivered)  # one text per delivered row
    finally:
        stop(RID, tmp_path)
        time.sleep(0.5)
