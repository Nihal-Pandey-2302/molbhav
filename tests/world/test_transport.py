import json
from pathlib import Path

from molbhav.contracts import OutboundMessage
from molbhav.world.runtime import live_sims
from molbhav.world.transport import LocalTransport
from molbhav.world.transport.whatsapp import MockWhatsApp, WaSettings, WhatsAppCloud


def out(sid="S13", text="25 mm PVC pipe 100 pieces, rate?", thread="T-S13"):
    return OutboundMessage(out_id="o1", thread_id=thread, supplier_id=sid, lang="en", text=text,
                           purpose="enquiry")


# ---------------------------------------------------------------- local
def test_local_transport_simulator_answers_in_the_background_with_the_thread_id():
    r = live_sims("PIPE-PVC-25", backend="scripted", mix=0.0, supplier_ids=["S13"])
    t = LocalTransport(r["sims"])
    res = t.send(out())
    assert res.ok and res.transport == "local"
    t.wait()
    got = t.poll()
    assert len(got) == 1 and got[0].thread_id == "T-S13" and got[0].supplier_id == "S13"
    assert got[0].raw_text and t.poll() == []


def test_local_transport_humans_unknown_suppliers_and_simulator_errors():
    class Boom:
        def reply(self, out, ts):
            raise RuntimeError("model down")

    t = LocalTransport({"S02": Boom()}, humans={"S19"})
    assert t.send(out("S19", thread="T-19")).ok and t.poll() == []  # waits for the person
    from molbhav.contracts import InboundMessage

    t.deliver(InboundMessage(msg_id="h1", thread_id="x", supplier_id="S19", ts="2026-12-13T10:00:00+05:30",
                             kind="text", raw_text="rate is 210"))
    (m,) = t.poll()
    assert m.thread_id == "T-19" and m.raw_text == "rate is 210"  # keyed on the latest outbound thread
    bad = t.send(out("S99"))
    assert not bad.ok and "S99" in bad.reason
    t.send(out("S02", thread="T-02"))
    t.wait()
    (e,) = t.poll()
    assert e.thread_id == "T-02" and "simulator error" in e.raw_text  # the session survives


# ---------------------------------------------------------------- whatsapp (mock only)
def make(tmp_path, **kw):
    mock = MockWhatsApp(**kw)
    s = WaSettings(mock.phone_number_id, mock.token, mock.app_secret, "vt", {"S01": "+91 98765 43210"},
                   media_dir=tmp_path / "media")
    return mock, WhatsAppCloud(s, mock.client())


def test_off_unless_fully_configured(monkeypatch, tmp_path):
    from molbhav.world.transport import whatsapp

    monkeypatch.setattr(whatsapp, "_dotenv", dict)  # the user's real .env must not leak into the test
    for k in ("MOLBHAV_WA_ENABLED", "MOLBHAV_WA_PHONE_NUMBER_ID"):
        monkeypatch.delenv(k, raising=False)
    assert WhatsAppCloud.from_env(env={}) is None
    d = tmp_path / "dir.json"
    d.write_text(json.dumps({"S01": "919876543210"}))
    full = {"MOLBHAV_WA_ENABLED": "1", "MOLBHAV_WA_PHONE_NUMBER_ID": "1", "MOLBHAV_WA_ACCESS_TOKEN": "t",
            "MOLBHAV_WA_APP_SECRET": "s", "MOLBHAV_WA_VERIFY_TOKEN": "v", "MOLBHAV_WA_DIRECTORY": str(d)}
    assert WhatsAppCloud.from_env(env={**full, "MOLBHAV_WA_ENABLED": "0"}) is None
    assert WhatsAppCloud.from_env(env={k: v for k, v in full.items() if k != "MOLBHAV_WA_APP_SECRET"}) is None
    assert isinstance(WhatsAppCloud.from_env(env=full), WhatsAppCloud)


def test_send_posts_a_text_message_and_refuses_numbers_outside_the_directory(tmp_path):
    mock, wa = make(tmp_path)
    r = wa.send(out("S01", "Rate for 12 mm TMT?", "T-1"))
    assert r.ok and r.external_id == "wamid.MOCK0001"
    body = mock.sent[0]
    assert body["to"] == "919876543210" and body["type"] == "text"
    assert body["text"]["body"] == "Rate for 12 mm TMT?" and body["messaging_product"] == "whatsapp"
    refused = wa.send(out("S02"))
    assert not refused.ok and "directory" in refused.reason and len(mock.sent) == 1
    assert wa.thread_for("S01") == "T-1"


