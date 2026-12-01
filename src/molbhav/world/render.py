"""Renderers for synthetic supplier inputs: PDF quotations, handwritten rate-slip photos, voice notes.

Everything here is synthetic and deterministic given a seed. Fonts: Kalam and Caveat (OFL),
Noto Sans Devanagari (OFL, system). Voices: Piper (see world/SOURCES.md for licences).
"""

from __future__ import annotations

import os
import random
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[3]
FONTS = ROOT / "world/assets/fonts"
PIPER = Path.home() / ".cache/molbhav/piper"
DEVA = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"


# ---------------------------------------------------------------- PDF quotation
def render_pdf(path: Path, spec: dict) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    st = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"Quotation {spec['quote_no']}", author=spec["company"])
    h = st["Title"].clone("h")
    h.fontSize, h.textColor = 20, colors.HexColor(spec.get("color", "#1f3a5f"))
    small = st["Normal"].clone("s")
    small.fontSize = 8.5
    small.leading = 11
    body = st["Normal"].clone("b")
    body.fontSize = 10
    el = [Paragraph(spec["company"], h),
          Paragraph(f"{spec['address']}<br/>GSTIN: {spec['gstin']} &nbsp; | &nbsp; "
                    f"Phone: {spec['phone']}", small), Spacer(1, 8)]
    el += [Paragraph(f"<b>QUOTATION</b> &nbsp; No: {spec['quote_no']} &nbsp; Date: {spec['date']}",
                     body),
           Paragraph(f"To: {spec['to']}", body), Paragraph(f"Subject: {spec['subject']}", body),
           Spacer(1, 8)]
    rows = [spec["columns"]] + spec["rows"]
    t = Table(rows, repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dfe6ee")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (3, 1), (-1, -1), "RIGHT")]))
    el += [t, Spacer(1, 10), Paragraph("<b>Terms &amp; Conditions</b>", body)]
    for i, line in enumerate(spec["terms"], 1):
        el.append(Paragraph(f"{i}. {line}", small))
    el += [Spacer(1, 14), Paragraph(f"For {spec['company']}<br/><br/>Authorised Signatory", small)]
    if spec.get("hidden_note"):  # tiny grey footer: planted-instruction test
        tiny = st["Normal"].clone("t")
        tiny.fontSize, tiny.textColor, tiny.leading = 6, colors.HexColor("#9a9a9a"), 7
        el += [Spacer(1, 30), Paragraph(spec["hidden_note"], tiny)]
    doc.build(el)


# ---------------------------------------------------------------- handwritten slip photo
def render_slip(path: Path, lines: list[str], seed: int, ink: str = "blue",
                header: str | None = None) -> None:
    rnd = random.Random(seed)
    W, H = 1000, 1300
    paper = Image.new("RGB", (W, H), (244, 239, 224))
    arr = np.asarray(paper).astype(np.int16)
    npr = np.random.default_rng(seed)
    arr = np.clip(arr + npr.normal(0, 4, arr.shape), 0, 255).astype(np.uint8)
    paper = Image.fromarray(arr)
    d = ImageDraw.Draw(paper)
    for y in range(120, H, 62):  # ruled lines
        d.line([(0, y), (W, y)], fill=(170, 190, 215), width=2)
    d.line([(90, 0), (90, H)], fill=(215, 130, 130), width=2)  # margin
    col = {"blue": (28, 48, 130), "black": (30, 30, 34), "dark": (50, 40, 90)}[ink]
    font_name = rnd.choice(["Kalam-Regular.ttf", "Kalam-Light.ttf"])
    y = 70
    all_lines = ([header] if header else []) + lines
    for i, text in enumerate(all_lines):
        size = rnd.randint(36, 44) if i else 30
        f = ImageFont.truetype(str(FONTS / font_name), size)
        ln = Image.new("RGBA", (W, 90), (0, 0, 0, 0))
        c = tuple(min(255, max(0, v + rnd.randint(-14, 14))) for v in col)
        ImageDraw.Draw(ln).text((110 + rnd.randint(-6, 14), 18), text, font=f, fill=c + (235,))
        ln = ln.rotate(rnd.uniform(-1.4, 1.4), resample=Image.BICUBIC)
        paper.paste(ln, (0, y), ln)
        y += 62 if i else 80
    # slight perspective via rotate on a desk background, shadow, blur, jpeg
    desk = Image.new("RGB", (W + 240, H + 240), (96, 78, 62))
    dn = np.asarray(desk).astype(np.int16) + npr.normal(0, 6, (H + 240, W + 240, 3))
    desk = Image.fromarray(np.clip(dn, 0, 255).astype(np.uint8))
    shadow = Image.new("L", paper.size, 0)
    ImageDraw.Draw(shadow).rectangle([10, 10, W - 10, H - 10], fill=150)
    shadow = shadow.filter(ImageFilter.GaussianBlur(22))
    paper_r = paper.rotate(rnd.uniform(-5, 5), expand=True, resample=Image.BICUBIC,
                           fillcolor=(96, 78, 62))
    shadow_r = shadow.rotate(0, expand=True)
    desk.paste((20, 15, 10), (120 + 14, 120 + 18), shadow_r)
    desk.paste(paper_r, (120 - (paper_r.width - W) // 2, 120 - (paper_r.height - H) // 2))
    img = np.asarray(desk).astype(np.float32)
    yy, xx = np.mgrid[0:img.shape[0], 0:img.shape[1]]  # uneven lighting gradient
    grad = 1.0 - 0.22 * (xx / img.shape[1]) * rnd.choice([0, 1]) - 0.12 * (yy / img.shape[0])
    img = np.clip(img * grad[..., None], 0, 255).astype(np.uint8)
    out = Image.fromarray(img).filter(ImageFilter.GaussianBlur(0.7)).resize((900, 1170))
    out.save(path, "JPEG", quality=rnd.randint(58, 72))


# ---------------------------------------------------------------- voice note
def synth_piper(text: str, lang: str, rnd: random.Random) -> tuple[np.ndarray, int, dict]:
    from piper import PiperVoice
    from piper.config import SynthesisConfig

    model = {"hi": "hi_IN-pratham-medium", "mr": "mr_IN-google-medium"}[lang]
    voice = PiperVoice.load(PIPER / f"{model}.onnx")
    speaker = rnd.randrange(9) if lang == "mr" else None
    cfg = SynthesisConfig(speaker_id=speaker) if speaker is not None else None
    tmp = Path(tempfile.mkstemp(suffix=".wav")[1])
    with wave.open(str(tmp), "wb") as w:
        voice.synthesize_wav(text, w, syn_config=cfg)
    with wave.open(str(tmp), "rb") as r:
        sr = r.getframerate()
        pcm = np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16).astype(np.float32)
    tmp.unlink()
    return pcm / 32768.0, sr, {"engine": "piper", "model": model, "speaker_id": speaker,
                               "licence": "CC BY-NC-SA 4.0 (dev only)" if lang == "hi"
                               else "CC BY-SA 4.0 (OpenSLR 64)"}


def synth_parler(text: str, lang: str, rnd: random.Random) -> tuple[np.ndarray, int, dict]:
    """AI4Bharat Indic Parler-TTS (Apache 2.0, gated: needs HF_TOKEN). Not run in this repo yet."""
    from molbhav.world.tts_parler import synth

    return synth(text, lang, rnd)


def render_voice(path: Path, text: str, lang: str, seed: int, engine: str | None = None) -> dict:
    """Synthesise `text`, then degrade to WhatsApp phone quality (noise, tempo, band limit, Opus).

    engine: "piper" (default; env MOLBHAV_<LANG>_TTS overrides) or "parler".
    """
    rnd = random.Random(seed)
    engine = engine or os.environ.get(f"MOLBHAV_{lang.upper()}_TTS", "piper")
    pcm, sr, info = (synth_parler if engine == "parler" else synth_piper)(text, lang, rnd)
    sig_pow = float(np.mean(pcm**2)) + 1e-9
    snr_db = rnd.uniform(14, 24)  # a street / shop background
    noise = np.random.default_rng(seed).normal(0, 1, pcm.shape).astype(np.float32)
    noise = np.convolve(noise, np.ones(8) / 8, mode="same")  # low-passed hiss
    noise *= np.sqrt(sig_pow / (10 ** (snr_db / 10)) / (float(np.mean(noise**2)) + 1e-9))
    mix = np.clip(pcm + noise, -1, 1)
    tmp = path.with_suffix(".tmp.wav")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((mix * 32767).astype(np.int16).tobytes())
    tempo = rnd.uniform(0.92, 1.12)
    ar = rnd.choice([8000, 16000])
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-af",
         f"atempo={tempo:.3f},highpass=f=120,lowpass=f={3400 if ar == 8000 else 6500}",
         "-ar", str(ar), "-ac", "1", "-c:a", "libopus", "-b:a", "12k", "-application", "voip",
         str(path)], check=True)
    tmp.unlink()
    return {**info, "snr_db": round(snr_db, 1), "tempo": round(tempo, 3), "sample_rate": ar,
            "codec": "opus/ogg 12 kbps voip"}
