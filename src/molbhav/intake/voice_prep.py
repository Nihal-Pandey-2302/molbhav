"""FS39: make a phone's voice upload safe to read, before the read (so `read_version()` is unchanged).

A browser recording (MediaRecorder webm) has no duration header: Serverless whisper refused it (the read fell to the local model,
which a live session refuses) and the 2-minute cap could not be applied. `prepare(path)` re-encodes any container except
wav/mp3/ogg/m4a-with-duration to ogg/opus, and returns the file to store plus its length in seconds, counted by decoding when the header
has none. ship's `console.save_upload` calls it for kind == "voice"."""

from __future__ import annotations

import subprocess
from pathlib import Path

KEEP = {"wav", "mp3", "ogg", "m4a"}  # read as they are when their header carries a duration
FFMPEG_TIMEOUT_S = 30


def duration(path: Path) -> float | None:
    """Seconds: ffprobe's header value, else the length of the decoded audio (0.2 s for a 3-minute file)."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=10, check=False)
        return float(r.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-f", "null", "-"],
                           capture_output=True, text=True, timeout=FFMPEG_TIMEOUT_S, check=False)
        stamps = [x for x in r.stderr.replace("\r", "\n").split("\n") if "time=" in x]
        t = stamps[-1].split("time=")[1].split()[0].split(":")
        return float(t[0]) * 3600 + float(t[1]) * 60 + float(t[2])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def prepare(path: Path, real_type: str) -> tuple[Path, float | None]:
    """(file to store and read, seconds). `real_type` is junk.sniff's answer. Returns the input when it is fine as it is; never raises
    (a failed conversion keeps the original, and the read's own checks decide)."""
    secs = duration(path)
    probed = _header_duration(path)
    if real_type in KEEP and probed is not None:
        return path, secs
    out = path.with_suffix(".ogg")
    if out == path:
        out = path.with_name(path.stem + "-prep.ogg")
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(path), "-vn", "-c:a", "libopus", str(out)],
                           capture_output=True, timeout=FFMPEG_TIMEOUT_S, check=False)
    except (OSError, subprocess.SubprocessError):
        return path, secs
    if r.returncode != 0 or not out.exists() or out.stat().st_size == 0:
        out.unlink(missing_ok=True)
        return path, secs
    return out, duration(out) or secs


def _header_duration(path: Path) -> float | None:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=10, check=False)
        return float(r.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
