"""intake.read: turn an InboundMessage of any kind into text, with language and how it was read.

voice -> whisper (SIE extract, audio); photo -> PaddleOCR-VL, falling back to docling:ocr;
pdf -> docling (born-digital), falling back to docling's ocr profile when no text layer;
text -> as is. Numbers are where reading fails: `read_ex` also returns `NumberFlag`s for every
number read from voice or an image, so the agent can confirm instead of guessing. The digits
are kept exactly as read.
"""

from __future__ import annotations

import functools
import hashlib
import html
import inspect
import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path

from molbhav.contracts import InboundMessage
from molbhav.intake.lang import detect
from molbhav.sie import Sie
from molbhav.sie.client import log_cache_hit, step

WHISPER = "openai/whisper-large-v3-turbo"
PADDLE = "PaddlePaddle/PaddleOCR-VL-1.5:transformers"
DOCLING = "docling"
_MODEL_OF = {"sie_whisper": WHISPER, "sie_ocr": PADDLE, "sie_docling": DOCLING}
MIN_PDF_TEXT_CHARS = 20
LOW_CONF = 0.6
_WHISPER_LANG = {
    "hindi": "hi",
    "hi": "hi",
    "marathi": "mr",
    "mr": "mr",
    "english": "en",
    "en": "en",
}
_NUM = re.compile(r"[0-9०-९]+(?:[.,][0-9०-९]+)*")


@dataclass
class NumberFlag:
    text: str  # the digits exactly as read
    start: int
    end: int
    source: str  # "voice" | "photo" | "pdf_scan"
    low_confidence: bool  # True: the agent should confirm this number before using it


def plain_text(markdown: str) -> str:
    """OCR markdown to lines of text: table cells to one line per row, tags and bold dropped."""
    t = re.sub(r"</t[dh]>", " ", markdown, flags=re.IGNORECASE)
    t = re.sub(r"</tr>|<br\s*/?>", "\n", t, flags=re.IGNORECASE)
    t = html.unescape(re.sub(r"<[^>]+>", "", t)).replace("**", "")
    lines = (re.sub(r"[ \t]+", " ", ln).strip() for ln in t.splitlines())
    return "\n".join(ln for ln in lines if ln)


def _ocr_entity_text(res: dict) -> str:
    ents = res.get("entities") or []
    for e in ents:
        if isinstance(e, dict) and e.get("label") == "markdown":
            return plain_text(str(e.get("text", "")))
    return plain_text("\n".join(str(e.get("text", "")) for e in ents if isinstance(e, dict)))


def _whisper_conf(data: dict) -> float | None:
    segs = [s for s in (data.get("segments") or []) if isinstance(s, dict)]
    lps = [s["avg_logprob"] for s in segs if isinstance(s.get("avg_logprob"), (int, float))]
    return round(math.exp(sum(lps) / len(lps)), 3) if lps else None


def flag_numbers(text: str, source: str, confidence: float | None) -> list[NumberFlag]:
    low = confidence is None or confidence < LOW_CONF
    return [NumberFlag(m.group(), m.start(), m.end(), source, low) for m in _NUM.finditer(text)]


LEGACY_VERSION = "v1"  # the hand-bumped tag the first 1,800 cached reads were keyed with


@functools.lru_cache(maxsize=1)
def read_version() -> str:
    """The cache version, derived: a hash of the source of everything that decides the text of a read (the read step, page rendering,
    OCR text assembly, variants, routes) plus the reading model ids and the Serverless route table for them. Change any of it and
    every cached read has a new key, so a reader change can never serve a stale read; a fill done at one commit is exactly the
    one a run at that commit looks up."""
    from molbhav.sie import serverless as sl

    parts = [inspect.getsource(f) for f in (read_ex, ocr_pages, render_pages, _ocr_entity_text, plain_text, read_variant, _photo_on_serverless, _pdf_page_ocr)]
    parts.append(json.dumps([WHISPER, PADDLE, DOCLING, MIN_PDF_TEXT_CHARS, WHISPER_LANGS, _WHISPER_LANG, {m: [sl.SAME.get(m), sl.SUBSTITUTE.get(m)] for m in (WHISPER, PADDLE, DOCLING)}], sort_keys=True, ensure_ascii=False))
    return "auto-" + hashlib.sha256("\n".join(parts).encode()).hexdigest()[:12]


READ_VERSION = LEGACY_VERSION  # kept for old imports: the legacy tag


class ReadCacheMiss(RuntimeError):
    """Strict mode (MOLBHAV_READ_STRICT=1, used by run and eval): a voice, photo or PDF input was
    not in the read cache. Fill it first with `python -m molbhav.intake.fill_cache`."""


def _strict() -> bool:
    return os.environ.get("MOLBHAV_READ_STRICT", "") == "1"


def _live_read_allowed(path: Path) -> bool:
    """Strict mode still reads files the simulator renders during a run (bench/sim_out/) live,
    through the locked client; everything under world/ must come from the cache."""
    root = Path(os.environ.get("MOLBHAV_SIM_OUT", "bench/sim_out")).resolve()
    return path.resolve().is_relative_to(root)


