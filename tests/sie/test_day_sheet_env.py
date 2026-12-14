import re
from pathlib import Path


def test_the_day_sheet_env_keeps_photo_ocr_on_serverless(monkeypatch):
    # SIE_SERVERLESS_SUBSTITUTES replaces the live default ("ocr"): a sheet line of just "rerank" put photo reads on the local OCR,
    # which a live session refuses
    sheet = Path("bench/results/sie-sheet-2026-12-14/SIE-DAY-SHEET.md").read_text()
    line = re.search(r"^SIE_SERVERLESS_SUBSTITUTES=(\S+)", sheet, re.M)
    assert line, "no SIE_SERVERLESS_SUBSTITUTES line"
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "live")
    monkeypatch.setenv("SIE_SERVERLESS_SUBSTITUTES", line.group(1))
    from molbhav.intake.read import _photo_on_serverless

    assert _photo_on_serverless()
