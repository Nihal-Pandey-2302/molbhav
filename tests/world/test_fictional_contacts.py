"""Rendered quotations carry only obviously fictional phone numbers and GSTINs."""

import re
from pathlib import Path

import pytest

from molbhav.world import render

ROOT = Path(__file__).resolve().parents[2]


def test_check_accepts_placeholders_only():
    render.check_fictional_contacts({"phone": render.FICTIONAL_PHONE, "gstin": render.FICTIONAL_GSTIN})
    render.check_fictional_contacts({"phone": "+91 00000 00000",
                                     "gstin": "27XXXXX0000X1Z0 (synthetic)"})  # the simulator's form
    with pytest.raises(ValueError):
        render.check_fictional_contacts({"phone": "+91 98 2255 0147", "gstin": render.FICTIONAL_GSTIN})
    with pytest.raises(ValueError):
        render.check_fictional_contacts({"phone": "+91 90000 00000", "gstin": render.FICTIONAL_GSTIN})
    with pytest.raises(ValueError):
        render.check_fictional_contacts({"phone": render.FICTIONAL_PHONE, "gstin": "27AAJPV4043H1Z6"})


def test_no_real_looking_phone_literal_in_renderers():
    pat = re.compile(r"\+91[\s-]*[1-9]")
    hits = [f"{p.relative_to(ROOT)}:{i}" for d in ("src/molbhav/world", "src/molbhav/sim")
            for p in (ROOT / d).glob("*.py")
            for i, line in enumerate(p.read_text().splitlines(), 1) if pat.search(line)]
    assert not hits