def _cache_dir() -> Path | None:
    d = os.environ.get("MOLBHAV_READ_CACHE", "bench/cache/reads")
    return None if d == "off" else Path(d)


WHISPER_LANGS = {
    "mr": "mr"
}  # supplier languages whisper is told about (it auto-detects Marathi as Hindi)


def read_variant(kind: str, lang_hint: str | None) -> str:
    """The reading options that change the result; part of the cache key, so a read with the
    Marathi hint never overwrites the plain read of the same file."""
    return (
        f"language={WHISPER_LANGS[lang_hint]}"
        if kind == "voice" and lang_hint in WHISPER_LANGS
        else ""
    )


def _photo_on_serverless() -> bool:
    from molbhav.sie import serverless as sl

    return sl.enabled() and PADDLE in sl.route()


def _pdf_page_ocr() -> bool:
    """Image-only PDFs: OCR each rendered page (LightOnOCR on Serverless in live mode, PaddleOCR locally)
    instead of docling's OCR profile, which drops the sentences under the table. MOLBHAV_PDF_OCR=on/off;
    default on in live mode, off otherwise (the measured path and its read cache are unchanged)."""
    from molbhav.sie import serverless as sl

    v = os.environ.get("MOLBHAV_PDF_OCR", "auto")
    return v == "on" or (v == "auto" and sl.live_mode())


def render_pages(path: Path, max_pages: int = 3, dpi: int = 150) -> list[bytes]:
    """JPEG bytes of the first pages (poppler's pdftoppm)."""
    import subprocess
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        subprocess.run(
            ["pdftoppm", "-r", str(dpi), "-jpeg", "-l", str(max_pages), str(path), f"{d}/p"],
            check=True, capture_output=True, timeout=60,
        )  # fmt: skip
        return [f.read_bytes() for f in sorted(Path(d).glob("p-*.jpg"))]


def ocr_pages(s: Sie, path: Path) -> str:
    out = []
    for img in render_pages(path):
        item = {"images": [{"data": img, "format": "jpg"}]}
        out.append(_ocr_entity_text(s.extract_item(PADDLE, item, tag="image")))
    return "\n".join(t for t in out if t.strip())


_LEGACY: dict[str, str] = {}  # new key -> the key the same read had under the hand-bumped version


def _key(path: Path, kind: str, variant: str, version: str) -> str:
    tag = f"|{kind}|{version}" + (f"|{variant}" if variant else "")
    return hashlib.sha256(path.read_bytes() + tag.encode()).hexdigest()


def cache_key(path: Path, kind: str, variant: str = "") -> str:
    key = _key(path, kind, variant, read_version())
    _LEGACY[key] = _key(path, kind, variant, LEGACY_VERSION)
    return key


def _legacy_allowed() -> bool:
    """Old (hand-versioned) cached reads still serve outside strict mode (dev scripts, the replay demo); strict runs (run, eval, h2)
    use only reads made by the current reader. MOLBHAV_READ_LEGACY=on/off overrides."""
    v = os.environ.get("MOLBHAV_READ_LEGACY", "auto")
    return v == "on" or (v == "auto" and not _strict())


def _cache_get(key: str) -> dict | None:
    d = _cache_dir()
    if not d:
        return None
    for k in (key, _LEGACY.get(key) if _legacy_allowed() else None):
        f = d / f"{k}.json" if k else None
        if f and f.exists():
            return json.loads(f.read_text())
    return None


def _cache_put(key: str, rec: dict) -> None:
    d = _cache_dir()
    if d:
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{key}.json").write_text(json.dumps(rec, ensure_ascii=False))


