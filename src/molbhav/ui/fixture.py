"""A small fake run for developing and testing the screen. Clearly fixture data, not a result."""

from __future__ import annotations

from pathlib import Path

from molbhav.contracts import (
    AuditEvent,
    Decision,
    InboundMessage,
    OutboundMessage,
    QuoteLine,
)
from molbhav.store import Store

BUYER = {"name": "Fixture Builders", "city": "Pune", "langs": ["mr", "hinglish"],
         "site_address": "Hadapsar", "cost_of_money_pct_per_month": 1.5, "limits": []}
CATALOGUE = [{"sku": "TMT-12-FE500D", "name": "TMT bar 12 mm Fe500D", "unit": "tonne",
              "gst_rate": 0.18, "aliases": ["12 sutta saria"], "to_unit": {"kg": 0.001}}]


def _span(msg_id: str, text: str) -> dict:
    return {"msg_id": msg_id, "start": 0, "end": len(text), "text": text}


def build(db: str | Path, run_id: str = "fixture-run") -> str:
    mdir = Path(db).resolve().parent / "media"
    s = Store(db, run_id)
    s.start_run("fixture", "full", {"text": "2 tonnes 12 mm TMT by Friday"})
    s.save_state({
        "threads": {"t1": {"supplier_id": "s1", "status": "quoted"},
                    "t2": {"supplier_id": "s2", "status": "asked"},
                    "t3": {"supplier_id": "s3", "status": "waiting"}},
        "pos": [{"po_id": "po1", "supplier_id": "s1", "lines": [], "total": 100000.0,
                 "advance_pct": 20.0, "credit_days": 15, "delivery_date": "2026-12-11",
                 "status": "awaiting_approval"}]})
    m1 = InboundMessage("m1", "t1", "s1", "2026-12-02T09:00:00", "text",
                        raw_text="12mm saria 62000 per ton, GST alag, freight extra",
                        text="12mm saria 62000 per ton, GST alag, freight extra", lang="hinglish",
                        read_by="as_is", intent="quote", intent_score=0.93)
    m2 = InboundMessage("m2", "t2", "s2", "2026-12-02T09:05:00", "voice",
                        raw_path=str(mdir / "note.ogg"), text="बारा एमएम सरिया ६४ रुपये किलो",
                        lang="mr", read_by="sie_whisper", read_confidence=0.88, intent="quote")
    m3 = InboundMessage("m3", "t3", "s3", "2026-12-02T09:10:00", "photo",
                        raw_path=str(mdir / "slip.jpg"), text="TMT 12 Fe500D  Rs 61500/MT",
                        lang="en", read_by="sie_ocr", read_confidence=0.74, intent="quote")
    for m in (m1, m2, m3):
        s.add_inbound(m)
    q1 = QuoteLine("q1", "s1", "12mm saria", sku="TMT-12-FE500D", match_score=0.92,
                   match_margin=0.3, qty=2, qty_unit="tonne", rate=62000, rate_unit="tonne",
                   gst_included=False, gst_rate=0.18, freight="extra_fixed", freight_amount=1500,
                   credit_days=15, spans={"rate": _span("m1", "62000 per ton")})
    q2 = QuoteLine("q2", "s2", "बारा एमएम सरिया", sku="TMT-12-FE500D", match_score=0.81,
                   match_margin=0.2, qty=2, qty_unit="tonne", rate=64, rate_unit="kg",
                   gst_included=None, spans={"rate": _span("m2", "६४ रुपये किलो")})
    q3 = QuoteLine("q3", "s3", "TMT 12 Fe500D", sku="TMT-12-FE500D", match_score=0.9,
                   match_margin=0.25, qty=2, qty_unit="tonne", rate=61500, rate_unit="tonne",
                   gst_included=True, gst_rate=0.18, freight="included",
                   spans={"rate": _span("m3", "Rs 61500/MT")})
    for q, t in ((q1, "t1"), (q2, "t2"), (q3, "t3")):
        s.add_quote_line(q, t)
    s.add_decision(Decision("t2", "ask", "GST not stated", ["ask_when_unknown"], ["q2"]))
    o_ask = OutboundMessage("o1", "t2", "s2", "mr", "GST सह आहे का?", "ask", claim_check_ok=True,
                            guard_model="stub", guard_verdict="pass", sent=True)
    s.add_outbound(o_ask, "sent", "2026-12-02T09:06:00")
    bad = OutboundMessage("o2", "t1", "s1", "hinglish", "Doosre ne 40000 bola hai", "counter",
                          claims=[{"text": "40000", "kind": "competing_price", "supported": False}],
                          claim_check_ok=False)
    s.add_outbound(bad, "blocked")
    acc = OutboundMessage("o3", "t3", "s3", "en", "We accept 61500 per tonne delivered.", "accept",
                          needs_approval=True, claim_check_ok=True)
    s.add_outbound(acc, "awaiting_approval")
    s.audit(AuditEvent("2026-12-02T09:11:00", 1, "agent", "send_message", {"out_id": "o2"},
                       policy="deny", policy_reason="claim check: 40000 has no supporting record"))
    s.close()
    return run_id


def media(db: str | Path) -> None:
    """Write placeholder media next to the fixture db (a tiny valid PNG and an empty ogg header)."""
    d = Path(db).resolve().parent / "media"
    d.mkdir(parents=True, exist_ok=True)
    png = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
                        "0000000d49444154789c6360f8cfc0f01f0005000201a5f645400000000049454e44ae426082")
    (d / "slip.jpg").write_bytes(png)
    (d / "note.ogg").write_bytes(b"OggS")


__all__ = ["BUYER", "CATALOGUE", "build", "media"]
