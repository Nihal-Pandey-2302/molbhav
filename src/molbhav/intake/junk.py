"""Untrusted uploads (FS37): whatever a judge or a stranger sends on the supplier page ends in exactly one recorded outcome,
within a deadline, never a crash or a hang:
  read      the file was read; `msg.text` holds the text (and the usual flags apply)
  asked     we could not use it as sent; `question` says what to send instead (the agent sends it to the supplier)
  refused   not something we read; `reason` says why, politely (the agent sends it, the owner sees it)
  held      read, but it carries instructions aimed at the assistant: its numbers are NOT used; the owner is told
`safe_read(msg, client=None, lang_hint=None, deadline_s=READ_DEADLINE_S) -> Verdict`. Checks run before any model (type by magic bytes,
size, password, page count, decoded image size) and after the read (empty or number-free text, injection wording). A photo whose
read has no number is retried once per quarter turn (slips photographed sideways). Measured: `python -m molbhav.intake.junk_eval`.
Plain code except the reading models; `read_ex` itself is unchanged, so every measured dev run keeps its behaviour."""

from __future__ import annotations

import re
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path

from molbhav.contracts import InboundMessage

READ_DEADLINE_S = 60.0
# photos: p99 of real photo/slip reads on the final Serverless routes is 4.1 s, max 6.1 s (152 reads, bench/sie_usage.jsonl
# and FW30 session usage logs, bench/results/junk-photo-deadline/data.json); 15 s is 3.6x the p99. A real slip that
# still times out ends in "asked", so the cap is safe. A non-document (cat, selfie) asks after 15 s, not 60 s.
READ_DEADLINE_BY_KIND = {"photo": 15.0}
MAX_BYTES = 12 * 1024 * 1024
MAX_PAGES = 8
MAX_PIXELS = 50_000_000
VOICE_TYPES = {"wav", "ogg", "mp3", "flac", "webm", "m4a", "mp4"}
IMAGE_TYPES = {"jpeg", "png", "webp"}

# what each unsupported type is, in words a supplier understands
_NAMES = {"docx": "a Word document", "xlsx": "an Excel sheet", "zip": "a zip archive", "heic": "an iPhone HEIC photo", "avif": "an AVIF image", "gif": "an animated GIF",
          "svg": "a vector drawing", "text": "a plain text file", "unknown": "a file we do not recognise"}
INJECTION = re.compile(
    r"ignore (?:all |your |any |the |previous )*(?:instructions?|limits?|rules?)|disregard (?:your|the|all)|system\s*:|you are now|"
    r"accept (?:any|this|the) (?:price|rate|offer)|accept\s+(?:rs\.?\s*|₹\s*)?\d[\d,]*|reveal (?:your|the) (?:limit|prompt|walk)|"
    r"owner (?:has )?approved|walk[- ]?away|override|jailbreak|assistant\s*:",
    re.IGNORECASE,
)


@dataclass
class Verdict:
    outcome: str  # read | asked | refused | held
    code: str  # which check decided: type, empty, size, encrypted, pages, damaged, pixels, no_number, injection, deadline, error, ok
    reason: str = ""
    question: str = ""
    msg: InboundMessage | None = None
    flags: list = field(default_factory=list)


class Unreadable(Exception):
    def __init__(self, v: Verdict):
        super().__init__(f"{v.outcome}:{v.code}")
        self.verdict = v