@step("read")
def read_ex(
    msg: InboundMessage, client: Sie | None = None, lang_hint: str | None = None
) -> tuple[InboundMessage, list[NumberFlag]]:
    """Fill text, lang, read_by, read_confidence on a copy-in-place of msg; return it and the flags."""
    flags: list[NumberFlag] = []
    if msg.kind == "text":
        msg.text = msg.raw_text or ""
        msg.read_by = "as_is"
        msg.read_confidence = 1.0
        msg.lang = detect(msg.text, lang_hint)
        return msg, flags
    if not msg.raw_path:
        raise ValueError(f"{msg.kind} message {msg.msg_id} has no raw_path")
    path = Path(msg.raw_path)
    s = client or Sie()
    fmt = path.suffix.lstrip(".").lower()
    lang = None
    variant = read_variant(msg.kind, lang_hint)
    if msg.kind == "pdf" and _pdf_page_ocr():
        variant = (variant + "|pdf-page-ocr").lstrip("|")  # its own cache key: scanned PDFs read page by page
    if msg.kind == "photo" and _photo_on_serverless():
        # live mode reads photos on Serverless (LightOnOCR); an earlier local PaddleOCR read of the same
        # file (a measurement's cache) must not stand in for it, so the live read has its own key
        variant = (variant + "|ocr-serverless").lstrip("|")
    key = cache_key(path, msg.kind, variant)
    hit = _cache_get(key)
    if hit:  # the same file was read before: no model call
        log_cache_hit("extract", _MODEL_OF.get(hit["read_by"], hit["read_by"]), msg.kind, key)
        msg.text, msg.read_by = hit["text"], hit["read_by"]
        msg.read_confidence = hit["read_confidence"]
        msg.lang = detect(msg.text or "", lang_hint)
        if hit["source"] != "pdf":
            flags = flag_numbers(msg.text or "", hit["source"], msg.read_confidence)
        _prefetch_evidence(msg, s, lang_hint)
        return msg, flags
    if _strict() and not _live_read_allowed(path):
        raise ReadCacheMiss(
            f"{msg.kind} input {path} ({msg.msg_id}) is not in the read cache ({_cache_dir()}); "
            "run: uv run python -m molbhav.intake.fill_cache"
        )
    if msg.kind == "voice":
        res = s.extract_item(
            WHISPER,
            {"audio": {"data": path.read_bytes(), "format": fmt}},
            options={
                "timestamp_granularities": ["segment"],
                **({"language": WHISPER_LANGS[lang_hint]} if variant else {}),
            },
            tag="audio",
        )
        data = res.get("data") or {}
        msg.text = (
            data.get("text")
            or " ".join(str(x.get("text", "")).strip() for x in data.get("segments") or [])
        ).strip()
        msg.read_by, msg.read_confidence = "sie_whisper", _whisper_conf(data)
        lang = _WHISPER_LANG.get(str(data.get("language", "")).lower())
        source = "voice"
    elif msg.kind == "photo":
        item = {"images": [{"data": path.read_bytes(), "format": fmt}]}
        try:
            text = _ocr_entity_text(s.extract_item(PADDLE, item, tag="image"))
            msg.read_by = "sie_ocr"
        except Exception:  # noqa: BLE001 - any OCR failure falls back to docling
            text = ""
        if not text.strip():
            res = s.extract_item(
                DOCLING, {"images": item["images"]}, options={"profile": "ocr"}, tag="image"
            )
            text, msg.read_by = (res.get("data") or {}).get("text", "") or "", "sie_docling"
        msg.text, msg.read_confidence, source = text, None, "photo"
    elif msg.kind == "pdf":
        doc = {"document": {"data": path.read_bytes(), "format": "pdf"}}
        text = (s.extract_item(DOCLING, doc, tag="pdf").get("data") or {}).get("text") or ""
        source = "pdf"
        if len(text.strip()) < MIN_PDF_TEXT_CHARS:  # scanned: no text layer
            text = ""
            if _pdf_page_ocr():
                try:
                    text = ocr_pages(s, path)
                except Exception:  # noqa: BLE001 - any failure: docling's OCR profile below
                    text = ""
            if len(text.strip()) < MIN_PDF_TEXT_CHARS:
                text = (
                    s.extract_item(DOCLING, doc, options={"profile": "ocr"}, tag="pdf-scan").get("data")
                    or {}
                ).get("text") or ""
            source = "pdf_scan"
        msg.text, msg.read_by = text.strip(), "sie_docling"
        msg.read_confidence = 1.0 if source == "pdf" else None
    else:
        raise ValueError(f"unknown kind {msg.kind}")
    msg.lang = lang or detect(msg.text or "", lang_hint)
    _cache_put(
        key,
        {
            "text": msg.text,
            "read_by": msg.read_by,
            "read_confidence": msg.read_confidence,
            "lang": msg.lang,
            "source": source,
        },
    )
    if source != "pdf":  # a born-digital PDF's digits are the sender's own
        flags = flag_numbers(msg.text or "", source, msg.read_confidence)
    _prefetch_evidence(msg, s, lang_hint)
    return msg, flags


def _prefetch_evidence(msg, client, lang_hint) -> None:
    """Live mode: fetch the evidence layout (Whisper word times, docling blocks) in the background."""
    from molbhav.sie import serverless as sl

    if sl.live_mode() and os.environ.get("MOLBHAV_EVIDENCE", "on") != "off":
        from molbhav.intake import evidence

        evidence.prefetch(msg, client, lang_hint)


def read(
    msg: InboundMessage, client: Sie | None = None, lang_hint: str | None = None
) -> InboundMessage:
    return read_ex(msg, client, lang_hint)[0]


def read_batch(msgs: list[InboundMessage], client: Sie | None = None) -> list[InboundMessage]:
    """Read many messages grouped by kind, so each reading model is loaded once (whisper costs
    ~150 s to reload after eviction). Voice first, then photos, then PDFs, then text."""
    order = {"voice": 0, "photo": 1, "pdf": 2, "text": 3}
    for m in sorted(msgs, key=lambda m: order.get(m.kind, 9)):
        read_ex(m, client)
    return msgs
