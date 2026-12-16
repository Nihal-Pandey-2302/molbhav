"""Make a phone's photo upload safe to read, before the read (so `read_version()` is unchanged).

A phone-camera JPEG carries its sideways-ness in EXIF (the pixels are stored unrotated), is often 3-8 MB, and an iPhone may send HEIC. The
supplier page already resizes anything over 2.5 MB or not jpeg/png/webp in the browser, but a small JPEG with an EXIF rotation goes through
untouched, and a file that reaches the server by another route (a test upload, the WhatsApp bridge) is never prepared. `prepare(path, real_type)`
applies the EXIF rotation, decodes HEIC/HEIF/AVIF with ImageMagick, caps the long side at MAX_SIDE and re-encodes to JPEG when anything changed.
Returns the file to store and read; never raises (a failed conversion keeps the original, and the read's own checks decide).
ship's `console.save_upload` calls it for kind == "photo", the way it calls `voice_prep.prepare` for voice."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

MAX_SIDE = 2000
QUALITY = 85
BIG_BYTES = int(2.5 * 1024 * 1024)
HEIC_TYPES = {"heic", "heif", "avif"}


def _magick() -> list[str] | None:
    for exe in ("magick", "convert"):
        if shutil.which(exe):
            return [exe]
    return None


def _heic_to_jpeg(path: Path, out: Path) -> bool:
    cmd = _magick()
    if not cmd:
        return False
    try:
        r = subprocess.run([*cmd, str(path), "-auto-orient", "-resize", f"{MAX_SIDE}x{MAX_SIDE}>", "-quality", str(QUALITY), str(out)],
                           capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and out.exists() and out.stat().st_size > 0


def prepare(path: Path, real_type: str) -> Path:
    out = path.with_name(path.stem + "-prep.jpg")
    if real_type in HEIC_TYPES:
        if _heic_to_jpeg(path, out):
            path.unlink(missing_ok=True)
            return out
        out.unlink(missing_ok=True)
        return path
    try:
        from PIL import Image, ImageOps

        with Image.open(path) as im:
            rotated = (im.getexif().get(0x0112) or 1) != 1
            big = max(im.size) > MAX_SIDE or path.stat().st_size > BIG_BYTES
            if not (rotated or big):
                return path
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((MAX_SIDE, MAX_SIDE))
            im.save(out, "JPEG", quality=QUALITY)
    except Exception:  # noqa: BLE001 - unreadable image: the read's own checks decide
        out.unlink(missing_ok=True)
        return path
    if path != out:
        path.unlink(missing_ok=True)
    return out
