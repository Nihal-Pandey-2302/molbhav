"""FS16: where each extracted number came from, on the carrier it was read from.

Every span on a quote line (`ql.spans[field]`, character offsets into the read text) gets an `evidence`
entry the inspector draws:

  text   {"carrier": "text",  "start", "end"}                       offsets into the message text
  voice  {"carrier": "voice", "start_s", "end_s", "words": [...]}   Whisper word times for the span's words
  photo  {"carrier": "photo", "page", "box": [l, t, r, b], "granularity": "block", "block_text"}
  pdf    same as photo, `page` is the PDF page

Boxes are normalised to 0..1 of the page, origin top-left. They come from docling's layout blocks (a
paragraph or table cell group): none of the OCR models on Serverless or locally return word boxes, so the
highlight is the block that holds the value, and `granularity` says so. The value is found in the block by
its digits (rates), else by the closest words; the OCR and docling reads differ in a character or two
("Fe500D" / "FeS00D"), which is why exact text is not used.

The layout (Whisper words, docling blocks) is fetched once per file, cached beside the read cache, and never
changes the read itself: the measured read path and its cache keys are untouched. `attach()` uses what is
cached; `prefetch()` fills the cache in a background thread at read time in live mode.
"""

from __future__ import annotations

import contextlib
import difflib
import hashlib
import importlib
import json
import re
import threading
from pathlib import Path

rd = importlib.import_module("molbhav.intake.read")  # the package re-exports a function named read

LAYOUT_VERSION = 1


def _key(path: Path, kind: str) -> str:
    return hashlib.sha256(
        path.read_bytes() + f"|layout|{kind}|{LAYOUT_VERSION}".encode()
    ).hexdigest()


def _file(path: Path, kind: str) -> Path | None:
    d = rd._cache_dir()
    return None if d is None else d.parent / "layout" / f"{_key(path, kind)}.json"


def fetch_layout(path: Path, kind: str, client=None, lang_hint: str | None = None) -> dict:
    """Whisper word times, or docling blocks, for one file (one Serverless call; local if not live)."""
    from molbhav.sie import Sie

    s = client or Sie()
    fmt = path.suffix.lstrip(".").lower()
    if kind == "voice":
        opts = {"timestamp_granularities": ["word", "segment"]}
        if lang_hint in rd.WHISPER_LANGS:
            opts["language"] = rd.WHISPER_LANGS[lang_hint]
        res = s.extract_item(
            rd.WHISPER,
            {"audio": {"data": path.read_bytes(), "format": fmt}},
            options=opts,
            tag="evidence",
        )
        data = res.get("data") or {}
        words = [
            {"w": str(w.get("word", "")).strip(), "s": w.get("start"), "e": w.get("end")}
            for w in data.get("words") or []
            if isinstance(w, dict) and str(w.get("word", "")).strip()
        ]
        return {
            "kind": "voice",
            "text": data.get("text", ""),
            "words": words,
            "duration_s": (data.get("duration_ms") or 0) / 1000,
        }
    if kind in ("photo", "pdf"):
        item = (
            {"document": {"data": path.read_bytes(), "format": "pdf"}}
            if kind == "pdf"
            else {"images": [{"data": path.read_bytes(), "format": fmt}]}
        )
        res = s.extract_item(
            rd.DOCLING,
            item,
            options={"profile": "ocr"} if kind == "photo" else None,
            tag="evidence",
        )
        doc = (res.get("data") or {}).get("document") or {}
        pages = {int(k): v.get("size") or {} for k, v in (doc.get("pages") or {}).items()}
        blocks = []
        for t in list(doc.get("texts") or []) + [
            c
            for tb in doc.get("tables") or []
            for c in (tb.get("data") or {}).get("table_cells") or []
        ]:
            for pv in t.get("prov") or []:
                bb, pg = pv.get("bbox") or {}, int(pv.get("page_no") or 1)
                size = pages.get(pg) or {}
                W, H = size.get("width"), size.get("height")
                if not (W and H and bb):
                    continue
                top = bb["t"] if bb.get("coord_origin") == "TOPLEFT" else H - bb["t"]
                bot = bb["b"] if bb.get("coord_origin") == "TOPLEFT" else H - bb["b"]
                lo, hi = sorted((top, bot))
                blocks.append(
                    {
                        "text": t.get("text") or t.get("orig") or "",
                        "page": pg,
                        "box": [
                            round(max(0, bb["l"] / W), 4),
                            round(max(0, lo / H), 4),
                            round(min(1, bb["r"] / W), 4),
                            round(min(1, hi / H), 4),
                        ],
                    }
                )
        return {"kind": kind, "blocks": [b for b in blocks if b["text"].strip()]}
    return {"kind": kind}


def layout(msg, client=None, fetch: bool = False, lang_hint: str | None = None) -> dict | None:
    if msg.kind == "text" or not msg.raw_path:
        return None
    path = Path(msg.raw_path)
    f = _file(path, msg.kind)
    if f is not None and f.exists():
        return json.loads(f.read_text())
    if not fetch:
        return None
    lay = fetch_layout(path, msg.kind, client, lang_hint)
    if f is not None:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(lay, ensure_ascii=False))
    return lay


PREFETCH_WAIT_S = 30.0  # a prefetch never waits longer than this for the reads to clear


