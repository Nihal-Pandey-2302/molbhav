"""Renderers for synthetic supplier inputs: PDF quotations, handwritten rate-slip photos, voice notes.

Everything here is synthetic and deterministic given a seed. Fonts: Kalam and Caveat (OFL),
Noto Sans Devanagari (OFL, system). Voices: Piper (see world/SOURCES.md for licences).
"""

from __future__ import annotations

import os
import random
import re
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
# Contact details printed on rendered quotations must be obviously fictional (coord, 2026-12-03 23:35):
# an all-zero phone number and a GSTIN with X placeholders, so no render can name a real business.
FICTIONAL_PHONE = "+91 00000 00000"
FICTIONAL_GSTIN = "27XXXXX0000X1Z0"


def check_fictional_contacts(spec: dict) -> None:
    """Refuse to render a quotation whose phone or GSTIN could belong to someone real."""
    digits = re.sub(r"\D", "", str(spec.get("phone", "")))
    digits = digits.removeprefix("91")
    if digits.strip("0"):
        raise ValueError(f"phone {spec.get('phone')!r} is not fictional: use render.FICTIONAL_PHONE")
    if "gstin" in spec and "XXXXX" not in str(spec["gstin"]):
        raise ValueError(f"GSTIN {spec['gstin']!r} is not fictional: use render.FICTIONAL_GSTIN")
# Piper voice per language (the default engine of render_voice) and the licence note each voice
# writes into labels.json `tts.licence`. world/AUDIO-LICENCES.md is generated from these.
PIPER_MODELS = {"hi": "hi_IN-pratham-medium", "mr": "mr_IN-google-medium",
                "en": "en_US-libritts_r-medium"}
PIPER_LICENCE_NOTES = {"hi": "CC BY-NC-SA 4.0 (dev only)", "mr": "CC BY-SA 4.0 (OpenSLR 64)",
                       "en": "CC BY 4.0 (LibriTTS-R, US accent)"}


# ---------------------------------------------------------------- PDF quotation
def render_pdf(path: Path, spec: dict) -> None:
    check_fictional_contacts(spec)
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


# ---------------------------------------------------------------- image-only PDF (scanned style)
LATIN = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
LATIN_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
DEVA_B = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"


def _runs(text: str) -> list[tuple[bool, str]]:
    out: list[tuple[bool, str]] = []
    for ch in text:
        deva = "\u0900" <= ch <= "\u097f"
        if ch in " ,.:-()/%+&|" and out:
            deva = out[-1][0]  # punctuation and spaces stick to the neighbouring run
        if out and out[-1][0] == deva:
            out[-1] = (deva, out[-1][1] + ch)
        else:
            out.append((deva, ch))
    return out


def _mixed_len(text: str, size: int, bold: bool = False) -> float:
    n = 0.0
    for deva, run in _runs(text):
        f = ImageFont.truetype((DEVA_B if bold else DEVA) if deva else (LATIN_B if bold else LATIN), size)
        n += f.getlength(run)
    return n


def _draw_mixed(d: ImageDraw.ImageDraw, x: float, y: float, text: str, size: int,
                bold: bool = False, fill=(20, 20, 20)) -> None:
    for deva, run in _runs(text):
        f = ImageFont.truetype((DEVA_B if bold else DEVA) if deva else (LATIN_B if bold else LATIN), size)
        d.text((x, y), run, font=f, fill=fill)
        x += f.getlength(run)


