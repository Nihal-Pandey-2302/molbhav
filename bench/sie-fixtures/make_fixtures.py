"""Self-made test inputs for the sie smoke test (not world's labelled data). Synthetic text only.
Voice uses edge-tts (a public online TTS service); images and PDFs are rendered locally.
Run: uv run python bench/sie-fixtures/make_fixtures.py
"""

import asyncio
import json
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen import canvas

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
VOICES = {"hi": "hi-IN-SwaraNeural", "mr": "mr-IN-AarohiNeural"}
with (OUT / "truth.json").open("w") as _f:
    json.dump({"voice": TEXTS, "slip": SLIPS}, _f, ensure_ascii=False, indent=1)


async def tts():
    import edge_tts

    for lang, text in TEXTS.items():
        mp3 = OUT / f"voice_{lang}.mp3"
        await edge_tts.Communicate(text, VOICES[lang]).save(str(mp3))
        subprocess.run(  # noqa: ASYNC221
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(mp3),
                "-ar",
                "16000",
                "-ac",
                "1",
                str(OUT / f"voice_{lang}.wav"),
            ],
            check=True,
        )
        mp3.unlink()


asyncio.run(tts())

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
print(sorted(p.name for p in OUT.iterdir()))
