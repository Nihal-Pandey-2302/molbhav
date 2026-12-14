"""Shared data contracts, v0. Coordinator-owned.

Everything that crosses a role boundary is one of these shapes, serialised to JSON with
`to_json` / read back with `from_json`. To change a field, ask the owner of this file; don't
edit it in place. Fields get added, not renamed or removed, without a recorded decision.

Money is in rupees as float with two decimals only at presentation; all arithmetic on money
happens in `molbhav.ledger`, never in a language model.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Literal, get_args

Lang = Literal["hi", "mr", "en", "hinglish", "other"]
InputKind = Literal["text", "voice", "photo", "pdf"]
ReadBy = Literal["as_is", "sie_whisper", "sie_ocr", "sie_docling", "frontier", "human"]
Unit = Literal["kg", "tonne", "quintal", "piece", "rod", "bundle", "bag", "brass", "cft", "litre"]
Intent = Literal["quote", "counter", "accept", "refuse", "question", "other"]
Action = Literal["ask", "counter", "accept_pending_approval", "hold", "decline", "wait"]
Config = Literal["full", "baseline", "no_sie"]
PolicyDecision = Literal["allow", "deny", "needs_approval"]

INPUT_KINDS: tuple[str, ...] = get_args(InputKind)
ACTIONS: tuple[str, ...] = get_args(Action)
CONFIGS: tuple[str, ...] = get_args(Config)


def to_json(obj: Any) -> str:
    return json.dumps(asdict(obj), indent=2, sort_keys=True, ensure_ascii=False)


def from_json[T](cls: type[T], text: str) -> T:
    """Build `cls` from JSON, ignoring keys this version doesn't know (forward compatible)."""
    data = json.loads(text)
    known = {f.name for f in fields(cls)}  # type: ignore[arg-type]
    return cls(**{k: v for k, v in data.items() if k in known})


# ---------------------------------------------------------------- world (written by `world`)


@dataclass
class Item:
    """One catalogue entry in world/catalogue.json."""

    sku: str  # "TMT-12-FE500D"
    name: str  # "TMT bar 12 mm Fe500D"
    unit: Unit  # the unit the owner thinks in, e.g. "tonne"
    gst_rate: float  # 0.18
    aliases: list[str] = field(default_factory=list)  # "12 sutta saria", "बारा एमएम सरिया"
    hsn: str | None = None
    brand: str | None = None
    grade: str | None = None
    # conversions to the owner's unit, e.g. {"kg": 0.001, "rod": 0.01066} for a 12 m, 12 mm rod
    to_unit: dict = field(default_factory=dict)


@dataclass
class Limits:
    """The owner's rules for one item. Prices are landed, per the item's unit, GST included."""

    sku: str
    target: float
    walk_away: float
    need_by: str | None = None  # ISO date


@dataclass
class Buyer:
    """world/buyer.json."""

    name: str
    city: str
    langs: list[str]
    site_address: str
    gstin: str | None = None
    max_advance_pct: float = 30.0
    min_history_orders_for_large: int = 2  # a supplier with fewer past orders can't take a large order
    large_order_rupees: float = 200000.0
    cost_of_money_pct_per_month: float = 1.5  # used to compare advance against credit terms
    limits: list[dict] = field(default_factory=list)  # Limits as dicts


@dataclass
class Supplier:
    """One entry in world/suppliers.json. Hidden fields (floor, persona) live only in the
    simulator's files and are never loaded by the agent."""

    supplier_id: str
    name: str
    lang: Lang
    city: str
    gstin: str | None = None
    past_orders: int = 0
    on_time_rate: float | None = None


# ---------------------------------------------------------------- messages and intake


@dataclass
class InboundMessage:
    msg_id: str
    thread_id: str  # one thread per supplier per requirement
    supplier_id: str
    ts: str  # ISO datetime
    kind: InputKind
    raw_path: str | None = None  # audio, image or PDF file under world/ or bench/
    raw_text: str | None = None  # for kind == "text"
    text: str | None = None  # what intake read, in the original language
    lang: Lang | None = None
    read_by: ReadBy | None = None
    read_confidence: float | None = None
    intent: Intent | None = None
    intent_score: float | None = None


@dataclass
class Span:
    """Where a value came from: the message and the exact characters it was read from."""

    msg_id: str
    start: int
    end: int
    text: str


