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
    assert WhatsAppCloud.from_env(env={}) is None
    from molbhav.world.transport import bridge

    class A:
        run, db, interval, once = "r", None, 1, True

    monkeypatch.delenv("MOLBHAV_WA_ENABLED", raising=False)
    monkeypatch.setattr(WhatsAppCloud, "from_env", classmethod(lambda cls, *a, **k: None))
    assert bridge.main(A()) == 2
