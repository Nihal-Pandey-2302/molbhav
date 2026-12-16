"""Negotiation state. Plain dataclasses, JSON round-trippable for the store."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from molbhav.contracts import InboundMessage, LandedCost, OutboundMessage, QuoteLine

TERMINAL = {"declined", "held", "dead", "deal_ready", "handed_to_owner",
            "stopped_by_owner", "walked"}


@dataclass
class Requirement:
    sku: str
    qty: float
    unit: str
    need_by: str | None = None
    site: str = ""
    supplier_ids: list[str] = field(default_factory=list)


@dataclass
class Offer:
    """What we last proposed to a supplier, in their own units, with the landed total it equals."""

    rate: float
    rate_unit: str
    landed: float
    round: int


@dataclass
class Thread:
    thread_id: str
    supplier_id: str
    lang: str = "hinglish"
    status: str = "new"  # new|enquired|asked|countered|quoted|held|declined|deal_ready|...
    quote: QuoteLine | None = None  # latest line for the required item (maybe incomplete)
    landed: LandedCost | None = None
    first_total: float | None = None  # first complete landed total, for savings accounting
    offer: Offer | None = None
    theirs_at_offer: float | None = None  # their landed total when we last countered (strategy v2: did they move?)
    counters: int = 0
    asks: int = 0
    asked: dict = field(default_factory=dict)  # field -> times we asked about it
    cited: list = field(default_factory=list)  # competing prices we quoted to this supplier
    quote_text: str = ""  # the message text the current rate was read from (competitor claims quote it)
    rate_unconfirmed: bool = False  # the rate is grounded only by an OCR confusable reading
    unread_price: bool = False  # their latest voice/photo reply carried a price we could not read
    two_rates: bool = False  # ... and it was read: the slip shows two different rates (a corrected rate), so which one is asked
    lower_bound: bool = False  # landed excludes "freight at actual" (amount never given)
    basis_firm: bool = True  # FA34: False when their GST/freight basis changed between messages and was not settled
    basis_from_doc: bool = False  # FA34: their GST/freight basis was stated in a document, photo or voice note
    freight_allowance: float | None = None  # FA35: per item unit, added to a lower-bound price before accepting
    accepted_ours: bool = False  # FA34: they said yes to OUR standing number (no other price named)
    why: dict | None = None  # FA22: the decision record of the latest counter/accept (inputs, rule, arithmetic)
    cands: list = field(default_factory=list)  # the matcher's closest catalogue skus for an unmatched line
    band: dict | None = None  # the fair-price check on their quote: {kind, numbers, text, evidence, band}
    unit_pending: dict | None = None  # a rate whose unit we corrected (1000x band): held out until they confirm the unit
    voice_pending: dict | None = None  # FA50: a rate read from a voice note, held out of the comparison until the supplier confirms it
    redrafts: int = 0
    last_rules: list[str] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)  # {"from": "supplier"|"buyer", "text"} (baseline)


@dataclass
class State:
    run_id: str
    scenario_id: str
    today: str
    requirement: Requirement
    threads: dict[str, Thread] = field(default_factory=dict)
    step: int = 0
    done: bool = False
    po_supplier: str | None = None
    log: list[dict] = field(default_factory=list)  # decisions in order, for the explainer
    blocked: list[dict] = field(default_factory=list)  # drafts the claim check refused
    pos: list[dict] = field(default_factory=list)  # PurchaseOrder dicts, for the UI
    settings: dict = field(default_factory=dict)  # live-session limits (max_rounds, ...)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> State:
        from molbhav.contracts import from_json  # noqa: F401  (kept for symmetry)

        def line(x):
            return QuoteLine(**x) if x else None

        def landed(x):
            return LandedCost(**x) if x else None

        th = {}
        for k, t in d["threads"].items():
            t = dict(t)
            t["quote"], t["landed"] = line(t["quote"]), landed(t["landed"])
            t["offer"] = Offer(**t["offer"]) if t["offer"] else None
            th[k] = Thread(**t)
        return cls(d["run_id"], d["scenario_id"], d["today"], Requirement(**d["requirement"]), th,
                   d["step"], d["done"], d["po_supplier"], d["log"], d.get("blocked", []), d.get("pos", []),
                   d.get("settings", {}))


@dataclass
class Event:
    kind: str  # "start" | "reply"
    msg: InboundMessage | None = None
    lines: list[QuoteLine] = field(default_factory=list)  # typed lines intake read from `msg`


@dataclass
class Turn:
    """What step() returns besides the new state."""

    outbound: list[OutboundMessage] = field(default_factory=list)
