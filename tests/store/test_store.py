from molbhav.contracts import AuditEvent, Decision, InboundMessage, OutboundMessage, QuoteLine
from molbhav.store import Store


def test_roundtrip_and_resume(tmp_path):
    p = tmp_path / "t.db"
    s = Store(p, "r1")
    s.start_run("S1", "full", {"sku": "TMT-12"})
    s.add_inbound(InboundMessage("m1", "t1", "s1", "2026-12-02T10:00", "text", raw_text="rate 58"))
    s.add_quote_line(QuoteLine("q1", "s1", "tmt"), "t1")
    s.add_decision(Decision("t1", "ask", "gst unknown", ["ask_unknown"]))
    o = OutboundMessage("o1", "t1", "s1", "hinglish", "GST?", "ask")
    s.add_outbound(o, "sent", "2026-12-02T10:01")
    s.audit(AuditEvent("2026-12-02T10:01", 1, "agent", "decide", {}))
    s.save_state({"threads": {"t1": {"supplier_id": "s1", "status": "asked"}}, "step": 3})
    s.close()
    s2 = Store(p, "r1")  # resume
    assert s2.load_state()["step"] == 3
    assert len(s2.rows("messages")) == 2 and s2.rows("decisions")[0]["rules"] == "ask_unknown"
    assert s2.rows("threads")[0]["status"] == "asked"
    assert Store(p, "other").load_state() is None


def test_export_audit(tmp_path):
    s = Store(":memory:", "r")
    s.audit(AuditEvent("t", 1, "agent", "x", {"a": 1}))
    s.export_audit_jsonl(tmp_path / "audit.jsonl")
    assert '"tool": "x"' in (tmp_path / "audit.jsonl").read_text()