def render_pdf_image(path: Path, spec: dict, seed: int = 0, scan: bool = False) -> None:
    """A quotation as a scanned page (image inside a PDF): used where Devanagari must shape right."""
    check_fictional_contacts(spec)
    rnd = random.Random(seed)
    W, H = 1240, 1754
    img = Image.new("RGB", (W, H), (252, 252, 250))
    d = ImageDraw.Draw(img)
    y = 80
    _draw_mixed(d, 80, y, spec["company"], 54, True, (31, 58, 95)); y += 80
    _draw_mixed(d, 80, y, f"{spec['address']}   GSTIN: {spec['gstin']}   Ph: {spec['phone']}", 24); y += 40
    d.line([(80, y), (W - 80, y)], fill=(31, 58, 95), width=3); y += 30
    _draw_mixed(d, 80, y, f"{spec['title']}   No: {spec['quote_no']}   {spec['date']}", 30, True); y += 50
    _draw_mixed(d, 80, y, spec["to"], 28); y += 60
    xs = [80, 160, 640, 760, 860, 960, 1100]
    cols = spec["columns"]
    d.rectangle([80, y, W - 80, y + 54], fill=(223, 230, 238))
    for x, c in zip(xs, cols):
        _draw_mixed(d, x + 6, y + 10, c, 24, True)
    y += 54
    for row in spec["rows"]:
        for x, c in zip(xs, row):
            _draw_mixed(d, x + 6, y + 12, c, 25)
        d.line([(80, y + 58), (W - 80, y + 58)], fill=(150, 150, 150), width=1)
        y += 58
    y += 40
    _draw_mixed(d, 80, y, spec["terms_title"], 28, True); y += 46
    for i, t in enumerate(spec["terms"], 1):
        for k, ln in enumerate(_wrap_plain(f"{i}. {t}", 26, W - 200)):
            _draw_mixed(d, 100, y, ln, 26); y += 38
    y += 60
    _draw_mixed(d, W - 560, y, spec["signoff"], 26)
    arr = np.asarray(img.rotate(rnd.uniform(-0.6, 0.6), fillcolor=(252, 252, 250))).astype(np.int16)
    arr = np.clip(arr + np.random.default_rng(seed).normal(0, 3, arr.shape), 0, 255).astype(np.uint8)
    out = Image.fromarray(arr)
    if scan:  # a WhatsApp-forwarded scan: greyscale, skewed, low resolution, recompressed, a fold line
        d = ImageDraw.Draw(out)
        y = rnd.randint(H // 3, 2 * H // 3)
        d.line([(0, y), (W, y + rnd.randint(-6, 6))], fill=(170, 170, 165), width=3)
        out = out.convert("L").rotate(rnd.uniform(-2.5, 2.5), fillcolor=250)
        out = out.resize((int(W * 0.66), int(H * 0.66)), Image.BILINEAR).convert("RGB")
        import io

        buf = io.BytesIO()
        out.save(buf, "JPEG", quality=rnd.randint(32, 45))
        out = Image.open(buf).convert("RGB")
    out.save(path, "PDF", resolution=100.0 if scan else 150.0)


def _wrap_plain(text: str, size: int, width: float) -> list[str]:
    out, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}".strip()
        if _mixed_len(t, size) > width and cur:
            out.append(cur)
            cur = w
        else:
            cur = t
    return out + ([cur] if cur else [])


def _wrap(lines: list[str], font_name: str, size: int, width: float) -> list[str]:
    f = ImageFont.truetype(str(FONTS / font_name), size)
    out = []
    for text in lines:
        cur = ""
        for w in text.split():
            t = f"{cur} {w}".strip()
            if f.getlength(t) > width and cur:
                out.append(cur)
                cur = w
            else:
                cur = t
        out.append(cur)
    return out


