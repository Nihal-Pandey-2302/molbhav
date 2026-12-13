"""In-memory stand-ins for `world` (buyer, catalogue, suppliers, simulator) and `sie` (intake,
match) so the loop runs before those roles deliver. Swap by passing the real objects to `run`."""

from __future__ import annotations

from dataclasses import dataclass, field

from molbhav.contracts import (
    Buyer,
    InboundMessage,
    Item,
    MatchResult,
    OutboundMessage,
    QuoteLine,
    Supplier,
)
from molbhav.negotiate.engine import World
from molbhav.negotiate.state import Requirement

TMT = Item("TMT-12-FE500D", "TMT bar 12 mm Fe500D", "tonne", 0.18,
           aliases=["12 sutta saria", "tmt 12mm"], to_unit={"kg": 0.001})


def stub_world() -> tuple[World, Requirement, dict[str, StubSupplier]]:
    buyer = Buyer("Test Contractor", "Pune", ["mr", "hinglish"], "Hadapsar site",
                  limits=[{"sku": TMT.sku, "target": 66000.0, "walk_away": 72000.0,
                           "need_by": "2026-12-10"}])
    sups = {
        "s1": Supplier("s1", "Firm Steels", "hinglish", "Pune", past_orders=8),
        "s2": Supplier("s2", "Chatty Traders", "hinglish", "Pune", past_orders=3),
        "s3": Supplier("s3", "Evasive Metals", "hinglish", "Pune", past_orders=5),
    }
    req = Requirement(TMT.sku, 2, "tonne", "2026-12-10", "Hadapsar site", list(sups))
    sims = {"s1": StubSupplier("s1", floor=60000.0, markup=1.12),
            "s2": StubSupplier("s2", floor=58000.0, markup=1.25),
            "s3": StubSupplier("s3", floor=61000.0, markup=1.10, evasive=True)}
    return World(buyer, {TMT.sku: TMT}, sups), req, sims


@dataclass
class StubSupplier:
    """Hidden floor (ex-GST per tonne). Concedes half the gap each round; accepts at/above floor."""

    supplier_id: str
    floor: float
    markup: float = 1.15
    evasive: bool = False
    qty: float = 2.0  # what they quote for: the enquiry's quantity (a changed quantity is asked about)
    asked_gst: bool = False
    current: float = 0.0
    n: int = 0
    registry: dict = field(default_factory=dict)  # msg_id -> (lines, intent), shared with intake

    def reply(self, out: OutboundMessage, ts: str) -> InboundMessage:
        self.n += 1
        mid = f"{out.thread_id}-in{self.n}"
        intent, text, lines = "quote", "", []
        if out.purpose == "enquiry":
            self.current = round(self.floor * self.markup, -2)
            gst = None if self.evasive else False
            text = f"TMT 12mm {self.current:.0f} per tonne"
            lines = [self._line(mid, gst)]
        elif out.purpose == "ask":
            self.asked_gst = True
            text = "GST extra hai, freight included"
            lines = [QuoteLine(f"{mid}-q", self.supplier_id, "TMT 12mm", gst_included=False,
                               freight="included")]
        elif out.purpose == "counter":
            offer = next((c["value"] for c in out.claims if c["kind"] == "own_offer"), None)
            if offer is None:  # free-text counters (baseline): read the last number
                import re

                nums = re.findall(r"\d[\d,]*(?:\.\d+)?", out.text)
                offer = float(nums[-1].replace(",", "")) if nums else 0.0
            if offer >= self.floor:
                intent, text = "accept", "theek hai, done"
            else:
                self.current = max(self.floor, round(self.current - (self.current - offer) / 2, -2))
                text = f"best rate {self.current:.0f}"
                lines = [self._line(mid, False)]
        else:
            intent, text = "other", "ok"
        self.registry[mid] = (lines, intent)
        return InboundMessage(mid, out.thread_id, self.supplier_id, ts, "text", raw_text=text,
                              text=text, lang="hinglish", intent=intent, intent_score=0.9)  # type: ignore[arg-type]

    def _line(self, mid: str, gst: bool | None) -> QuoteLine:
        return QuoteLine(f"{mid}-q", self.supplier_id, "12 sutta saria", qty=self.qty, qty_unit="tonne",
                         rate=self.current, rate_unit="tonne", gst_included=gst,
                         freight="included" if gst is not None else None,
                         extracted_by="regex")


class StubIntake:
    def __init__(self, registry: dict):
        self.registry = registry

    def read(self, m: InboundMessage) -> InboundMessage:
        return m

    def extract(self, m: InboundMessage) -> list[QuoteLine]:
        return list(self.registry.get(m.msg_id, ([], None))[0])


class StubMatcher:
    def match(self, raw_item: str, catalogue: dict[str, Item]) -> MatchResult:
        for sku, it in catalogue.items():
            if any(a in raw_item.lower() for a in [x.lower() for x in it.aliases]):
                return MatchResult(raw_item, sku, 0.9, 0.5)
        return MatchResult(raw_item, None, 0.2, 0.0, reason="no alias")
