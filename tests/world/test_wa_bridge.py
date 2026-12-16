"""WhatsApp bridge: only 'sent' rows go out, once, across restarts, a template outside the 24 h window. Mock only."""
import json
from datetime import UTC, datetime, timedelta

from molbhav.contracts import OutboundMessage
from molbhav.store.store import Store
from molbhav.world.transport.bridge import Bridge
from molbhav.world.transport.whatsapp import MockWhatsApp, WaSettings, WhatsAppCloud

NOW = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)


def om(oid, sid="S10", text="Rate for 12 mm TMT?", tid="run1-S10", approval=False):
    return OutboundMessage(out_id=oid, thread_id=tid, supplier_id=sid, lang="en", text=text, purpose="counter",
                           needs_approval=approval)


def rig(tmp_path, directory=None):
    store = Store(tmp_path / "run1" / "run.db", run_id="run1", live=True)
    store.set_session(status="running")
    mock = MockWhatsApp()
    wa = WhatsAppCloud(WaSettings(mock.phone_number_id, mock.token, mock.app_secret, "vt",
                                  directory or {"S10": "+91 90000 00010"}, media_dir=tmp_path / "m"),
                       mock.client())
    return store, mock, lambda now=NOW: Bridge(tmp_path / "run1" / "run.db", wa, "run1", now=lambda: now)


def hear(store, tid="run1-S10", when=NOW - timedelta(hours=1)):
    store.db.execute("insert into human_inbound(run_id, thread_id, text, ts, kind) values(?,?,?,?,?)",
                     ("run1", tid, "haan bolo", when.isoformat(), "text"))
    store.db.commit()


def test_sent_row_goes_out_once_even_across_restarts(tmp_path):
    store, mock, mk = rig(tmp_path)
    hear(store)
    store.add_outbound(om("o1"), "sent", NOW.isoformat())
    assert mk().step().sent == 1
    assert mk().step().sent == 0 and mk().step().skipped == 1  # a restarted bridge does not resend
    route = json.loads((tmp_path / "wa-routes.json").read_text())["S10"]
    assert route["run_id"] == "run1" and route["thread_id"] == "run1-S10"
    assert [b["text"]["body"] for b in mock.sent] == ["Rate for 12 mm TMT?"]


def test_a_held_accept_is_never_sent_until_the_engine_marks_it_sent(tmp_path):
    store, mock, mk = rig(tmp_path)
    hear(store)
    acc = om("acc1", text="We accept 55,500 per tonne.", approval=True)
    store.add_outbound(acc, "awaiting_approval", NOW.isoformat())
    store.add_outbound_blocked({"step": "draft", "thread": "run1-S10", "attempt": 1, "failures": ["x"]})
    assert store.db.execute("select count(*) from messages where direction='out'").fetchone()[0] == 0  # phone page sees none
    assert mk().step().sent == 0 and mock.sent == []
    store.add_outbound(acc, "sent", NOW.isoformat())  # the owner approved
    assert mk().step().sent == 1 and mock.sent[0]["text"]["body"].startswith("We accept")


def test_outside_the_24h_window_one_template_then_text_when_the_phone_replies(tmp_path):
    store, mock, mk = rig(tmp_path)
    store.add_outbound(om("o1"), "sent", NOW.isoformat())
    store.add_outbound(om("o2", text="Any better rate?"), "sent", NOW.isoformat())
    r = mk().step()
    assert (r.templates, r.waiting, r.sent) == (1, 2, 0)
    assert [b["type"] for b in mock.sent] == ["template"] and mock.sent[0]["template"]["name"] == "hello_world"
    assert mk().step().templates == 0 and len(mock.sent) == 1  # one template per thread, also after a restart
    hear(store, when=NOW)  # the phone answered
    r = mk(NOW + timedelta(minutes=1)).step()
    assert r.sent == 2 and [b["text"]["body"] for b in mock.sent[1:]] == ["Rate for 12 mm TMT?", "Any better rate?"]
    assert mk(NOW + timedelta(hours=30)).step().sent == 0  # nothing resent later, window or not


