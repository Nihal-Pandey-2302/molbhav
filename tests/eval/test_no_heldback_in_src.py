"""Held-back case text lives only under bench/heldback/. No file under src/ may contain it."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HB = ROOT / "bench" / "heldback"
MIN_LEN = 24
KEYS = {
    "text",
    "sentence",
    "owner",
    "q",
    "question",
}  # case wording; not scorer regexes or licences


def _strings(o, key=None):
    if isinstance(o, str):
        if key in KEYS:
            yield o
    elif isinstance(o, dict):
        for k, v in o.items():
            yield from _strings(v, k)
    elif isinstance(o, list):
        for v in o:
            yield from _strings(v, key)


def _held_back_strings() -> dict[str, str]:
    out: dict[str, str] = {}
    for f in sorted(HB.rglob("*.json")):
        if "inputs" in f.parts or "files" in f.parts:
            continue
        try:
            data = json.loads(f.read_text())
        except ValueError:
            continue
        for s in _strings(data):
            s = s.strip()
            if len(s) >= MIN_LEN and " " in s:
                out[s] = str(f.relative_to(ROOT))
    return out


def test_no_heldback_case_text_in_src():
    held = _held_back_strings()
    assert held, "no held-back strings found: the test would pass vacuously"
    src = {p: p.read_text() for p in (ROOT / "src").rglob("*.py")}
    hits = [(where, s[:50]) for s, where in held.items() for t in src.values() if s in t]
    assert not hits, f"held-back text found in src: {hits[:5]}"


def test_no_heldback_builders_in_src():
    names = {"fa38-15", "junk-15", "owner-30", "owner-30b", "ask-last-30", "ask-final"}
    for p in (ROOT / "src").rglob("*.py"):
        t = p.read_text()
        for bad in (
            "def m01(c)",
            "CASES2 =",
            "CASES3 =",
            "CASES4 =",
        ):
            assert bad not in t, f"{p}: {bad}"
    assert names  # set names are data directories, loaders may name them
