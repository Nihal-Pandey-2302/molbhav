"""The pitch deck is generated from result files, like the README's blocks, and is kept current."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from molbhav.ui import deck

ROOT = Path(__file__).resolve().parents[2]
G3 = ROOT / "bench" / "results" / "g3-full" / "summary.json"


@pytest.fixture(scope="module")
def page() -> str:
    return deck.render()


def test_twelve_slides_and_required_lines(page):
    assert page.count('<section class="slide') == 12
    assert deck.SUPERLINKED in page
    assert "मोल-भाव" in page
    assert "n/a" not in page and "[MISSING" not in page


def test_numbers_come_from_result_files(page):
    f = json.loads(G3.read_text())["by_config"]["full"]
    assert f'<b>{f["deals"]}</b> / {f["n"]}' in page
    usage = json.loads((ROOT / "bench/results/sie-usage/summary.json").read_text())
    assert f'{usage["live_calls"]:,}' in page


def test_no_phone_numbers_or_gstins(page):
    text = re.sub(r"<[^>]+>", " ", page)
    assert not deck.PHONE_OR_GSTIN.search(text)
    assert not re.search(r"\b\d{10}\b", text)


def test_committed_deck_is_current(page):
    assert (deck.OUT / "index.html").read_text() == page, "run `uv run molbhav ui deck`"
    assert (deck.OUT / deck.SHOT).exists() and deck.PDF.exists()
