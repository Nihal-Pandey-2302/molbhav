#!/usr/bin/env python3
"""Fills the talk documents' `⟨F4: key⟩` slots from eval's numbers file, once the final numbers are in.

A slot whose key is in bench/results/finals/deck.json becomes that figure, formatted as the deck formats it
(deck_finals.number: ₹ with lakh grouping, paise under ₹10, $, counts without .0). Any other slot is left as it is
and listed: a free-text slot ("⟨F4: matching before⟩", "⟨F4: <path>⟩") is filled by a person from the file it names.

    uv run python demo/fill_f4.py            # dry run: what would be filled, what stays open
    uv run python demo/fill_f4.py --write    # fill in place
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = [ROOT / "docs/judge-qa.md", ROOT / "docs/pitch-draft.md"]
SLOT = re.compile(r"`?⟨F4: ([^⟩]+)⟩`?")


def values() -> dict:
    from molbhav.ui import deck_finals

    n = dict(deck_finals._load_numbers())
    d = n.get("sie_depth")
    if isinstance(d, dict):  # the talk reads eval's SIE-depth object by flat names, as deck_draft.pitch does
        n |= {"sie_depth_models": d.get("models"), "sie_depth_calls": d.get("calls"), "sie_depth_share_pct": d.get("sie_share_pct")}
    return {k: v for k, v in n.items() if v is not None and not isinstance(v, (dict, list))}


def fill(text: str, n: dict) -> tuple[str, list[str], list[str]]:
    from molbhav.ui.deck_finals import number

    done, left = [], []

    def one(m: re.Match) -> str:
        key = m.group(1).strip()
        if key in n:
            done.append(key)
            v = n[key]
            return number(key, v) if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)
        left.append(key)
        return m.group(0)

    return SLOT.sub(one, text), done, left


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    n = values()
    for p in DOCS:
        text = p.read_text(encoding="utf-8")
        new, done, left = fill(text, n)
        print(f"{p.relative_to(ROOT)}: {len(done)} filled, {len(left)} open")
        for k in sorted(set(left)):
            print(f"  open: {k}")
        if a.write and new != text:
            p.write_text(new, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
