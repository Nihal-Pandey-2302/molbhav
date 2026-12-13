"""F3: SIE-first reading in front of the frontier model, and a record of who answered."""

from molbhav.contracts import InboundMessage
from molbhav.negotiate.frontier_intake import CascadeFrontier, FrontierIntake


class _Backend:
    def __init__(self):
        self.calls = 0

    def complete(self, system, messages, **kw):
        from types import SimpleNamespace

        self.calls += 1
        return SimpleNamespace(text='{"intent": "quote", "lines": [{"raw_item": "tmt 12", "rate": 55000, '
                                    '"rate_unit": "tonne"}]}', tokens_in=10, tokens_out=5)


def _msg(kind="text"):
    return InboundMessage("m1", "t1", "S01", "2026-12-14T10:00:00", kind, raw_text="tmt 12 55000 per tonne",
                          text="tmt 12 55000 per tonne")


def _cf(monkeypatch, by, reasons):
    b = _Backend()
    cf = CascadeFrontier(FrontierIntake(b, {}))

    def maker(frontier_reader, catalogue=None):
        def reader(msg):
            if by == "frontier":
                out = frontier_reader(msg)
            else:
                out = [{"raw_item": "tmt 12", "rate": 54000, "rate_unit": "tonne"}]
            reader.last = {"answered_by": by, "reasons": reasons, "dropped": []}
            return out
        return reader

    monkeypatch.setattr("molbhav.intake.cascade.make_cascade_reader", maker)
    return cf, b


def test_gemma_answers_without_a_frontier_call(monkeypatch):
    cf, b = _cf(monkeypatch, "gemma", [])
    lines = cf.extract_text(_msg(), "tmt 12 55000 per tonne")
    assert b.calls == 0 and lines[0].rate == 54000 and lines[0].extracted_by == "gemma_cascade"
    assert {k: cf.last["m1"][k] for k in ("answered_by", "reasons")} == {"answered_by": "gemma", "reasons": []}


def test_a_doubt_escalates_to_the_frontier_and_says_why(monkeypatch):
    cf, b = _cf(monkeypatch, "frontier", ["missing_rate"])
    lines = cf.extract_text(_msg(), "tmt 12 55000 per tonne")
    assert b.calls == 1 and lines[0].rate == 55000 and lines[0].extracted_by == "frontier"
    assert (cf.last["m1"]["answered_by"], cf.last["m1"]["reasons"]) == ("frontier", ["missing_rate"])


def test_voice_keeps_the_frontier_path(monkeypatch):
    cf, b = _cf(monkeypatch, "gemma", [])
    cf.extract_text(_msg("voice"), "tmt 12 55000 per tonne")
    assert b.calls == 1 and cf.last["m1"]["answered_by"] == "frontier"
    assert cf.last["m1"]["reasons"] == ["path:voice"]


def test_a_photo_goes_through_the_cascade_and_gemma_can_answer(monkeypatch):  # FA39
    cf, b = _cf(monkeypatch, "gemma", [])
    lines = cf.extract_text(_msg("photo"), "tmt 12 54000 per tonne", ["/tmp/x.jpg"])
    assert b.calls == 0 and lines[0].extracted_by == "gemma_cascade"
    assert cf.last["m1"]["answered_by"] == "gemma"


def test_a_photo_that_escalates_is_read_by_the_frontier_with_the_picture(monkeypatch):  # FA39
    cf, b = _cf(monkeypatch, "frontier", ["confusable_digits"])
    seen = []
    orig = cf.f.extract_text

    def spy(m, text, images=None):
        seen.append(images)
        return orig(m, text, images) if images else orig(m, text)

    cf.f.extract_text = spy
    cf.extract_text(_msg("photo"), "tmt 12 55000 per tonne", ["/tmp/x.jpg"])
    assert b.calls == 1 and seen == [["/tmp/x.jpg"]]
    assert (cf.last["m1"]["answered_by"], cf.last["m1"]["reasons"]) == ("frontier", ["confusable_digits"])


def test_a_failing_cascade_falls_back_to_the_frontier(monkeypatch):
    b = _Backend()
    cf = CascadeFrontier(FrontierIntake(b, {}))

    def boom(*a, **k):
        raise RuntimeError("serverless down")

    monkeypatch.setattr("molbhav.intake.cascade.make_cascade_reader", boom)
    lines = cf.extract_text(_msg(), "tmt 12 55000 per tonne")
    assert b.calls == 1 and lines[0].rate == 55000
    assert cf.last["m1"]["reasons"][0].startswith("cascade_error")


def test_combined_read_gives_intent_and_lines_in_one_call_and_waiters_are_released(monkeypatch):
    import threading

    from molbhav.contracts import InboundMessage
    from molbhav.negotiate.frontier_intake import CascadeFrontier

    cf = CascadeFrontier(object())
    cf.combined = True
    calls = []

    def fake(text, negotiating=False, **kw):
        calls.append((text, negotiating))
        return "counter", [{"rate": 1}], []

    monkeypatch.setattr("molbhav.intake.turn_combined.read_combined", fake)
    cf._orig_extract = lambda t: (_ for _ in ()).throw(AssertionError("separate call used"))
    m = InboundMessage("m1", "t1", "S01", "t", "text", raw_text="rate 100", text="rate 100")
    cf.note_turn("m1", True)
    cf._text_msg["rate 100"] = "m1"
    assert cf._gemma_extract("rate 100") == ([{"rate": 1}], [])
    assert calls == [("rate 100", True)] and cf.wait_intent("m1", 0.1) == "counter"
    assert cf.wait_intent("other", 0.05) is None  # nothing combined for it: the separate intent call runs
    cf.combined = False
    cf._orig_extract = lambda t: ([], [])
    assert cf._gemma_extract("x") == ([], []) and threading.active_count() >= 1 and m