def test_old_inbound_means_template_not_text(tmp_path):
    store, mock, mk = rig(tmp_path)
    hear(store, when=NOW - timedelta(hours=25))
    store.add_outbound(om("o1"), "sent", NOW.isoformat())
    assert mk().step().templates == 1 and [b["type"] for b in mock.sent] == ["template"]


def test_only_mapped_suppliers_and_failures_retry(tmp_path):
    store, mock, mk = rig(tmp_path)
    hear(store)
    hear(store, tid="run1-S02")
    store.add_outbound(om("o9", sid="S02", tid="run1-S02"), "sent", NOW.isoformat())  # not in the directory
    assert mk().step().sent == 0 and mock.sent == []
    mock.fail_send = 500
    store.add_outbound(om("o1"), "sent", NOW.isoformat())
    assert mk().step().failed == 1
    mock.fail_send = None
    assert mk().step().sent == 1 and len(mock.sent) == 1


def test_crash_between_claim_and_record_is_never_resent(tmp_path):
    store, mock, mk = rig(tmp_path)
    hear(store)
    store.add_outbound(om("o1"), "sent", NOW.isoformat())
    b = mk()
    b._put("o1", "run1-S10", "S10", "sending")  # the process died after claiming
    assert mk().step().sent == 0 and mock.sent == [] and b.states().get("unknown") == 1


def test_off_unless_enabled(monkeypatch):
    from molbhav.world.transport import whatsapp

    monkeypatch.setattr(whatsapp, "_dotenv", dict)
    assert WhatsAppCloud.from_env(env={}) is None
    from molbhav.world.transport import bridge

    class A:
        run, db, interval, once = "r", None, 1, True

    monkeypatch.delenv("MOLBHAV_WA_ENABLED", raising=False)
    monkeypatch.setattr(WhatsAppCloud, "from_env", classmethod(lambda cls, *a, **k: None))
    assert bridge.main(A()) == 2


def test_a_slot_given_to_a_new_person_gets_nothing_meant_for_the_old_one(tmp_path):
    from molbhav.world.transport import directory as dr

    d = tmp_path / "dir.json"
    dr.add("Asha", "+91 90000 00010", "S10", d, ("S10",))
    store, mock, _mk = rig(tmp_path)
    wa = WhatsAppCloud(WaSettings(mock.phone_number_id, mock.token, mock.app_secret, "vt", {},
                                  media_dir=tmp_path / "m", directory_path=d), mock.client())
    b = Bridge(tmp_path / "run1" / "run.db", wa, "run1", now=lambda: NOW)
    store.add_outbound(om("o1"), "sent", NOW.isoformat())
    assert b.step().templates == 1  # Asha has not written: template only, text waits
    dr.remove("S10", d, ("S10",))
    dr.add("Ravi", "+91 91111 11111", "S10", d, ("S10",))
    hear(store, when=NOW)  # Asha's old reply: before Ravi's slot started, so it opens no window for Ravi
    b2 = Bridge(tmp_path / "run1" / "run.db", wa, "run1", now=lambda: NOW + timedelta(seconds=5))
    assert b2.step().sent == 0  # the swap is noticed: o1 is dropped, nothing goes to Ravi
    store.add_outbound(om("o3", text="new question"), "sent", NOW.isoformat())
    r = b2.step()
    texts = [m["text"]["body"] for m in mock.sent if m["type"] == "text"]
    assert texts == []  # o1 was meant for Asha: never sent to Ravi
    assert r.templates == 1 and mock.sent[-1]["to"] == "919111111111"  # Ravi gets his own window-opening template