@contextlib.contextmanager
def _one_prefetch():
    """FS44: at most one evidence prefetch in flight on the machine (an flock), and it starts only when no read or extract is in flight
    in this process (up to PREFETCH_WAIT_S). Five sessions' background docling calls used to queue ahead of real reads (p95 17 s)."""
    import fcntl
    import os
    import time

    from molbhav.sie.client import inflight

    path = Path(os.environ.get("MOLBHAV_PREFETCH_LOCK", Path.home() / ".cache" / "molbhav" / "prefetch.lock"))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            t0 = time.time()
            while inflight() > 0 and time.time() - t0 < PREFETCH_WAIT_S:
                time.sleep(0.1)
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def prefetch(msg, client=None, lang_hint: str | None = None) -> threading.Thread | None:
    """Fill the layout cache in the background (live mode: after the read, never in the turn's path)."""
    if msg.kind == "text" or not msg.raw_path:
        return None

    def go() -> None:
        try:
            with _one_prefetch():
                layout(msg, client, fetch=True, lang_hint=lang_hint)
        except Exception as e:  # noqa: BLE001 - evidence is an extra, never a reason to fail a read
            print(f"[evidence] layout for {msg.msg_id} not fetched: {type(e).__name__}", flush=True)

    t = threading.Thread(target=go, daemon=True, name="evidence-layout")
    t.start()
    return t


# ---------------------------------------------------------------- locating a span


def _word_ranges(text: str, words: list[dict]) -> list[tuple[int, int, dict]]:
    """Each Whisper word's character range in `text`, matched in order (the text is the words, joined)."""
    out, pos = [], 0
    low = text.lower()
    for w in words:
        k = low.find(w["w"].lower(), pos)
        if k < 0 or k - pos > 40:  # a word the text does not have: skip it, keep the order
            continue
        out.append((k, k + len(w["w"]), w))
        pos = k + len(w["w"])
    return out


def _voice(text: str, lay: dict, start: int, end: int) -> dict | None:
    rng = [
        (a, b, w)
        for a, b, w in _word_ranges(text, lay.get("words") or [])
        if a < end and b > start and w.get("s") is not None
    ]
    if not rng:
        return None
    return {
        "carrier": "voice",
        "start_s": round(min(w["s"] for *_, w in rng), 2),
        "end_s": round(max(w["e"] for *_, w in rng), 2),
        "words": [w["w"] for *_, w in rng],
    }


_NORM = re.compile(r"[\s,.;:]+")


def _digits(s: str) -> str:
    return "".join(ch for ch in s if ch.isdigit() or "०" <= ch <= "९")


def _score(value: str, block: str) -> float:
    d = _digits(value)
    if len(d) >= 2:  # a number: the digits must be in the block
        return 1.0 if d in _digits(block) else 0.0
    v, b = _NORM.sub(" ", value.lower()).strip(), _NORM.sub(" ", block.lower())
    if not v:
        return 0.0
    if v in b:
        return 1.0
    m = difflib.SequenceMatcher(None, v, b, autojunk=False).find_longest_match(0, len(v), 0, len(b))
    return m.size / len(v)


def _box(lay: dict, value: str) -> dict | None:
    best, top = None, 0.0
    for b in lay.get("blocks") or []:
        sc = (
            _score(value, b["text"]) - 0.001 * len(b["text"]) / 1000
        )  # a tie goes to the tighter block
        if sc > top:
            best, top = b, sc
    if best is None or top < 0.6:
        return None
    return {"carrier": lay["kind"], "page": best["page"], "box": best["box"], "granularity": "block",
            "block_text": best["text"][:200], "match": round(top, 2)}  # fmt: skip


def _line_estimate(text: str, lay: dict, start: int) -> dict | None:
    """No block matched (docling reads Devanagari and handwriting badly): estimate the band from the value's
    line among the read text's non-empty lines, spread over the area docling saw text in (else the page).
    Marked approximate: the inspector should draw it dashed, not as a measured box."""
    rows = [
        (m.start(), m.group()) for m in re.finditer(r"[^\n]+", text) if re.search(r"\w", m.group())
    ]
    if not rows:
        return None
    i = max((k for k, (a, _) in enumerate(rows) if a <= start), default=0)
    blocks = lay.get("blocks") or []
    l, t, r, b = (
        (
            min(x["box"][0] for x in blocks),
            min(x["box"][1] for x in blocks),
            max(x["box"][2] for x in blocks),
            max(x["box"][3] for x in blocks),
        )
        if blocks
        else (0.04, 0.04, 0.96, 0.96)
    )
    h = (b - t) / len(rows)
    return {"carrier": lay["kind"], "page": blocks[0]["page"] if blocks else 1,
            "box": [round(l, 4), round(t + i * h, 4), round(r, 4), round(t + (i + 1) * h, 4)],
            "granularity": "line-estimate", "approximate": True, "line": i + 1, "of_lines": len(rows)}  # fmt: skip


def locate(text: str, lay: dict | None, kind: str, start: int, end: int) -> dict:
    if kind == "text" or lay is None:
        return {"carrier": kind, "start": start, "end": end}
    ev = (
        _voice(text, lay, start, end)
        if kind == "voice"
        else (_box(lay, text[start:end]) or _line_estimate(text, lay, start))
    )
    return ev or {
        "carrier": kind,
        "start": start,
        "end": end,
        "note": "not found on the carrier; text offsets only",
    }


def attach(lines, msg, client=None, fetch: bool = False) -> None:
    """Add `evidence` to every span of every line (in place). Uses the cached layout; `fetch` fills it."""
    text = msg.text or msg.raw_text or ""
    lay = layout(msg, client, fetch=fetch)
    for ql in lines:
        for sp in (ql.spans or {}).values():
            if isinstance(sp, dict) and "start" in sp and "evidence" not in sp:
                sp["evidence"] = locate(text, lay, msg.kind, sp["start"], sp["end"])