def test_send_failures_become_a_result_not_an_exception(tmp_path):
    _mock, wa = make(tmp_path, fail_send=500)
    r = wa.send(out("S01"))
    assert not r.ok and "500" in r.reason
    _mock2, wa2 = make(tmp_path, token="other")
    wa2.s.access_token = "wrong"
    assert not wa2.send(out("S01")).ok


def test_inbound_text_voice_pdf_photo_with_signature_and_thread(tmp_path):
    mock, wa = make(tmp_path)
    wa.send(out("S01", thread="T-ROUND2"))
    mock.add_media("m-voice", b"OggS-fake-opus", "audio/ogg; codecs=opus")
    mock.add_media("m-pdf", b"%PDF-1.4 fake", "application/pdf")
    mock.add_media("m-img", b"\xff\xd8\xff fake", "image/jpeg")
    frm = "919876543210"
    raw, sig = mock.webhook([
        mock.text(frm, "ok 55,500 per tonne", "wamid.A"),
        mock.media_msg(frm, "audio", "m-voice", "wamid.B", "audio/ogg; codecs=opus"),
        mock.media_msg(frm, "document", "m-pdf", "wamid.C", "application/pdf", caption="quote attached"),
        mock.media_msg(frm, "image", "m-img", "wamid.D", "image/jpeg"),
    ])
    got = wa.handle_webhook(raw, sig)
    assert [m.kind for m in got] == ["text", "voice", "pdf", "photo"]
    assert all(m.thread_id == "T-ROUND2" and m.supplier_id == "S01" for m in got)
    assert got[0].raw_text == "ok 55,500 per tonne"
    assert Path(got[1].raw_path).read_bytes() == b"OggS-fake-opus" and got[1].raw_path.endswith(".ogg")
    assert got[2].raw_text == "quote attached" and got[2].raw_path.endswith(".pdf")
    assert [m.msg_id for m in wa.poll()] == ["wamid.A", "wamid.B", "wamid.C", "wamid.D"] and wa.poll() == []


def test_inbound_rejects_bad_signature_unknown_numbers_duplicates_and_bad_media(tmp_path):
    mock, wa = make(tmp_path)
    frm = "919876543210"
    raw, sig = mock.webhook([mock.text(frm, "hello", "wamid.A")])
    assert wa.handle_webhook(raw, "sha256=" + "0" * 64) == []
    assert wa.handle_webhook(raw, "") == []
    assert wa.handle_webhook(raw + b" ", sig) == []  # body changed after signing
    assert len(wa.handle_webhook(raw, sig)) == 1
    assert wa.handle_webhook(raw, sig) == []  # a redelivered webhook is not processed twice
    raw2, sig2 = mock.webhook([mock.text("911111111111", "who am I", "wamid.X")])
    assert wa.handle_webhook(raw2, sig2) == []  # a number that is not a known supplier
    mock.add_media("m-exe", b"MZ", "application/x-msdownload")
    mock.add_media("m-big", b"0" * 10, "image/jpeg")
    big = mock.media["m-big"]
    mock.media["m-big"] = (big[0], big[1])
    raw3, sig3 = mock.webhook([mock.media_msg(frm, "image", "m-exe", "wamid.E", "image/jpeg"),
                               mock.media_msg(frm, "audio", "m-missing", "wamid.F", "audio/ogg")])
    a, b = wa.handle_webhook(raw3, sig3)
    assert a.kind == "text" and "not allowed" in a.raw_text and a.raw_path is None
    assert b.kind == "text" and "could not be fetched" in b.raw_text
    assert wa.log  # refusals are logged without secrets


def test_oversize_media_is_refused(tmp_path, monkeypatch):
    from molbhav.world.transport import whatsapp as w

    monkeypatch.setattr(w, "MAX_MEDIA", 5)
    mock, wa = make(tmp_path)
    mock.add_media("m1", b"0123456789", "image/jpeg")
    raw, sig = mock.webhook([mock.media_msg("919876543210", "image", "m1", "wamid.Z", "image/jpeg")])
    (m,) = wa.handle_webhook(raw, sig)
    assert m.kind == "text" and "too large" in m.raw_text


def test_verify_handshake_and_no_secret_in_repr(tmp_path):
    _, wa = make(tmp_path)
    assert wa.verify({"hub.mode": "subscribe", "hub.verify_token": "vt", "hub.challenge": "12345"}) == (200, "12345")
    assert wa.verify({"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "1"})[0] == 403
    assert "mock-token" not in repr(wa.s) and "mock-secret" not in repr(wa.s)
