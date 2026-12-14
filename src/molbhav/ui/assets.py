"""Static assets any page may load without a run or a code: the one stylesheet and the vendored web fonts (FH54).

Fonts live in `static/fonts/` as .woff2 files (open-licence families, with their licence text alongside).
molbhav.css points at them with relative URLs (`url("fonts/x.woff2")`), so the same stylesheet works when it is
served at /static/molbhav.css and when export.py writes it next to `fonts/` in a static replay.
"""

from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).parent / "static"
CSS_PATH = "/static/molbhav.css"
FONTS = STATIC / "fonts"
_FONT = re.compile(r"^/static/fonts/([A-Za-z0-9][A-Za-z0-9_-]*\.woff2)$")  # one name, no slashes, no dots before .woff2


def is_asset(path: str) -> bool:
    """True for the stylesheet and for a well-formed font path (whether or not that font exists)."""
    return path == CSS_PATH or bool(_FONT.match(path))


def load(path: str) -> tuple[bytes, str, str] | None:
    """(body, content-type, cache-control) for an asset path, or None when there is no such asset."""
    if path == CSS_PATH:
        return (STATIC / "molbhav.css").read_bytes(), "text/css; charset=utf-8", "no-cache"
    m = _FONT.match(path)
    if m:
        f = FONTS / m.group(1)
        if f.is_file():
            return f.read_bytes(), "font/woff2", "public, max-age=86400"
    return None


def fonts() -> list[Path]:
    """Every vendored font file, for export.py to copy next to the stylesheet."""
    return sorted(FONTS.glob("*.woff2")) if FONTS.is_dir() else []
