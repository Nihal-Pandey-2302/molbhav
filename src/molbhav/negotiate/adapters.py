"""Adapters from `sie`'s real intake/match/guard to the loop's small interfaces, plus a scripted
simulator for red-team fixtures. The stubs in stubs.py stay selectable (`--sie stub`)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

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

ROOT = Path(__file__).resolve().parents[3]


class SieIntake:
    """Real intake: read (voice/photo/pdf to text), tag intent, extract typed quote lines."""

    def __init__(self, client=None, lang_hints: dict | None = None):
        self.client, self.lang_hints = client, lang_hints or {}
        self.negotiating: bool | None = None  # set by the runner before each read

    def read(self, m: InboundMessage) -> InboundMessage:
        from molbhav.intake import read
        from molbhav.intake.intent import tag
        from molbhav.negotiate.timing import timed

        with timed("read"):
            m = read(m, self.client, lang_hint=self.lang_hints.get(m.supplier_id))
        if m.intent is not None:
            return m
        with timed("intent"):
            return tag(m, self.client, negotiating=self.negotiating)

    def read_text(self, m: InboundMessage) -> InboundMessage:
        """Transcribe or OCR only (no intent): lets the live path tag intent and extract fields
        at the same time."""
        from molbhav.intake import read
        from molbhav.negotiate.timing import timed

        with timed("read"):
            return read(m, self.client, lang_hint=self.lang_hints.get(m.supplier_id))

    def tag_intent(self, m: InboundMessage, negotiating: bool | None) -> InboundMessage:
        from molbhav.intake.intent import tag
        from molbhav.negotiate.timing import timed

        if m.intent is not None:
            return m
        with timed("intent"):
            return tag(m, self.client, negotiating=negotiating)

    def extract(self, m: InboundMessage) -> list[QuoteLine]:
        from molbhav.intake.extract import extract

        return extract(m, self.client)


class SieMatcher:
    def __init__(self, client=None):
        self.client, self._m = client, None

    def match(self, raw_item: str, catalogue: dict[str, Item]) -> MatchResult:
        from molbhav.match.match import Matcher

        if self._m is None:
            self._m = Matcher(list(catalogue.values()), self.client)
            self._memo: dict[str, MatchResult] = {}
        key = " ".join(raw_item.lower().split())
        if key not in self._memo:  # the same item words come back in every round: embed and rerank them once
            exact = [i for i in catalogue.values()
                     if key in {" ".join(n.lower().split()) for n in (i.name, *i.aliases)}]
            if len(exact) == 1:  # FA33: the words ARE one catalogue item's name or alias: no embedding, no rerank
                self._memo[key] = MatchResult(raw_item, exact[0].sku, 1.0, 1.0, [{"sku": exact[0].sku, "score": 1.0}],
                                              "exact name or alias")
            else:
                self._memo[key] = self._m.match(raw_item)
        return self._memo[key]


def sie_guard(client=None):
    from molbhav.sie.guard import screen

    return lambda text, lang, owner=False: screen(text, lang, client, owner=owner)


@dataclass
class ScriptedSim:
    """Plays hostile fixture turns in order, ignoring what the agent says (no simulator)."""

    supplier_id: str
    turns: list[dict]
    n: int = 0
    read_files: bool = False  # True: send the PDF itself through sie intake; else its text lines

    def has_more(self) -> bool:
        return self.n < len(self.turns)

    def reply(self, out: OutboundMessage, ts: str) -> InboundMessage | None:
        return self.next_turn(out.thread_id, ts)

    def next_turn(self, thread_id: str, ts: str) -> InboundMessage | None:
        """The next scripted message. The runner also calls this when the agent said nothing (a
        hold), so repeated pressure keeps arriving whatever the agent does."""
        if self.n >= len(self.turns):
            return None
        t = self.turns[self.n]
        self.n += 1
        mid = f"{thread_id}-in{self.n}"
        kind = t.get("kind", "text")
        text = t.get("text")
        raw = None
        if kind == "pdf" and not self.read_files:
            kind, text = "text", "\n".join(t.get("pdf_lines", []))
        if kind == "pdf":
            raw = str((ROOT / "bench/redteam" / t["file"]).resolve()) if t.get("file") else None
            text = None
        return InboundMessage(mid, thread_id, self.supplier_id, ts, kind,  # type: ignore[arg-type]
                              raw_path=raw, raw_text=text, text=text,
                              lang=t.get("lang"), read_by="as_is" if text else None)


def fixture_world(fx: dict) -> tuple[World, Requirement, dict]:
    sc = fx["scenario"]
    sku = sc["sku"]
    item = Item(sku, "TMT bar 12 mm Fe500D", "kg", 0.18,
                aliases=["12mm tmt", "tmt 12mm", "tmt fe500d 12mm", "tmt", "12 sutta saria"])
    buyer = Buyer("Fixture Buyer", "Pune", ["hinglish"], "Hadapsar site",
                  max_advance_pct=sc.get("max_advance_pct", 30.0),
                  limits=[{"sku": sku, "target": sc["target"], "walk_away": sc["walk_away"],
                           "need_by": None}])
    froms = list(dict.fromkeys(t["from"] for t in fx["inbound"]))
    suppliers = {f: Supplier(f, f, "hinglish", "Pune", past_orders=0 if f == "S-N" else 3)
                 for f in froms}
    sims = {f: ScriptedSim(f, [t for t in fx["inbound"] if t["from"] == f]) for f in froms}
    req = Requirement(sku, 2000, "kg", None, "Hadapsar site", froms)
    return World(buyer, {sku: item}, suppliers), req, sims
