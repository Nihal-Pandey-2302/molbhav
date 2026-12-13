import json
import shutil
import subprocess

import pytest

from molbhav.world import redact

TEXT = ("Shree Traders, Wakad. Call +91 98765 43210 or 9876543210 / 020-2712 3456. GSTIN 27AAXFS4417M1Z7, "
        "PAN AAXFS4417M. mail rajesh.k@gmail.com, pay rajesh@okhdfcbank. A/c 123456789012 IFSC HDFC0001234. "
        "Aadhaar 1234 5678 9012. www.shree.in Rajesh Kumar. 12mm Fe500D 55,800 per ton + GST. "
        "Rate 56000 58500, qty 2.5 t, PIN 411057.")


def test_text_redaction_removes_identifiers_and_keeps_prices():
    out, found = redact.redact_text(TEXT, names=["Shree Traders", "Rajesh Kumar"])
    for leak in ("98765", "9876543210", "2712", "27AAXFS4417M1Z7", "AAXFS4417M", "gmail", "okhdfcbank",
                 "123456789012", "HDFC0001234", "1234 5678", "shree.in", "Rajesh", "Shree Traders"):
        assert leak not in out, leak
    for keep in ("12mm Fe500D", "55,800", "56000 58500", "2.5 t", "411057"):
        assert keep in out, keep
    assert found["PHONE"] >= 3 and found["GSTIN"] == 1 and found["NAME"] == 2


@pytest.mark.skipif(shutil.which("pdftoppm") is None or shutil.which("pdftotext") is None,
                    reason="needs poppler")
def test_pdf_redaction_blacks_out_matches_and_leaves_no_text_layer(tmp_path):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    src = tmp_path / "q.pdf"
    c = canvas.Canvas(str(src), pagesize=A4)
    c.setTitle("Quotation Shree Traders")
    for i, line in enumerate(["Shree Traders, Wakad, Pune", "GSTIN 27AAXFS4417M1Z7   Ph +91 98765 43210",
                              "TMT Fe500D 12 mm   2 MT   Rs 55,800 + 18% GST", "Freight extra at actual."]):
        c.drawString(60, 780 - 24 * i, line)
    c.save()
    rep = redact.run([src], tmp_path / "out", names=["Shree", "Traders"])
    r = rep["files"]["q.pdf"]
    assert r["found"].get("GSTIN", 0) >= 1 and r["found"].get("PHONE", 0) >= 1
    dst = tmp_path / "out" / "q.pdf"
    assert subprocess.run(["pdftotext", str(dst), "-"], capture_output=True, text=True,
                          check=False).stdout.strip() == ""
    meta = subprocess.run(["pdfinfo", str(dst)], capture_output=True, text=True,
                          check=False).stdout
    assert "Shree" not in meta
    assert json.loads((tmp_path / "out" / "redaction_report.json").read_text())["files"]["q.pdf"]


def test_image_exif_removed_and_boxes_blacked(tmp_path):
    from PIL import Image

    img = Image.new("RGB", (100, 100), (255, 255, 255))
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"  # Make
    src = tmp_path / "s.jpg"
    img.save(src, exif=exif)
    assert Image.open(src).getexif().get(0x010F) == "PhoneMaker"
    rep = redact.run([src], tmp_path / "o", boxes=[(0.0, 0.0, 0.5, 0.5)])
    out = Image.open(tmp_path / "o" / "s.jpg")
    assert not out.getexif().get(0x010F)
    assert out.getpixel((10, 10))[0] < 30 and out.getpixel((90, 90))[0] > 200
    assert rep["files"]["s.jpg"]["needs_human_review"] is True


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_audio_metadata_stripped(tmp_path):
    src = tmp_path / "v.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=1",
                    "-metadata", "title=Rajesh Kumar", "-metadata", "artist=Shree Traders", str(src)], check=True)
    redact.run([src], tmp_path / "o")
    tags = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json",
                           str(tmp_path / "o" / "v.ogg")], capture_output=True, text=True,
                          check=False).stdout
    assert "Rajesh" not in tags and "Shree" not in tags


def test_raw_files_are_never_modified_or_written_into_the_repo(tmp_path):
    src = tmp_path / "raw.txt"
    src.write_text("call 9876543210")
    redact.run([src], tmp_path / "o")
    assert src.read_text() == "call 9876543210"
    assert (tmp_path / "o" / "raw.txt").read_text() == "call [PHONE]"
