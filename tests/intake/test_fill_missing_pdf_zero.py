from molbhav.contracts import InboundMessage
from molbhav.intake.cascade import fill_missing
from molbhav.world import loaders


def _msg(kind, text):
    return InboundMessage(msg_id="m1", thread_id="t1", supplier_id="s1", ts="", kind=kind, raw_path=None,
                          raw_text=text, text=text, lang="en", read_by="", read_confidence=1.0, intent="", intent_score=0.0)


TEXT = "TMT Fe500D 12 mm 55000 per tonne, GST extra. Payment on delivery."


def test_pdf_on_delivery_is_not_a_stated_zero(monkeypatch):
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "off")
    cat = loaders.load_catalogue()
    lines, filled = fill_missing([{"raw_item": "TMT 12", "rate": 55000.0}], _msg("pdf", TEXT), cat)  # noqa: RUF059 CI lint: behaviour-neutral, 2026-12-19
    assert not {"credit_days", "advance_pct"} & {f["field"] for f in filled}


def test_text_and_voice_keep_the_on_delivery_zero(monkeypatch):
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "off")
    cat = loaders.load_catalogue()
    for kind in ("text", "voice"):
        _, filled = fill_missing([{"raw_item": "TMT 12", "rate": 55000.0}], _msg(kind, TEXT), cat)
        assert {"credit_days", "advance_pct"} <= {f["field"] for f in filled}, kind