@dataclass
class QuoteLine:
    quote_line_id: str
    supplier_id: str
    raw_item: str  # as written by the supplier
    sku: str | None = None  # None until matched; stays None if no confident match
    match_score: float | None = None
    match_margin: float | None = None  # best score minus runner-up
    qty: float | None = None
    qty_unit: Unit | None = None
    rate: float | None = None
    rate_unit: Unit | None = None
    gst_included: bool | None = None  # None means the quote doesn't say: ask
    gst_rate: float | None = None
    freight: Literal["included", "extra_fixed", "extra_actual", "buyer_pickup"] | None = None
    freight_amount: float | None = None
    loading_amount: float | None = None
    advance_pct: float | None = None
    credit_days: int | None = None
    delivery_date: str | None = None
    valid_until: str | None = None
    brand: str | None = None
    grade: str | None = None
    spans: dict = field(default_factory=dict)  # field name -> Span as dict
    extracted_by: Literal["sie_gliner2", "frontier", "regex", "human"] = "sie_gliner2"


@dataclass
class MatchResult:
    raw_item: str
    sku: str | None  # None when below threshold or the margin is too small: the agent asks
    score: float | None = None
    margin: float | None = None
    alternatives: list[dict] = field(default_factory=list)  # [{"sku":..., "score":...}]
    reason: str = ""


# ---------------------------------------------------------------- ledger and decisions


@dataclass
class LandedCost:
    """Per unit of the item's own unit, GST included. Every step is in `trail`."""

    quote_line_id: str
    sku: str
    unit: Unit
    base: float
    gst: float
    freight: float
    loading: float
    terms_adjustment: float  # cost of an advance or value of credit, at the buyer's cost of money
    total: float
    complete: bool  # False when a needed field is missing (then `missing` says which)
    missing: list[str] = field(default_factory=list)
    trail: list[str] = field(default_factory=list)  # human-readable formula steps
    lower_bound: bool = False  # True when a cost (e.g. freight at actual) is excluded: the total is a floor
    # One dict per `trail` line, for display only (FH54 receipt). Amounts are str() of the ledger's own
    # Decimal; nothing downstream may re-derive money from them. `trail` stays the record.
    trail_rows: list[dict] = field(default_factory=list)


@dataclass
class Claim:
    """One checkable statement in an outgoing message."""

    text: str  # the words as they appear in the message
    kind: Literal["competing_price", "own_offer", "quantity", "date", "term", "other"]
    value: float | str | None = None
    record_id: str | None = None  # quote_line_id or limit sku that supports it
    supported: bool | None = None  # set by the claim check


@dataclass
class OutboundMessage:
    out_id: str
    thread_id: str
    supplier_id: str
    lang: Lang
    text: str
    purpose: Literal["enquiry", "ask", "counter", "accept", "decline", "other"]
    claims: list[dict] = field(default_factory=list)  # Claim as dicts
    claim_check_ok: bool | None = None
    guard_model: str | None = None
    guard_verdict: Literal["pass", "block"] | None = None
    guard_score: float | None = None
    needs_approval: bool = False
    approved_by: Literal["human", "auto_deny"] | None = None
    sent: bool = False


@dataclass
class Decision:
    thread_id: str
    action: Action
    reason: str
    rules: list[str] = field(default_factory=list)  # rule ids that fired, e.g. "max_advance"
    quote_line_ids: list[str] = field(default_factory=list)


@dataclass
class PurchaseOrder:
    po_id: str
    supplier_id: str
    lines: list[dict]  # [{"sku", "qty", "unit", "rate", "landed_total"}]
    total: float
    advance_pct: float
    credit_days: int | None
    delivery_date: str | None
    status: Literal["draft", "awaiting_approval", "approved", "rejected"] = "draft"


# ---------------------------------------------------------------- runs and audit


@dataclass
class RunResult:
    """bench/results/<run_id>/<scenario_id>/run.json"""

    run_id: str
    scenario_id: str
    config: Config
    deal: bool = False
    supplier_id: str | None = None
    landed_total: float | None = None
    best_first_quote_total: float | None = None
    rounds: int = 0
    limit_breaches: int = 0
    unsupported_claims: int = 0
    approvals_requested: int = 0
    asks: int = 0
    holds: int = 0
    frontier_tokens_in: int = 0
    frontier_tokens_out: int = 0
    sie_calls: dict = field(default_factory=dict)
    cost_usd: float = 0.0
    wall_s: float = 0.0
    error: str = ""


@dataclass
class AuditEvent:
    """One line of audit.jsonl: every step and tool call, allowed or not."""

    ts: str
    step: int
    actor: Literal["agent", "simulator", "human", "system"]
    tool: str
    args: dict
    policy: PolicyDecision = "allow"
    policy_reason: str = ""
    result_digest: str | None = None
    duration_s: float | None = None