def test_directory_reload_cap_and_masking(tmp_path):
    import pytest

    from molbhav.world.transport import directory as dr

    d = tmp_path / "dir.json"
    slots = ("S02", "S03", "S05", "S06", "S07")
    for i, s in enumerate(slots):
        out = dr.add(f"P{i}", f"+91 9000000000{i}", None, d, slots)
        assert out["slot"] == s and "9000000000" not in str(out)  # numbers never come back
    assert out["used"] == 5 and out["free"] == []
    with pytest.raises(dr.DirectoryError, match="most Meta"):
        dr.add("X", "+91 98000 00000", None, d, slots)
    with pytest.raises(dr.DirectoryError, match="already"):
        dr.remove("S02", d, slots)
        dr.add("Dup", "+91 90000000001", None, d, slots)
    assert (d.stat().st_mode & 0o777) == 0o600
    mock = MockWhatsApp()
    wa = WhatsAppCloud(WaSettings(mock.phone_number_id, mock.token, mock.app_secret, "vt", {},
                                  media_dir=tmp_path / "m", directory_path=d), mock.client())
    assert wa.refresh() and wa.directory["S03"] == "9190000000001" and "S02" not in wa.directory
    dr.add("Back", "+91 90000000000", "S02", d, slots)
    assert wa.refresh() and wa.directory["S02"] == "9190000000000"
    raw, sig = mock.webhook([mock.text("9190000000000", "hello", "wamid.X")])  # heard from without a restart
    assert [m.supplier_id for m in wa.handle_webhook(raw, sig)] == ["S02"]
    d.write_text("{broken")
    assert not wa.refresh() and "S02" in wa.directory  # a broken file keeps the last good directory


def test_a_webhook_replay_after_a_restart_is_not_delivered_twice(tmp_path):
    from molbhav.world.transport import directory as dr

    d = tmp_path / "dir.json"
    dr.add("Asha", "+91 90000 00010", "S02", d, ("S02",))
    mock = MockWhatsApp()

    def fresh():  # a new process: empty memory, same files
        return WhatsAppCloud(WaSettings(mock.phone_number_id, mock.token, mock.app_secret, "vt", {},
                                        media_dir=tmp_path / "m", directory_path=d), mock.client())

    raw, sig = mock.webhook([mock.text("919000000010", "rate 59", "wamid.R1"),
                             mock.text("919000000010", "ok", "wamid.R2")])
    first = fresh().handle_webhook(raw, sig)
    assert [m.msg_id for m in first] == ["wamid.R1", "wamid.R2"]
    again = fresh().handle_webhook(raw, sig)  # Meta redelivers after the server restarted
    assert again == []
    raw3, sig3 = mock.webhook([mock.text("919000000010", "new", "wamid.R3")])
    assert [m.msg_id for m in fresh().handle_webhook(raw3, sig3)] == ["wamid.R3"]
    assert (d.parent / "wa-seen.db").stat().st_mode & 0o777 == 0o600


def test_a_message_before_the_run_opens_the_window_so_no_template(tmp_path):
    store, mock, mk = rig(tmp_path)
    (tmp_path / "wa-last-inbound.json").write_text(json.dumps({"S10": (NOW - timedelta(minutes=30)).isoformat()}))
    store.add_outbound(om("o1"), "sent", NOW.isoformat())
    r = mk().step()
    assert r.sent == 1 and r.templates == 0 and [b["type"] for b in mock.sent] == ["text"]  # a T-30 "hi" counts


def test_that_record_does_not_open_a_window_for_a_new_person(tmp_path):
    from molbhav.world.transport import directory as dr

    d = tmp_path / "dir.json"
    dr.add("Asha", "+91 90000 00010", "S10", d, ("S10",))
    store, mock, _mk = rig(tmp_path)
    wa = WhatsAppCloud(WaSettings(mock.phone_number_id, mock.token, mock.app_secret, "vt", {},
                                  media_dir=tmp_path / "m", directory_path=d), mock.client())
    store.add_outbound(om("o1"), "sent", NOW.isoformat())
    (tmp_path / "wa-last-inbound.json").write_text(json.dumps({"S10": (NOW - timedelta(minutes=30)).isoformat()}))
    Bridge(tmp_path / "run1" / "run.db", wa, "run1", now=lambda: NOW).step()  # Asha: window open from her own earlier "hi"
    dr.remove("S10", d, ("S10",))
    dr.add("Ravi", "+91 91111 11111", "S10", d, ("S10",))
    b2 = Bridge(tmp_path / "run1" / "run.db", wa, "run1", now=lambda: NOW + timedelta(seconds=5))
    b2.step()  # the swap is noticed
    store.add_outbound(om("o3", text="next"), "sent", NOW.isoformat())
    b2.step()
    assert mock.sent[-1]["type"] == "template" and mock.sent[-1]["to"] == "919111111111"  # Ravi starts with a template
