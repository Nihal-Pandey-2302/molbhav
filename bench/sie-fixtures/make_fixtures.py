"""Self-made test inputs for the sie smoke test (not world's labelled data). Synthetic text only.
Voice uses Piper (local, offline), the same voices as world's render.py: hi_IN-pratham-medium
(CC BY-NC-SA 4.0) for Hindi, mr_IN-google-medium speaker 0 (CC BY-SA 4.0) for Marathi, models in
~/.cache/molbhav/piper/; written as 16 kHz mono 16-bit WAV. Images and PDFs are rendered locally.
Run: uv run python bench/sie-fixtures/make_fixtures.py [--voice-only]
(--voice-only rewrites voice_*.wav and truth.json and leaves the PNG/PDF fixtures as they are.)
"""

import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

OUT = Path(__file__).parent / "files"
OUT.mkdir(exist_ok=True)
TEXTS = {
    "hi": "सरिया बारह एमएम का रेट अट्ठावन रुपये किलो है, जीएसटी अलग, डिलीवरी फ्री, पेमेंट पंद्रह दिन में",
    "mr": "बारा एमएम सळईचा भाव अठ्ठावन रुपये किलो आहे, जीएसटी वेगळा, वाहतूक मोफत, पेमेंट पंधरा दिवसात",
}
SLIPS = {  # with digits, as on a rate slip
    "hi": "सरिया 12 मिमी  रेट 58/- किलो\nGST अलग, डिलीवरी फ्री\nपेमेंट 15 दिन",
    "mr": "सळई 12 मिमी  भाव ५८/- किलो\nGST वेगळा, वाहतूक मोफत\nपेमेंट १५ दिवस",
}
PIPER = Path.home() / ".cache/molbhav/piper"
PIPER_VOICES = {"hi": ("hi_IN-pratham-medium", None), "mr": ("mr_IN-google-medium", 0)}
with (OUT / "truth.json").open("w") as _f:
    json.dump({"voice": TEXTS, "slip": SLIPS}, _f, ensure_ascii=False, indent=1)


def tts() -> None:
    from piper import PiperVoice
    from piper.config import SynthesisConfig

    for lang, text in TEXTS.items():
        model, speaker = PIPER_VOICES[lang]
        voice = PiperVoice.load(PIPER / f"{model}.onnx")
        cfg = SynthesisConfig(speaker_id=speaker) if speaker is not None else None
        with tempfile.TemporaryDirectory() as td:
            raw = Path(td) / "raw.wav"
            for attempt in range(4):  # Piper now and then yields no audio: retry
                with wave.open(str(raw), "wb") as w:
                    voice.synthesize_wav(text, w, syn_config=cfg)
                with wave.open(str(raw), "rb") as r:
                    if r.getnframes():
                        break
                if attempt == 3:
                    raise RuntimeError(f"Piper produced no audio for {lang}")
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-ar", "16000", "-ac", "1",
                 "-c:a", "pcm_s16le", "-bitexact", "-map_metadata", "-1",
                 str(OUT / f"voice_{lang}.wav")],
                check=True,
            )  # fmt: skip


def images_and_pdfs() -> None:
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.pdfgen import canvas

    font = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf", 44)
    for lang, text in SLIPS.items():
        img = Image.new("RGB", (1000, 360), "white")
        ImageDraw.Draw(img).multiline_text((40, 40), text, font=font, fill="black", spacing=20)
        img.save(OUT / f"slip_{lang}.png")
        img.save(OUT / f"scan_{lang}.pdf")  # image-only PDF: needs OCR

    c = canvas.Canvas(str(OUT / "quote_en.pdf"))
    y = 800
    for line in [
        "Shree Steel Traders - Quotation Q-1042",
        "Item: TMT bar 12 mm Fe500D",
        "Qty: 2 tonne",
        "Rate: Rs 58,500 per tonne + GST 18%",
        "Freight: extra, Rs 1,200",
        "Payment: 15 days credit",
    ]:
        c.drawString(60, y, line)
        y -= 24
    c.save()


tts()
if "--voice-only" not in sys.argv:
    images_and_pdfs()
print(sorted(p.name for p in OUT.iterdir()))
