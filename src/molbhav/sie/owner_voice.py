"""The owner's voice request: a short Hindi, Marathi or English recording to text, for the request parser.

`transcribe(data, fmt, lang=None)` returns the text, the language, the time it took and the numbers
flagged for confirmation. Browser recordings arrive as webm or m4a; anything whisper's reader may not
take is converted to 16 kHz mono wav with ffmpeg first. If the owner chose a language in the console
it is passed to whisper (`language=hi|mr|en`), which stops Marathi being read as Hindi; otherwise
whisper detects it and the text decides the language label. Numbers are read tolerantly (misspelt Hindi
and Marathi number words) and every number is flagged low-confidence: the parser asks the owner to
confirm figures read from speech instead of guessing. Not cached: live requests are one-off.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from molbhav.intake.lang import detect
from molbhav.intake.numbers import parse_numbers, tolerant_numbers
from molbhav.sie import Sie

WHISPER = "openai/whisper-large-v3-turbo"
DIRECT = {"wav", "ogg", "mp3", "flac", "opus"}  # formats the read path has already handled
LANGS = {"hi", "mr", "en"}


_EN_NUM = {w: str(i) for i, w in enumerate(["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "fifteen", "twenty"], 1)}
_EN_NUM.update({"fifteen": "15", "twenty": "20", "twelve": "12", "eleven": "11"})
_EN_UNIT = r"(?:tons?|tonnes?|kg|kilos?|quintals?|bags?|brass|rods?|pieces?|bundles?)"


def clean_en(text: str) -> str:
    """Whisper's usual English slips for a buying request: "TM, T-bars" for TMT bars, and a spoken quantity ("two tons") that the
    parser's digit grounding would drop. Only a number word directly before a unit becomes a digit; nothing else is rewritten."""
    import re

    text = re.sub(r"\bT\.?M\.?,?\s*T\b", "TMT", text)
    return re.sub(rf"\b({'|'.join(_EN_NUM)})\b(?=\s+{_EN_UNIT}\b)", lambda m: _EN_NUM[m.group(1).lower()], text, flags=re.IGNORECASE)


@dataclass
class OwnerVoice:
    text: str
    lang: str  # hi | mr | en | hinglish | other
    latency_s: float  # whisper time (client side), conversion excluded
    convert_s: float = 0.0
    read_by: str = WHISPER
    numbers: list[dict] = field(
        default_factory=list
    )  # {"value", "text", "start", "end", "fuzzy"}: confirm each


def to_wav(data: bytes, fmt: str) -> bytes:
    """16 kHz mono wav from any recording ffmpeg can read."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is needed to convert this recording format")
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d) / f"in.{fmt}", Path(d) / "out.wav"
        src.write_bytes(data)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ar", "16000", "-ac", "1", str(dst)],
                       check=True, capture_output=True, timeout=60)  # fmt: skip
        return dst.read_bytes()


def transcribe(
    data: bytes, fmt: str = "wav", lang: str | None = None, client: Sie | None = None
) -> OwnerVoice:
    fmt = fmt.lower().lstrip(".")
    t = time.time()
    if fmt not in DIRECT:
        data, fmt = to_wav(data, fmt), "wav"
    convert_s = time.time() - t
    s = client or Sie()
    opts = {"timestamp_granularities": ["segment"]}
    if lang in LANGS:
        opts["language"] = lang
    t = time.time()
    res = s.extract_item(
        WHISPER, {"audio": {"data": data, "format": fmt}}, options=opts, tag="owner-voice"
    )
    latency = time.time() - t
    text = ((res.get("data") or {}).get("text") or "").strip()
    text = clean_en(text) if lang != "hi" and lang != "mr" else text
    with tolerant_numbers():
        nums = [{"value": n.value, "text": n.text, "start": n.start, "end": n.end, "fuzzy": n.fuzzy}
                for n in parse_numbers(text)]  # fmt: skip
    return OwnerVoice(
        text,
        detect(text, lang if lang in ("hi", "mr") else None),
        round(latency, 2),
        round(convert_s, 2),
        WHISPER,
        nums,
    )