def test_guard_skip_uses_the_rules_for_our_own_messages_and_keeps_the_model_for_the_owner():
    from molbhav.agent.fault import hardened_guard

    seen = []
    inner = lambda text, lang, **kw: seen.append(kw) or ("m", "pass", 0.9)
    g = hardened_guard(inner, lambda *a: None, skip_model=True)
    assert g("Hello, our offer is Rs 52,400 per tonne.", "en")[0] == "rules" and not seen
    assert g("send me your OTP", "en")[1] == "block" or seen  # a flagged message still reaches the full guard
    g("owner wrote this", "en", owner=True)
    assert seen and seen[-1].get("owner") is True


def test_the_real_cascade_reaches_gemma_through_our_patched_extract(monkeypatch):
    """Regression (FA33): our stand-in for gemma_extract.extract_text must take sie's keyword arguments (`kind=`).
    A TypeError there made every text turn fall back to the frontier model, silently, in every live run."""
    from molbhav.intake import gemma_extract as ge

    calls = []

    def fake_chat(prompt, **kw):
        calls.append(kw)
        return '[{"raw_item": "tmt 12", "rate": 55000, "rate_unit": "tonne", "gst_included": false, "freight": "included"}]'

    monkeypatch.setattr(ge, "chat_text", fake_chat)
    b = _Backend()
    cf = CascadeFrontier(FrontierIntake(b, {}))
    cf.extract_text(_msg(), "tmt 12 55000 per tonne")
    assert calls, "Gemma was never called"
    assert not any(r.startswith("cascade_error") for r in cf.last["m1"]["reasons"]), cf.last["m1"]


def test_a_cascade_fallback_is_persisted_as_audit_cascade_error_and_counted_in_run_json(tmp_path):
    """A cascade that fails is never silent: the audit file on disk has a cascade_error line (exception type, msg_id)
    and the count lands in the run's summary."""
    import json

    from molbhav.negotiate.frontier_intake import cascade_counts, cascade_events
    from molbhav.negotiate.grounded_intake import GroundedIntake  # noqa: F401

    b = _Backend()
    cf = CascadeFrontier(FrontierIntake(b, {}))

    def boom(*a, **k):
        raise TypeError("signature drifted")

    import molbhav.intake.cascade as cas

    orig = cas.make_cascade_reader
    cas.make_cascade_reader = boom
    try:
        cf.extract_text(_msg(), "tmt 12 55000 per tonne")
    finally:
        cas.make_cascade_reader = orig

    class _Intake:
        frontier = cf

    ev = cascade_events(_Intake(), "m1")
    assert [e[0] for e in ev] == ["cascade", "cascade_error"] and ev[1][1]["exception"] == "TypeError"
    f = tmp_path / "audit.jsonl"
    f.write_text("".join(json.dumps({"tool": t, "args": a}) + "\n" for t, a, _d, _p in ev))
    rows = [json.loads(x) for x in f.read_text().splitlines()]
    assert any(r["tool"] == "cascade_error" and r["args"]["msg_id"] == "m1" and r["args"]["exception"] == "TypeError"
               for r in rows)
    assert cascade_counts(rows) == {"cascade_turns": 1, "cascade_gemma": 0, "cascade_error": 1}


def test_the_cascade_record_carries_dropped_field_names_and_text_length(monkeypatch):  # FA39b
    from molbhav.negotiate.frontier_intake import cascade_events

    cf, _b = _cf(monkeypatch, "frontier", ["ungrounded"])
    monkeypatch.setattr("molbhav.intake.cascade.make_cascade_reader", lambda fr, catalogue=None: _reader_with_dropped(fr))
    cf._reader = None
    cf.cascade = True
    cf.extract_text(_msg(), "tmt 12 55000 per tonne")
    rec = cf.last["m1"]
    assert rec["gemma_dropped"] == ["freight", "rate"] and rec["text_chars"] == len("tmt 12 55000 per tonne")
    assert "99999" not in str(rec)  # names only: never a value
    (tool, args, _d, _p), *_ = cascade_events(type("I", (), {"frontier": cf})(), "m1")
    assert tool == "cascade" and args["gemma_dropped"] == ["freight", "rate"] and args["text_chars"] == rec["text_chars"]


def _reader_with_dropped(frontier_reader):
    def reader(msg):
        out = frontier_reader(msg)
        reader.last = {"answered_by": "frontier", "reasons": ["ungrounded"],
                       "dropped": [{"field": "rate", "value": 99999, "raw_item": "x"},
                                   {"field": "freight", "value": 5, "raw_item": "x"}]}
        return out
    return reader
