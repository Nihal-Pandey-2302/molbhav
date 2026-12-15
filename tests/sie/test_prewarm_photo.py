"""The pre-warm and `sie warm --final` keep the photo OCR replica warm (a cold first photo has no deadline)."""

from molbhav.sie import prewarm


def _calls(monkeypatch, media):
    names = ["bge-m3 embed", "gliner2 extract", "gemma chat", "whisper", "photo OCR", "docling PDF"]
    monkeypatch.setattr("molbhav.sie.client._load_dotenv_key", lambda: "k")
    monkeypatch.setattr("molbhav.sie.preflight.warm_calls", lambda key: [(n, lambda: None) for n in names])
    return [n for n, _ in prewarm._serverless_calls(media)]


def test_photo_ocr_always_warmed_voice_only_with_media(monkeypatch):
    assert {"photo OCR", "docling PDF"} <= set(_calls(monkeypatch, False))
    assert "whisper" not in _calls(monkeypatch, False)
    assert {"photo OCR", "docling PDF", "whisper"} <= set(_calls(monkeypatch, True))


def test_plan_lists_photo_ocr_without_media():
    assert "photo OCR" in [s["step"] for s in prewarm.plan(False)]


def test_preflight_has_a_docling_pdf_warm_call():
    from molbhav.sie import preflight

    assert preflight.WARM_PDF.exists()  # the warm call has a file to send
