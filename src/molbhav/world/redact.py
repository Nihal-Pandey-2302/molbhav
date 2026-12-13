"""Redact real supplier quotes before they go anywhere near git (FW4).

    uv run molbhav world redact FILE... --out world/real/redacted [--names names.txt] [--box x0,y0,x1,y1]...

Text (.txt, .md): phone numbers, GSTIN, PAN, e-mail, URLs, UPI ids, IFSC, Aadhaar-shaped and
account-shaped numbers, and every name in --names become `[PHONE]`, `[GSTIN]` ... Prices stay.
PDF: rendered to page images; every word that matches those patterns (found with pdftotext -bbox) and
every --box is blacked out; the output is an image-only PDF, so no text layer, no metadata.
Images (.jpg, .jpeg, .png): EXIF (GPS, device) removed; --box regions blacked out. Boxes are fractions
of width and height, x0,y0,x1,y1 in 0..1, applied to every page/image.
Audio (.ogg, .opus, .m4a, .mp3, .wav, .aac): metadata stripped, re-encoded mono Opus 16 kbps. Names and
numbers SPOKEN in a recording cannot be removed automatically: listen, and do not use a recording that
says a name or a phone number.

Every run writes `redaction_report.json` next to the outputs (per file: what was found, by category)
and marks `needs_human_review: true` for images and audio, where nothing is found automatically.
Raw files are never modified and never written under world/real/. Keep them in world/cache/real/raw/.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

PATTERNS: list[tuple[str, re.Pattern]] = [
    ("UPI", re.compile(r"\b[\w.\-]{2,}@(?:ok\w+|ybl|ibl|axl|paytm|upi|apl|sbi|hdfcbank|icici|axisbank|oksbi)\b", re.IGNORECASE)),
    ("EMAIL", re.compile(r"\b[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+\b")),
    ("URL", re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)),
    ("GSTIN", re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("IFSC", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")),
    ("AADHAAR", re.compile(r"(?<![\d,])\d{4}[ -]\d{4}[ -]\d{4}(?![\d,])")),
    ("PHONE", re.compile(r"(?<![\d,])(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?![\d,])|\+\d{1,3}[\s-]?\d[\d\s-]{7,13}\d"
                         r"|(?<![\d,])0\d{2,4}[\s-]\d{3,4}[\s-]?\d{3,5}(?![\d,])")),
    ("ACCOUNT", re.compile(r"(?<![\d,.])\d{9,18}(?![\d,.])")),
]
IMG_EXT = (".jpg", ".jpeg", ".png")
AUDIO_EXT = (".ogg", ".opus", ".m4a", ".mp3", ".wav", ".aac")


def redact_text(text: str, names: list[str] | None = None) -> tuple[str, Counter]:
    found: Counter = Counter()
    for name in sorted(names or [], key=len, reverse=True):
        if not name.strip():
            continue
        pat = re.compile(r"(?<!\w)" + re.escape(name.strip()) + r"(?!\w)", re.IGNORECASE)
        text, n = pat.subn("[NAME]", text)
        found["NAME"] += n
    for label, pat in PATTERNS:
        text, n = pat.subn(f"[{label}]", text)
        found[label] += n
    return text, found


def _words_to_boxes(pdf: Path, page: int, names: list[str]) -> list[tuple[float, float, float, float, str]]:
    """Word boxes (fractions of the page) whose text matches a PII pattern or a name."""
    out = subprocess.run(["pdftotext", "-bbox", "-f", str(page), "-l", str(page), str(pdf), "-"],
                         capture_output=True, text=True, check=False).stdout
    m = re.search(r'<page width="([\d.]+)" height="([\d.]+)"', out)
    if not m:
        return []
    w, h = float(m.group(1)), float(m.group(2))
    words = re.findall(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', out)
    boxes = []
    # match per line of words so numbers split by a space ("98765 43210") are caught
    texts = [t.replace("&amp;", "&") for *_b, t in words]
    joined = " ".join(texts)
    spans, pos = [], 0
    for t in texts:
        spans.append((pos, pos + len(t)))
        pos += len(t) + 1
    hits = []
    for label, pat in PATTERNS:
        hits += [(mm.start(), mm.end(), label) for mm in pat.finditer(joined)]
    for name in names:
        hits += [(mm.start(), mm.end(), "NAME") for mm in
                 re.finditer(r"(?<!\w)" + re.escape(name) + r"(?!\w)", joined, re.IGNORECASE) if name.strip()]
    for s, e, label in hits:
        for (x0, y0, x1, y1, _t), (a, b) in zip(words, spans, strict=True):
            if a < e and s < b:
                boxes.append((float(x0) / w, float(y0) / h, float(x1) / w, float(y1) / h, label))
    return boxes


def _blank(img, boxes) -> None:
    from PIL import ImageDraw

    d = ImageDraw.Draw(img)
    W, H = img.size
    for x0, y0, x1, y1, *_ in boxes:
        pad = 0.004
        d.rectangle([(x0 - pad) * W, (y0 - pad) * H, (x1 + pad) * W, (y1 + pad) * H], fill=(0, 0, 0))


def redact_pdf(src: Path, dst: Path, names: list[str], boxes: list[tuple]) -> dict:
    from PIL import Image

    pages_found: Counter = Counter()
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(["pdftoppm", "-r", "150", "-png", str(src), f"{td}/p"], check=True)
        imgs = []
        for i, png in enumerate(sorted(Path(td).glob("p-*.png")), start=1):
            auto = _words_to_boxes(src, i, names)
            for *_b, label in auto:
                pages_found[label] += 1
            img = Image.open(png).convert("RGB")
            _blank(img, auto + [(*b, "BOX") for b in boxes])
            imgs.append(img)
        imgs[0].save(dst, "PDF", resolution=150.0, save_all=True, append_images=imgs[1:])
    text_layer = subprocess.run(["pdftotext", str(src), "-"], capture_output=True, text=True,
                                check=False).stdout
    return {"found": dict(pages_found), "text_layer_in_source": bool(text_layer.strip()),
            "needs_human_review": not text_layer.strip()}  # a scanned PDF has no words to match


def redact_image(src: Path, dst: Path, boxes: list[tuple]) -> dict:
    from PIL import Image

    img = Image.open(src).convert("RGB")  # a fresh image drops EXIF and every other tag
    _blank(img, [(*b, "BOX") for b in boxes])
    img.save(dst, "PNG" if dst.suffix.lower() == ".png" else "JPEG", quality=88)
    return {"found": {"BOX": len(boxes)}, "needs_human_review": True}


def redact_audio(src: Path, dst: Path) -> dict:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-map_metadata", "-1", "-vn",
                    "-ac", "1", "-ar", "16000", "-c:a", "libopus", "-b:a", "16k", str(dst)], check=True)
    return {"found": {}, "needs_human_review": True,
            "note": "metadata removed; spoken names and numbers are NOT removed: listen to it"}


def run(files: list[Path], out: Path, names: list[str] | None = None, boxes: list[tuple] | None = None) -> dict:
    names, boxes = names or [], boxes or []
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {"files": {}}
    for f in files:
        ext = f.suffix.lower()
        if ext in (".txt", ".md"):
            text, found = redact_text(f.read_text(errors="replace"), names)
            (out / f.name).write_text(text)
            rep = {"found": dict(found), "needs_human_review": False}
        elif ext == ".pdf":
            rep = redact_pdf(f, out / f.name, names, boxes)
        elif ext in IMG_EXT:
            rep = redact_image(f, out / f.name, boxes)
        elif ext in AUDIO_EXT:
            dst = out / (f.stem + ".ogg")
            rep = redact_audio(f, dst)
        else:
            rep = {"skipped": f"unsupported type {ext}"}
        rep["output"] = (out / (f.stem + ".ogg" if ext in AUDIO_EXT else f.name)).name if "skipped" not in rep else None
        report["files"][f.name] = rep
    (out / "redaction_report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main(argv: list[str] | None = None) -> int:
    import argparse

    p = argparse.ArgumentParser(description="redact real supplier quotes")
    p.add_argument("files", nargs="+")
    p.add_argument("--out", required=True)
    p.add_argument("--names", help="file with one name per line (people, firms) to replace by [NAME]")
    p.add_argument("--box", action="append", default=[], help="x0,y0,x1,y1 as fractions of the page, repeatable")
    a = p.parse_args(argv)
    for tool in ("pdftoppm", "pdftotext", "ffmpeg"):
        if shutil.which(tool) is None and any(f.lower().endswith((".pdf",) + AUDIO_EXT) for f in a.files):
            print(f"warning: {tool} not found; PDF and audio files cannot be redacted")
    names = [n for n in Path(a.names).read_text().splitlines() if n.strip()] if a.names else []
    boxes = [tuple(float(x) for x in b.split(",")) for b in a.box]
    rep = run([Path(f) for f in a.files], Path(a.out), names, boxes)
    for name, r in rep["files"].items():
        flag = "  REVIEW BY EYE/EAR" if r.get("needs_human_review") else ""
        print(f"{name}: {r.get('found', r.get('skipped'))}{flag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