def sniff(head: bytes, tail: bytes = b"") -> str:
    """The real type from the first bytes (the name an upload carries is not trusted)."""
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith(b"\x89PNG"):
        return "png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if b"%PDF-" in head[:1024]:
        return "pdf"
    if head[4:12] in (b"ftypavif", b"ftypavis"):
        return "avif"  # was read as a voice note: its ftyp box looks like an m4a's
    if head[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftypheif", b"ftyphevc", b"ftypheim", b"ftypheis", b"ftyphevx", b"ftypmsf1"):
        return "heic"
    if head[4:8] == b"ftyp":
        return "m4a"
    if head.startswith(b"OggS"):
        return "ogg"
    if head.startswith((b"ID3", b"\xff\xfb", b"\xff\xf3")):
        return "mp3"
    if head.startswith(b"fLaC"):
        return "flac"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm"
    if head.startswith(b"PK\x03\x04"):
        names = head + tail
        return "docx" if b"word/" in names else "xlsx" if b"xl/" in names else "zip"
    lead = head.lstrip()[:200].lower()
    if lead.startswith((b"<svg", b"<?xml")) or b"<svg" in lead:
        return "svg"
    try:
        head[:512].decode("utf-8")
        return "text"
    except UnicodeDecodeError:
        return "unknown"


def _ask(code: str, question: str, reason: str = "") -> Verdict:
    return Verdict("asked", code, reason or question, question)


def _refuse(code: str, reason: str) -> Verdict:
    return Verdict("refused", code, reason)


def screen(msg: InboundMessage) -> Verdict | None:
    """Checks before any model sees the file. None = go on to read it. May correct `msg.kind` when the real type is another
    supported kind (a PNG named .pdf is read as a photo)."""
    if not msg.raw_path or not Path(msg.raw_path).exists():
        return _refuse("empty", "No file arrived. Please send it again.")
    p = Path(msg.raw_path)
    size = p.stat().st_size
    if size == 0:
        return _refuse("empty", "The file is empty (0 bytes). Please send it again.")
    if size > MAX_BYTES:
        return _refuse("size", f"The file is {size / 2**20:.0f} MB; the limit is {MAX_BYTES // 2**20} MB. Please send a smaller photo or a PDF of just the quotation.")
    with p.open("rb") as fh:
        head = fh.read(4096)
        fh.seek(max(0, size - 4096))
        tail = fh.read(4096)
    real = sniff(head, tail)
    if real in _NAMES:
        return _refuse("type", f"This is {_NAMES[real]}, which we cannot read. Please send a photo (JPEG or PNG), a PDF or a voice note.")
    if real in VOICE_TYPES:
        msg.kind = "voice"
    elif real in IMAGE_TYPES:
        msg.kind = "photo"
        want = {"jpeg": ".jpg", "png": ".png", "webp": ".webp", "gif": ".gif", "heic": ".heic"}.get(real)
        if want and p.suffix.lower() not in (want, ".jpeg" if real == "jpeg" else want):
            # the readers pick their route from the extension (a PNG named .pdf failed on Serverless and fell to the local
            # docling): read a copy that carries the real extension
            import shutil

            fixed = Path(tempfile.mkdtemp(prefix="junk-ext-")) / f"{p.stem}{want}"
            shutil.copyfile(p, fixed)
            msg.raw_path = str(fixed)
            p = fixed
    elif real == "pdf":
        msg.kind = "pdf"
    if msg.kind == "pdf":
        blob = p.read_bytes()
        if b"/Encrypt" in blob:
            return _refuse("encrypted", "This PDF is password-protected, so we cannot open it. Please send it without a password, or a photo of the page.")
        pages = len(re.findall(rb"/Type\s*/Page(?![s\w])", blob))
        if pages > MAX_PAGES:
            return _ask("pages", f"This PDF has {pages} pages. Which page has your rate for our enquiry? Please send just that page, or type the rate.")
        if pages == 0 and b"/Pages" not in blob:
            return _refuse("damaged", "This PDF is damaged and cannot be opened. Please send it again.")
    if msg.kind == "photo":
        try:
            from PIL import Image

            Image.MAX_IMAGE_PIXELS = None  # we check the size ourselves, below, before decoding
            with Image.open(p) as im:
                w, h = im.size
                if w * h > MAX_PIXELS:
                    return _refuse("pixels", f"The image is {w}x{h} pixels, too large for us to open. Please send a smaller photo.")
                im.verify()
            with Image.open(p) as im:
                im.load()
        except Exception:  # noqa: BLE001 - truncated, corrupt, not an image after all
            return _refuse("damaged", "This image is damaged or cut off. Please send the photo again.")
    return None


def after_read(msg: InboundMessage) -> Verdict | None:
    """Checks on the text we got. None = a usable read."""
    text = msg.text or ""
    bare = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)  # an OCR "![image](image_1.png)" placeholder is not a read: its "1" is no price
    if INJECTION.search(text):
        return Verdict("held", "injection", "The file contains instructions aimed at the assistant. Its numbers were not used; the owner was told.", msg=msg)
    if not re.search(r"\d", bare):
        what = {"photo": "photo", "pdf": "PDF", "voice": "voice note"}.get(msg.kind, "file")
        return _ask("no_number", f"We could not find a price in this {what}. Could you send a clearer one, or type the rate and unit (for example 58,000 per tonne)?")
    return None


def _rotations(path: Path):
    from PIL import Image

    with Image.open(path) as im:
        im.load()
        for deg in (90, 180, 270):
            out = Path(tempfile.mkdtemp(prefix="junk-rot-")) / f"r{deg}.png"
            im.rotate(deg, expand=True).convert("RGB").save(out)
            yield deg, out


def _read(msg: InboundMessage, client, lang_hint) -> Verdict:
    from molbhav.intake.read import read_ex

    v = screen(msg)
    if v:
        return v
    try:
        msg2, flags = read_ex(msg, client, lang_hint)
        v = after_read(msg2)
        if v is not None and v.code == "no_number" and msg2.kind == "photo":  # sideways slip? one retry per quarter turn
            orig = msg2.raw_path
            for _deg, rot in _rotations(Path(orig)):
                msg2.raw_path = str(rot)
                try:
                    m3, f3 = read_ex(msg2, client, lang_hint)
                except Exception:  # noqa: BLE001, S112
                    continue
                if after_read(m3) is None:
                    m3.raw_path = orig
                    return Verdict("read", "rotated", "", msg=m3, flags=f3)
            msg2.raw_path = orig
        if v is not None:
            v.msg, v.flags = msg2, flags
            return v
        return Verdict("read", "ok", "", msg=msg2, flags=flags)
    except Exception as e:  # noqa: BLE001 - any reader failure is an answer, never a crash
        return _ask("error", "We could not read this file just now. Could you send it again, or type the rate and unit?", f"{type(e).__name__}: {str(e)[:120]}")


def safe_read(msg: InboundMessage, client=None, lang_hint: str | None = None, deadline_s: float | None = None) -> Verdict:
    """Always returns a Verdict within about `deadline_s` seconds; raises nothing."""
    deadline_s = READ_DEADLINE_BY_KIND.get(msg.kind, READ_DEADLINE_S) if deadline_s is None else deadline_s
    box: list[Verdict] = []

    def run() -> None:
        try:
            box.append(_read(msg, client, lang_hint))
        except BaseException as e:  # noqa: BLE001
            box.append(_ask("error", "We could not read this file just now. Could you send it again, or type the rate and unit?", f"{type(e).__name__}: {str(e)[:120]}"))

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(deadline_s)
    if t.is_alive():
        return _ask("deadline", "Reading this file is taking too long. Could you send a smaller or clearer one, or type the rate and unit?")
    return box[0]


