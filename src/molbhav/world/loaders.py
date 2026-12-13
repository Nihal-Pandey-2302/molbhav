"""Loaders for the public world files. These never read world/sim/ (hidden floors and personas)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from molbhav.contracts import Buyer, Item, Supplier, from_json

WORLD = Path(__file__).resolve().parents[3] / "world"


def world_dir() -> Path:
    """world/ (the measured base world, default) or world/wide/ when MOLBHAV_WORLD=wide: the same
    ids and rows plus the wider catalogue, suppliers and history (build_wide.py)."""
    return WORLD / "wide" if os.environ.get("MOLBHAV_WORLD") == "wide" else WORLD


def _j(name: str):
    return json.loads((world_dir() / name).read_text())


def load_buyer() -> Buyer:
    return from_json(Buyer, (world_dir() / "buyer.json").read_text())


def load_catalogue() -> list[Item]:
    return [Item(**{k: v for k, v in i.items()}) for i in _j("catalogue.json")]


def load_suppliers() -> list[Supplier]:
    return [Supplier(**s) for s in _j("suppliers.json")]


def load_history() -> list[dict]:
    return _j("history.json")


def load_scenario_labels(scenario_id: str) -> list[dict]:
    return json.loads((WORLD / "scenarios" / scenario_id / "labels.json").read_text())