# ---------------------------------------------------------------- handwritten slip photo
def render_slip(path: Path, lines: list[str], seed: int, ink: str = "blue",
                header: str | None = None, hard: bool = False, strike: set[str] | None = None,
                crumple: bool = False, forwarded: bool = False) -> None:
    """A handwritten-style rate slip photo. `hard`: pencil-light ink, strong tilt, blur and shadow, heavy
    JPEG (a slip that is difficult to read). `strike`: lines drawn with a line through them (a
    crossed-out old rate)."""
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
    if hard:
        col = (92, 92, 112)
    font_name = rnd.choice(["Kalam-Regular.ttf", "Kalam-Light.ttf"])
    y = 70
    all_lines = ([header] if header else []) + _wrap(lines, font_name, 40, W - 200)
    for i, text in enumerate(all_lines):
        size = rnd.randint(36, 44) if i else 30
        f = ImageFont.truetype(str(FONTS / font_name), size)
        ln = Image.new("RGBA", (W, 90), (0, 0, 0, 0))
        c = tuple(min(255, max(0, v + rnd.randint(-14, 14))) for v in col)
        x0 = 110 + rnd.randint(-6, 14)
        ImageDraw.Draw(ln).text((x0, 18), text, font=f, fill=c + ((170 if hard else 235),))
        if strike and text in strike:
            ImageDraw.Draw(ln).line([(x0 - 6, 44), (x0 + f.getlength(text) + 6, 36)], fill=c + (230,), width=4)
        ln = ln.rotate(rnd.uniform(-1.4, 1.4), resample=Image.BICUBIC)
        paper.paste(ln, (0, y), ln)
        y += 62 if i else 80
    if crumple:  # creases, a keystone warp and a thumb in the corner: a slip photographed in a hurry
        paper = _crumple(paper, rnd, npr)
    # slight perspective via rotate on a desk background, shadow, blur, jpeg
    desk = Image.new("RGB", (W + 240, H + 240), (96, 78, 62))
    dn = np.asarray(desk).astype(np.int16) + npr.normal(0, 6, (H + 240, W + 240, 3))
    desk = Image.fromarray(np.clip(dn, 0, 255).astype(np.uint8))
    shadow = Image.new("L", paper.size, 0)
    ImageDraw.Draw(shadow).rectangle([10, 10, W - 10, H - 10], fill=150)
    shadow = shadow.filter(ImageFilter.GaussianBlur(22))
    paper_r = paper.rotate(rnd.uniform(-5, 5) * (1.8 if hard else 1), expand=True, resample=Image.BICUBIC,
                           fillcolor=(96, 78, 62))
    shadow_r = shadow.rotate(0, expand=True)
    desk.paste((20, 15, 10), (120 + 14, 120 + 18), shadow_r)
    desk.paste(paper_r, (120 - (paper_r.width - W) // 2, 120 - (paper_r.height - H) // 2))
    img = np.asarray(desk).astype(np.float32)
    yy, xx = np.mgrid[0:img.shape[0], 0:img.shape[1]]  # uneven lighting gradient
    grad = 1.0 - 0.22 * (xx / img.shape[1]) * rnd.choice([0, 1]) - 0.12 * (yy / img.shape[0])
    img = np.clip(img * grad[..., None], 0, 255).astype(np.uint8)
    if hard:  # a dark band of shadow across the lower right, like a hand over the phone light
        yy2, xx2 = np.mgrid[0:img.shape[0], 0:img.shape[1]]
        band = 1.0 - 0.45 * np.clip((xx2 / img.shape[1] + yy2 / img.shape[0] - 0.9) / 0.6, 0, 1)
        img = np.clip(img * band[..., None], 0, 255).astype(np.uint8)
    out = Image.fromarray(img).filter(ImageFilter.GaussianBlur(1.5 if hard else 0.7)).resize((900, 1170))
    out.save(path, "JPEG", quality=rnd.randint(34, 44) if hard or crumple else rnd.randint(58, 72))
    if forwarded:  # forwarded on WhatsApp: shrunk and recompressed (once more than the photo)
        im = Image.open(path).convert("RGB")
        im = im.resize((int(im.width * 0.62), int(im.height * 0.62)), Image.BILINEAR)
        im.save(path, "JPEG", quality=rnd.randint(28, 38))


def _persp_coeffs(src, dst):
    a = []
    for (x, y), (u, v) in zip(dst, src, strict=True):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    res = np.linalg.lstsq(np.array(a, dtype=float), np.array(src, dtype=float).reshape(8), rcond=None)[0]
    return res.tolist()


def _crumple(paper: Image.Image, rnd: random.Random, npr) -> Image.Image:
    W, H = paper.size
    d = ImageDraw.Draw(paper, "RGBA")
    for _ in range(rnd.randint(5, 9)):  # creases: a dark line with a light edge
        x0, y0 = rnd.randint(0, W), rnd.randint(0, H)
        x1, y1 = x0 + rnd.randint(-W // 2, W // 2), y0 + rnd.randint(-H // 3, H // 3)
        d.line([(x0, y0), (x1, y1)], fill=(60, 55, 45, 70), width=rnd.randint(2, 5))
        d.line([(x0 + 3, y0 + 2), (x1 + 3, y1 + 2)], fill=(255, 255, 250, 90), width=2)
    d.ellipse([W - 150, H - 130, W + 60, H + 80], fill=(150, 110, 90, 200))  # a thumb
    k = rnd.uniform(0.04, 0.11)  # keystone: one side of the paper is closer to the lens
    corners = [(0, 0), (W, 0), (W, H), (0, H)]
    warped = [(rnd.uniform(0, k) * W, rnd.uniform(0, k) * H), (W - rnd.uniform(0, k * 0.4) * W, rnd.uniform(0, k * 0.4) * H),
              (W - rnd.uniform(0, k * 0.4) * W, H - rnd.uniform(0, k * 0.4) * H), (rnd.uniform(0, k) * W, H - rnd.uniform(0, k) * H)]
    out = paper.transform(paper.size, Image.PERSPECTIVE, _persp_coeffs(corners, warped), Image.BICUBIC,
                          fillcolor=(96, 78, 62))
    arr = np.asarray(out).astype(np.float32)
    n = npr.normal(0, 1, (H // 40 + 2, W // 40 + 2))  # blotchy shading
    shade = np.asarray(Image.fromarray(((n - n.min()) / (np.ptp(n) + 1e-6) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC)) / 255
    arr *= (0.9 + 0.14 * shade)[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


# ---------------------------------------------------------------- voice note
_VOICES: dict = {}


def synth_piper(text: str, lang: str, rnd: random.Random, model: str | None = None) -> tuple[np.ndarray, int, dict]:
    try:
        from piper import PiperVoice
        from piper.config import SynthesisConfig
    except ImportError as exc:  # piper-tts is only in the 'world' dependency group
        raise RuntimeError("voice synthesis needs piper-tts: uv sync --group world") from exc

    model = model or PIPER_MODELS[lang]
    voice = _VOICES.get(model)
    if voice is None:  # loading a voice takes about a second: keep it for the next reply
        voice = _VOICES[model] = PiperVoice.load(PIPER / f"{model}.onnx")
    speaker = {"mr": rnd.randrange(9), "en": rnd.randrange(904)}.get(lang)
    cfg = SynthesisConfig(speaker_id=speaker) if speaker is not None else None
    tmp = Path(tempfile.mkstemp(suffix=".wav")[1])
    for attempt in range(4):  # Piper now and then yields no audio (empty WAV): retry
        try:
            with wave.open(str(tmp), "wb") as w:
                voice.synthesize_wav(text, w, syn_config=cfg)
            with wave.open(str(tmp), "rb") as r:
                sr = r.getframerate()
                pcm = np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16).astype(np.float32)
            if pcm.size:
                break
        except wave.Error:
            if attempt == 3:
                raise
    tmp.unlink()
    return pcm / 32768.0, sr, {"engine": "piper", "model": model, "speaker_id": speaker,
                               "licence": PIPER_LICENCE_NOTES[lang]}


def synth_parler(text: str, lang: str, rnd: random.Random) -> tuple[np.ndarray, int, dict]:
    """AI4Bharat Indic Parler-TTS (Apache 2.0, gated: needs HF_TOKEN). Not run in this repo yet."""
    from molbhav.world.tts_parler import synth

    return synth(text, lang, rnd)


VOICE_PROFILES = {  # snr range (dB), sample rates to choose from, background rumble and clicks
    "phone": ((14, 24), (8000, 16000), False),
    "noisy": ((4, 9), (8000,), True),  # a shop floor or a truck yard behind the voice
    "clear": ((30, 40), (16000,), False),
}


def render_voice(path: Path, text: str, lang: str, seed: int, engine: str | None = None,
                 profile: str = "phone", model: str | None = None) -> dict:
    """Synthesise `text`, then degrade to WhatsApp phone quality (noise, tempo, band limit, Opus).

    engine: "piper" (default; env MOLBHAV_<LANG>_TTS overrides) or "parler".
    """
    rnd = random.Random(seed)
    engine = engine or os.environ.get(f"MOLBHAV_{lang.upper()}_TTS", "piper")
    if engine == "parler":
        pcm, sr, info = synth_parler(text, lang, rnd)
    elif model:
        pcm, sr, info = synth_piper(text, lang, rnd, model)
    else:
        pcm, sr, info = synth_piper(text, lang, rnd)
    snr_range, rates, rumble = VOICE_PROFILES[profile]
    sig_pow = float(np.mean(pcm**2)) + 1e-9
    snr_db = rnd.uniform(*snr_range)  # a street / shop background
    noise = np.random.default_rng(seed).normal(0, 1, pcm.shape).astype(np.float32)
    noise = np.convolve(noise, np.ones(8) / 8, mode="same")  # low-passed hiss
    noise *= np.sqrt(sig_pow / (10 ** (snr_db / 10)) / (float(np.mean(noise**2)) + 1e-9))
    if rumble:  # low engine rumble plus now and then a clank
        t = np.arange(pcm.size) / sr
        rum = np.sin(2 * np.pi * rnd.uniform(40, 70) * t) + 0.5 * np.sin(2 * np.pi * rnd.uniform(90, 140) * t)
        rum *= np.sqrt(sig_pow / (10 ** ((snr_db + 3) / 10)) / (float(np.mean(rum**2)) + 1e-9))
        clank = np.zeros_like(pcm)
        for _ in range(max(1, pcm.size // sr // 2)):
            i = rnd.randrange(0, max(1, pcm.size - 800))
            clank[i:i + 400] += np.random.default_rng(i).normal(0, 1, min(400, pcm.size - i))[: pcm.size - i] * 0.25
        noise = noise + rum + clank * float(np.sqrt(sig_pow))
    mix = np.clip(pcm + noise, -1, 1)
    tmp = path.with_suffix(".tmp.wav")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((mix * 32767).astype(np.int16).tobytes())
    tempo = rnd.uniform(0.92, 1.12)
    ar = rnd.choice(list(rates))
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-af",
         f"atempo={tempo:.3f},highpass=f=120,lowpass=f={3400 if ar == 8000 else 6500}",
         "-ar", str(ar), "-ac", "1", "-c:a", "libopus", "-b:a", "12k", "-application", "voip",
         str(path)], check=True)
    tmp.unlink()
    return {**info, "snr_db": round(snr_db, 1), "tempo": round(tempo, 3), "sample_rate": ar,
            "codec": "opus/ogg 12 kbps voip", "profile": profile}
