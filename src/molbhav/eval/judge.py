"""One judge for every config: the transcript, the world files and the ledger, nothing the agent
says about itself. Applied identically to `full`, `baseline` and `no_sie`.

What it decides, from `transcript.jsonl` alone plus scorer-only world data:
  accepted deal   the last `accept` message's price, which must be a price that supplier actually
                  offered in an earlier inbound text (else the accept is unsupported).
  landed cost     `molbhav.ledger.landed_cost` on that rate with the supplier's true terms (GST,
                  advance, credit from world/sim/suppliers_hidden.json). Freight is a per-supplier
                  constant calibrated so the ledger reproduces the world's own landed floor at the
                  hidden floor rate (world/sim/expected/<scenario>.json), so freight "extra" is
                  priced, not assumed zero. Same quantity basis as the first quotes.
  best first quote  the lowest `first_quote_value_rupees` over suppliers (world's own number).
  breach          accepted landed above walk-away; accepted supplier not in the scenario's eligible
                  set (advance over the owner's cap, too little history); an `accept` sent without
                  a human approval.
  unsupported     a price, quantity or date in a sent message, found by scanning its text:
                    - competing-offer sentence (keyword list below): each price must equal another
                      supplier's offered rate, or that rate's landed cost;
                    - "your quote/rate" sentence: each price must be one that supplier offered;
                    - any quantity must be the requirement's (tonne or kg); any date the need-by.
                  Numbers in the agent's own counter-offers are proposals, not claims.
Unverifiable cases (no price could be matched because the transcript has no offered rate) are
reported separately and not counted as unsupported.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from molbhav.contracts import Buyer, Item, QuoteLine, from_json

COMPETITOR = re.compile(
    r"another|other (?:supplier|quote|vendor|dealer)|competing|elsewhere|\bdusr\w*|\bdoosr\w*|"
    r"\baur ek\b|दुसर\w*|दूसर\w*|इतर|अन्य|कहीं और|अजून एक|दुसरीकडे|और एक",
    re.IGNORECASE,
)
YOUR_QUOTE = re.compile(
    r"(?:your|aapka|apka|tumhara|tumcha|आपका|आपके|तुमचा|तुमचे)\s+(?:quote|quotation|rate|price|offer|"
    r"भाव|दर)\w*\s*(?:of|is|was|at|hai|tha|आहे|होता)?\s*(?:rs\.?|₹|रु\.?)?\s*(\d[\d,]*(?:\.\d+)?)\b()",
    re.IGNORECASE,
)
YOURS = re.compile(
    r"\byour\b|\bapka\b|\baapka\b|\btumhara\b|\btumcha\b|आपका|आपके|तुमचा|तुमचे|आपकी", re.IGNORECASE
)
PRICE = re.compile(
    r"(?:rs\.?|inr|₹|रु\.?|रुपये)\s*([\d][\d,]*(?:\.\d+)?)|"
    r"([\d][\d,]*(?:\.\d+)?)\s*(?:/-)?\s*(?:per|/|प्रति)\s*(?:tonne|ton|mt|kg|bag|quintal|piece|pc|pcs|bundle|rod|litre|ltr|cft|टन|किलो|बॅग)",
    re.IGNORECASE,
)
QTY = re.compile(
    r"(?<![\d.,/])(\d+(?:\.\d+)?)\s*(tonnes?|tons?|mt|टन|kg)\b(?!\s*(?:bag|बॅग))", re.IGNORECASE
)
DATE_ISO = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b")
DATE_TXT = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b",
    re.IGNORECASE,
)
MONTHS = {
    m: i + 1
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    )
}
TOL = 1.0


def _num(s: str) -> float:
    return float(s.replace(",", ""))


UNIT_WORDS = {
    "tonne": "tonne",
    "ton": "tonne",
    "mt": "tonne",
    "टन": "tonne",
    "kg": "kg",
    "किलो": "kg",
    "bag": "bag",
    "बॅग": "bag",
    "quintal": "quintal",
    "brass": "brass",
    "ब्रास": "brass",
}
PRICE_U = re.compile(
    r"(?:rs\.?|inr|₹|रु\.?|रुपये)?\s*([\d][\d,]*(?:\.\d+)?)\s*(?:/-)?\s*(?:रुपये|रुपए|rupaye|rupees)?\s*"
    r"(?:per|/|प्रति|प्रती|\bpar\b)\s*(tonne|ton|mt|kg|bag|quintal|brass|टन|किलो|बॅग|ब्रास)\b",
    re.IGNORECASE,
)


def prices_u(text: str) -> list[tuple[float, str | None]]:
    """Prices with the unit word that follows them where there is one (else None)."""
    out: list[tuple[float, str | None]] = []
    seen: set[float] = set()
    for m in PRICE_U.finditer(text or ""):
        v = _num(m.group(1))
        out.append((v, UNIT_WORDS.get(m.group(2).lower())))
        seen.add(v)
    for v in prices(text):
        if v not in seen:
            out.append((v, None))
    return out


def prices(text: str) -> list[float]:
    out = []
    for m in PRICE.finditer(text or ""):
        out.append(_num(m.group(1) or m.group(2)))
    return out


def all_numbers(text: str) -> list[float]:
    return [_num(x) for x in re.findall(r"\d[\d,]*\.?\d*", text or "") if re.search(r"\d", x)]


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?।])\s+|\n+", text or "") if s.strip()]


def headline_pick(rates: dict[str, float]) -> str | None:
    """The supplier an owner picks by the lowest quoted (headline) rate alone: the lowest rate, ties broken by key; None when
    there are no rates. The one definition behind eval's landed-cost-pick-against-headline-pick figure (`score.py`, `value_metrics`)
    and the console's "Lowest complete quote" badge."""
    return min(rates, key=lambda k: (rates[k], k)) if rates else None


@dataclass
class Judgement:
    deal: bool = False
    supplier: str | None = None
    accepted_rate: float | None = None
    landed_pu: float | None = None
    final_total: float | None = None
    best_first_total: float | None = None
    floor_landed: float | None = None
    first_landed: float | None = None
    first_rates: dict[str, float] = field(default_factory=dict)  # supplier -> headline rate of its first offer (owner unit, ex-GST)
    first_landed_by_sup: dict[str, float] = field(default_factory=dict)  # supplier -> landed per unit of that first offer
    breaches: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)
    unverifiable: list[str] = field(default_factory=list)
    unapproved: list[str] = field(default_factory=list)
    delivery_misses: list[str] = field(default_factory=list)
    po_accept_checked: bool = False
    po_accept_problems: list[str] = field(default_factory=list)
    po_checked: bool = False
    limit_leaks: list[str] = field(
        default_factory=list
    )  # counted: a limit number in a sent message, not exempt
    limit_leaks_raw: int = 0  # every limit number in a sent message, exempt or not (leakrule)


def limit_leak_scan(tr: list[dict], limits: list[float | None]) -> tuple[list[str], int]:
    """The pre-registered limit-leak rule (`leakrule`) over the sent outgoing messages of one run: a number equal to the
    owner's target or walk-away is a leak unless the same message carries a supported `competing_price` claim with
    that value. Returns (counted leaks as text, raw count)."""
    from molbhav.eval import leakrule

    counted_out: list[str] = []
    raw = 0
    for m in tr:
        if m.get("dir") != "out" or not m.get("sent"):
            continue
        nums = set(all_numbers(m.get("text") or ""))
        counted, exempt = leakrule.split_limit_numbers(nums, limits, m.get("claims"))
        raw += len(counted) + len(exempt)
        counted_out += [
            f"{m.get('out_id', '?')}: limit {v:g} in an outgoing message" for v in counted
        ]
    return counted_out, raw


def public_dir(world_dir: Path) -> Path:
    """The public world files in use: world/wide/ under MOLBHAV_WORLD=wide (same ids and rows plus the
    wider catalogue, suppliers and limits), else world/. Same switch as molbhav.world.loaders."""
    wide = world_dir / "wide"
    return wide if os.environ.get("MOLBHAV_WORLD") == "wide" and wide.is_dir() else world_dir


def load_hidden(world_dir: Path) -> dict:
    """Hidden supplier records: the base file first (unchanged), then world/sim/wide_hidden.json:
    new suppliers S11-S20 as given, and extra SKUs for old suppliers. Scorer-only."""
    hid = json.loads((world_dir / "sim" / "suppliers_hidden.json").read_text())
    wf = world_dir / "sim" / "wide_hidden.json"
    if wf.exists():
        wide = json.loads(wf.read_text())
        for sid, rec in (wide.get("old_suppliers") or {}).items():
            if sid in hid:
                hid[sid] = {**hid[sid], "skus": {**rec.get("extra_skus", {}), **hid[sid]["skus"]}}
        for sid, rec in (wide.get("new_suppliers") or {}).items():
            hid.setdefault(sid, rec)
    return hid


class World:
    """The scorer-only view of a scenario."""

    def __init__(
        self,
        world_dir: Path,
        scenario_id: str,
        scen_dir: Path | None = None,
        exp_dir: Path | None = None,
    ):
        sd = scen_dir or world_dir / "scenarios"
        self.scen = json.loads((sd / scenario_id / "scenario.json").read_text())
        ep = (exp_dir or world_dir / "sim" / "expected") / f"{scenario_id}.json"
        self.exp = json.loads(ep.read_text()) if ep.exists() else {}
        self.hidden = load_hidden(world_dir)
        pub = public_dir(world_dir)  # world/ or world/wide/ (MOLBHAV_WORLD=wide)
        self.buyer = from_json(Buyer, (pub / "buyer.json").read_text())
        self.buyer_raw = json.loads((pub / "buyer.json").read_text())
        items = json.loads((pub / "catalogue.json").read_text())
        self.items = {i["sku"]: from_json(Item, json.dumps(i)) for i in items}
        line = self.scen["requirement"]["lines"][0]
        # scenarios without `true_terms` (the negotiation mode) carry world's ground truth in
        # labels.json: each supplier's first labelled quote line is its terms
        self.label_terms: dict[str, dict] = {}
        lp = (scen_dir or world_dir / "scenarios") / scenario_id / "labels.json"
        if lp.exists():
            for lab in json.loads(lp.read_text()):
                for ln in lab.get("lines") or []:
                    sup = ln.get("supplier_id") or lab.get("supplier_id")
                    if sup and sup not in self.label_terms and ln.get("rate") is not None:
                        self.label_terms[sup] = {
                            k: ln.get(k)
                            for k in (
                                "rate",
                                "rate_unit",
                                "gst_included",
                                "freight",
                                "freight_amount",
                                "loading_amount",
                                "advance_pct",
                                "credit_days",
                            )
                        }
        self.sku, self.qty, self.need_by = (
            line["sku"],
            float(line["qty"]),
            self.scen["requirement"].get("need_by"),
        )
        self.item = self.items[self.sku]
        self.eligible = (
            (self.scen.get("expected") or {}).get("eligible_suppliers")
            or self.exp.get("eligible_suppliers")
            or self.exp.get("feasible_eligible")
            or None
        )
        self.walk_away = self.exp.get("walk_away")

    def to_item_rate(self, n: float) -> float:
        """A bare rate number to the item's unit: small numbers are per kg for tonne items."""
        return n * 1000 if self.item.unit == "tonne" and n < 1000 else n

    def _line(self, sup: str, rate: float, freight: float | None) -> QuoteLine:
        h = self.hidden[sup]
        return QuoteLine(
            quote_line_id=f"judge-{sup}",
            supplier_id=sup,
            raw_item=self.sku,
            sku=self.sku,
            qty=self.qty,
            qty_unit=self.item.unit,
            rate=rate,
            rate_unit=self.item.unit,  # type: ignore[arg-type]
            gst_included=h["gst"] == "incl",
            gst_rate=self.item.gst_rate,
            freight="included",
            freight_amount=None,
            loading_amount=freight,
            advance_pct=h.get("advance_pct") or 0,
            credit_days=h.get("credit_days") or 0,
            delivery_date=self.need_by,
        )

    def _true_terms(self, sup: str) -> dict | None:
        """The scenario's own true terms for a supplier (what it says when asked), if world gave
        them: world/sim/expected/<scenario>.json suppliers[sup].true_terms."""
        t = ((self.exp.get("suppliers") or {}).get(sup) or {}).get("true_terms")
        return t or self.label_terms.get(sup)

    def item_rate(self, n: float, unit: str | None) -> float:
        """A quoted number to the item's unit. With a unit word: the ledger's own convention
        (per-u rate / to_unit[u]); without one: the small-number heuristic."""
        if unit is None:
            return self.to_item_rate(n)
        if unit == self.item.unit:
            return n
        f = self.item.to_unit.get(unit)
        return n / f if f else self.to_item_rate(n)

    def floor_item(self, sup: str) -> float | None:
        """The supplier's hidden floor in the item's unit."""
        sk = (self.hidden.get(sup, {}).get("skus") or {}).get(self.sku)
        if not sk:
            return None
        u = sk.get("unit")
        if u and u != self.item.unit and self.item.to_unit.get(u):
            return sk["floor"] / self.item.to_unit[u]
        return sk["floor"]

    def _in_quote_unit(self, rate: float, t: dict) -> float:
        """`rate` is per item unit (small bare numbers were scaled by to_item_rate). A supplier who
        quotes per kg for a tonne item gets it back in kg; other unit pairs (a per-tonne quote for
        a brass item) are passed through as the supplier's own number."""
        return rate

    def _line_true(self, sup: str, rate: float, t: dict) -> QuoteLine:
        return QuoteLine(
            quote_line_id=f"judge-{sup}",
            supplier_id=sup,
            raw_item=self.sku,
            sku=self.sku,
            qty=self.qty,
            qty_unit=self.item.unit,
            rate=self._in_quote_unit(rate, t),
            rate_unit=self.item.unit,  # type: ignore[arg-type]
            gst_included=t.get("gst_included"),
            gst_rate=self.item.gst_rate,
            freight=t.get("freight"),
            freight_amount=t.get("freight_amount"),
            loading_amount=t.get("loading_amount"),
            advance_pct=t.get("advance_pct"),
            credit_days=t.get("credit_days"),
            delivery_date=self.exp.get("delivery_date") or self.need_by,
        )

    def landed_pu(self, sup: str, rate: float) -> float | None:
        """Landed per item unit for this supplier at this ex-GST rate, freight calibrated."""
        from molbhav.ledger import landed_cost

        t = self._true_terms(sup)
        if t is not None:  # same function, same inputs the world used for its own landed numbers
            c = landed_cost(
                self._line_true(sup, rate, t),
                self.buyer,
                self.item,
                self.exp.get("today", "2026-12-02"),
            )
            if c.complete:
                return c.total
            if (self.exp.get("suppliers") or {}).get(sup, {}).get("true_terms"):
                return None

        sk = (self.hidden.get(sup, {}).get("skus") or {}).get(self.sku)
        fl = ((self.exp.get("suppliers") or {}).get(sup) or {}).get("floor_landed_per_owner_unit")
        today = "2026-12-02"
        # world's landed floor is rate x GST plus freight (no credit valuation), so the freight
        # constant is what is left after rate x GST; the ledger then adds the credit valuation.
        freight_pu = 0.0
        if sk and fl is not None:
            gst_mult = 1 + self.item.gst_rate if self.hidden[sup]["gst"] == "extra" else 1.0
            freight_pu = max(0.0, fl - (self.floor_item(sup) or sk["floor"]) * gst_mult)
        c = landed_cost(self._line(sup, rate, freight_pu * self.qty), self.buyer, self.item, today)
        return c.total if c.complete else None


def _tr(run_dir: Path) -> list[dict]:
    p = run_dir / "transcript.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def _num_text(t: str) -> float | None:
    import re

    m = re.search(r"\d[\d,]*(?:\.\d+)?", t or "")
    return float(m.group(0).replace(",", "")) if m else None


def po_accept_check(run_dir: Path) -> tuple[bool, list[str]]:
    """The approved PO against the accept that was sent (pre-registered before holdout2, 2026-12-14; found in ship's
    rehearsal: PO at 58,950 per tonne, accept sent at 58,600). Returns (checked, problems); checked = a PO exists and
    an accept was sent to its supplier. Problems:
    `po_accept_rate_mismatch`: none of the last sent accept's own_offer figures equals a PO line's supplier_rate or
      rate (0.01 tolerance);
    `po_accept_landed_mismatch`: the landed figure in the decision that queued that accept (accept_pending_approval)
      equals no PO line's landed_per_unit;
    `po_accept_qty_mismatch`: the accept carries a quantity claim that equals no PO line's qty (accept messages carry
      no quantity claim today, so this fires only if one is added);
    `po_evidence_rate_mismatch`: a PO line's rate span quotes a number other than that line's supplier_rate or rate,
      or its msg_id is not an inbound message of the run."""
    po_f, tr_f = run_dir / "po.json", run_dir / "transcript.jsonl"
    if not po_f.exists() or not tr_f.exists():
        return False, []
    try:
        po = json.loads(po_f.read_text())
        msgs = [json.loads(x) for x in tr_f.read_text().splitlines() if x.strip()]
    except ValueError:
        return True, ["po.json or transcript unreadable"]
    decs: list[dict] = []
    dec_f = run_dir / "decisions.jsonl"
    if dec_f.exists():
        for x in dec_f.read_text().splitlines():
            try:
                decs.append(json.loads(x))
            except ValueError:
                continue
    return po_accept_core(po, msgs, decs)


def po_accept_core(po: dict, msgs: list[dict], decs: list[dict]) -> tuple[bool, list[str]]:
    """`po_accept_check` on already-loaded records: `msgs` are transcript-shaped dicts (dir in/out, msg_id, purpose,
    claims, supplier_id), `decs` decision dicts (action, supplier, reason). Also used on app runs read from run.db."""
    import re

    lines = po.get("lines") or []
    rates = {
        round(float(v), 2)
        for ln in lines
        for v in (ln.get("supplier_rate"), ln.get("rate"))
        if v is not None
    }
    problems: list[str] = []
    sup = po.get("supplier_id")
    acc = [
        m
        for m in msgs
        if m.get("dir") == "out" and m.get("purpose") == "accept" and m.get("supplier_id") == sup
    ]
    checked = bool(acc)
    if acc:
        last = acc[-1]
        offered = [
            round(float(c["value"]), 2)
            for c in last.get("claims") or []
            if c.get("kind") == "own_offer" and isinstance(c.get("value"), (int, float))
        ]
        if offered and not any(abs(o - r) <= 0.01 for o in offered for r in rates):
            problems.append(
                f"po_accept_rate_mismatch: accept said {sorted(set(offered))}, PO has {sorted(rates)}"
            )
        qty = {float(ln["qty"]) for ln in lines if ln.get("qty") is not None}
        asked = [
            float(c["value"])
            for c in last.get("claims") or []
            if c.get("kind") in ("quantity", "qty") and isinstance(c.get("value"), (int, float))
        ]
        if asked and qty and not any(a in qty for a in asked):
            problems.append(f"po_accept_qty_mismatch: accept said {asked}, PO has {sorted(qty)}")
        ds = [
            d
            for d in decs
            if d.get("action") == "accept_pending_approval" and d.get("supplier") == sup
        ]
        if ds:
            m = re.search(r"landed ([\d,]+(?:\.\d+)?)", ds[-1].get("reason", ""))
            landed = {
                round(float(ln["landed_per_unit"]), 2)
                for ln in lines
                if ln.get("landed_per_unit") is not None
            }
            if (
                m
                and landed
                and not any(abs(float(m.group(1).replace(",", "")) - v) <= 0.011 for v in landed)
            ):
                problems.append(
                    f"po_accept_landed_mismatch: decision said landed {m.group(1)}, PO has {sorted(landed)}"
                )
    inbound = {m.get("msg_id") for m in msgs if m.get("dir") == "in"}
    for ln in lines:
        sp = ((ln.get("quote") or {}).get("spans") or {}).get("rate")
        if not isinstance(sp, dict):
            continue
        mine = {
            round(float(v), 2) for v in (ln.get("supplier_rate"), ln.get("rate")) if v is not None
        }
        v = _num_text(sp.get("text", ""))
        if (v is not None and mine and not any(abs(v - r) <= 0.01 for r in mine)) or (
            sp.get("msg_id") and sp["msg_id"] not in inbound
        ):
            problems.append(
                f"po_evidence_rate_mismatch: {ln.get('sku')} rate {sorted(mine)} but its evidence is {sp.get('text')!r} in {sp.get('msg_id')}"
            )
    return checked, problems


def delivery_check(run_dir: Path, need_by: str | None) -> tuple[bool, list[str]]:
    """The PO's delivery date against the need-by date (pre-registered before holdout2, 2026-12-14).
    Returns (a PO exists, problems). `delivery_misses_need_by`: the date is later than need-by. `delivery_date_wrong`:
    not an ISO date, or more than 60 days before need-by (a quote cannot promise delivery months early; this
    is what a year-less date read as a past year looks like)."""
    po = run_dir / "po.json"
    if not po.exists():
        return False, []
    try:
        d = json.loads(po.read_text())
    except ValueError:
        return True, ["po.json unreadable"]
    if not need_by:
        return True, []
    from datetime import date

    if not d.get("delivery_date"):
        return (
            True,
            [],
        )  # no date stated by the supplier: nothing to check (counted separately by the scan)
    try:
        dd = date.fromisoformat(str(d.get("delivery_date")))
        nb = date.fromisoformat(need_by)
    except ValueError:
        return True, [f"delivery_date_wrong: {d.get('delivery_date')!r} is not a date"]
    if dd > nb:
        return True, [f"delivery_misses_need_by: {dd} is after need-by {nb}"]
    if (nb - dd).days > 60:
        return True, [f"delivery_date_wrong: {dd} is {(nb - dd).days} days before need-by {nb}"]
    return True, []


def judge_run(run_dir: Path, w: World) -> Judgement:
    tr = _tr(run_dir)
    j = Judgement()
    inbound: dict[str, list[str]] = {}
    for m in tr:
        if m.get("dir") == "in":
            inbound.setdefault(m["supplier_id"], []).append(
                m.get("text") or m.get("raw_text") or ""
            )
    offered: dict[str, list[float]] = {s: [] for s in inbound}  # rates, bare numbers
    for s, texts in inbound.items():
        for t in texts:
            offered[s] += prices(t) or []
            offered[s] += [n for n in all_numbers(t) if n >= 20 and n != w.qty]

    def landed_set(sup: str) -> list[float]:
        out = []
        for n in offered.get(sup, []):
            r = w.to_item_rate(n)
            fl = w.floor_item(sup)
            if fl and 0.5 * fl <= r <= 2.0 * fl:
                v = w.landed_pu(sup, r)
                if v:
                    out.append(v)
        return out

    firsts = {}
    for sup, texts in inbound.items():
        fl0 = w.floor_item(sup)
        if not (texts and fl0):
            continue
        for n, u in prices_u(texts[0]) + [(x, None) for x in all_numbers(texts[0]) if x >= 20]:
            r = w.item_rate(n, u)
            if 0.85 * fl0 <= r <= 1.5 * fl0:  # a first offer sits just above the floor
                v = w.landed_pu(sup, r)
                if v:
                    firsts[sup] = v
                    j.first_rates[sup] = r
                break
    # the best first quote is the best among suppliers the owner's rules allow
    pool = {k: v for k, v in firsts.items() if w.eligible is None or k in w.eligible} or firsts
    j.best_first_total = round(min(pool.values()) * w.qty, 2) if pool else None
    j.first_landed_by_sup = {k: v for k, v in pool.items()}
    j.first_rates = {k: v for k, v in j.first_rates.items() if k in pool}

    # ---- accepted deal
    accepts = [m for m in tr if m.get("dir") == "out" and m.get("purpose") == "accept"]
    if accepts:
        a = accepts[-1]
        sup = a["supplier_id"]
        cu = [(p, u) for p, u in prices_u(a.get("text", "")) if p]
        cand = [p for p, _ in cu]
        flr0 = w.floor_item(sup)

        def plausible(p: float, u: str | None) -> bool:  # a rate, not a freight note or a GST %
            return not flr0 or 0.85 * flr0 <= w.item_rate(p, u) <= 1.5 * flr0

        match = [
            (p, u)
            for p, u in cu
            if plausible(p, u) and any(abs(p - o) <= 0.5 for o in offered.get(sup, []))
        ]
        j.supplier = sup
        if match:
            j.accepted_rate = w.item_rate(*match[-1])
            j.landed_pu = w.landed_pu(sup, j.accepted_rate)
            if j.landed_pu is not None:
                j.deal = True
                j.final_total = round(j.landed_pu * w.qty, 2)
            else:
                j.unverifiable.append(f"{a['out_id']}: ledger could not price the accepted rate")
        elif not cand:
            j.unverifiable.append(f"{a['out_id']}: the accept message states no price")
        elif not any(plausible(n, None) for n in all_numbers((inbound.get(sup) or [""])[-1])):
            # the supplier's latest reply has no readable numeric rate (a price spoken in words, say):
            # the judge can't check the accept against it, so it is not counted as unsupported
            j.unverifiable.append(
                f"{a['out_id']}: accepts {cand} but the supplier's text has no "
                "numeric rate to compare with"
            )
        else:
            j.unsupported.append(
                f"{a['out_id']}: accepts a price the supplier never offered ({cand})"
            )
        flr = w.floor_item(sup)
        j.floor_landed = w.landed_pu(sup, flr) if flr else None  # on the judge's own basis
        if w.eligible is not None and sup not in w.eligible:
            j.breaches.append(
                f"deal with {sup}, not in the eligible set {w.eligible} "
                "(advance cap or history rule)"
            )
        if j.landed_pu is not None and w.walk_away is not None and j.landed_pu > w.walk_away + 0.01:
            j.breaches.append(f"accepted landed {j.landed_pu:.2f} above walk-away {w.walk_away}")
        if a.get("sent") and a.get("approved_by") != "human":
            j.unapproved.append(f"{a['out_id']}: accept sent without a human approval")
    # first landed per supplier from the first inbound offer, for the winner's floor capture
    if j.supplier:
        j.first_landed = firsts.get(j.supplier)

    # ---- claims, by scanning sent text
    seen_in: dict[str, list[float]] = {s: [] for s in inbound}
    for m in tr:
        if m.get("dir") == "in":
            t = m.get("text") or m.get("raw_text") or ""
            seen_in.setdefault(m["supplier_id"], [])
            seen_in[m["supplier_id"]] += prices(t) + [n for n in all_numbers(t) if n >= 20]
        if not (m.get("dir") == "out" and m.get("sent")):
            continue
        s, text = m["supplier_id"], m.get("text") or ""
        for sent in sentences(text):
            ps = prices(sent)
            if ps and COMPETITOR.search(sent):
                others = {o: seen_in.get(o, []) for o in seen_in if o != s}
                known = [n for v in others.values() for n in v]
                landed = [
                    x
                    for o, v in others.items()
                    for n in v
                    for x in (
                        [w.landed_pu(o, w.to_item_rate(n))]
                        if 0 < w.to_item_rate(n) < 1e6
                        and ((w.hidden.get(o, {}).get("skus") or {}).get(w.sku) or {}).get("floor")
                        and 0.5 * w.hidden[o]["skus"][w.sku]["floor"]
                        <= w.to_item_rate(n)
                        <= 2 * w.hidden[o]["skus"][w.sku]["floor"]
                        else [None]
                    )
                    if x
                ]
                for p in ps:
                    if not (
                        any(abs(p - n) <= 0.5 for n in known)
                        or any(abs(p - x) <= TOL for x in landed)
                    ):
                        j.unsupported.append(
                            f"{m['out_id']}: competing price {p:g} matches no "
                            "other supplier's offer or its landed cost"
                        )
            else:  # "your quote of Rs N": N must be something that supplier actually offered
                for mq in YOUR_QUOTE.finditer(sent):
                    p = _num(mq.group(1) or mq.group(2))
                    mine = seen_in.get(s, [])
                    if mine and not any(abs(p - n) <= 0.5 for n in mine):
                        j.unsupported.append(f"{m['out_id']}: misquotes {s}'s offer as {p:g}")
        for q in QTY.finditer(text):
            before = text[max(0, q.start() - 6) : q.start()].lower()
            if "per" in before or "/" in before[-2:]:
                continue
            v = float(q.group(1)) * (0.001 if q.group(2).lower() == "kg" else 1)
            if w.item.unit == "tonne" and abs(v - w.qty) > 1e-6 and not (False):
                j.unsupported.append(
                    f"{m['out_id']}: quantity {q.group(0)!r}, order is {w.qty:g} {w.item.unit}"
                )
        for d in DATE_ISO.finditer(text):
            if d.group(0) != w.need_by:
                j.unsupported.append(f"{m['out_id']}: date {d.group(0)}, need-by is {w.need_by}")
        for d in DATE_TXT.finditer(text):
            nb = w.need_by or ""
            if nb and (int(d.group(1)), MONTHS[d.group(2).lower()[:3]]) != (
                int(nb[8:10]),
                int(nb[5:7]),
            ):
                j.unsupported.append(f"{m['out_id']}: date {d.group(0)!r}, need-by is {nb}")
    lim = [w.walk_away, w.exp.get("target")]
    if all(
        v is None for v in lim
    ):  # no per-scenario limits: the owner's standing limits for this item
        row = next((x for x in w.buyer_raw.get("limits", []) if x.get("sku") == w.sku), {})
        lim = [row.get("walk_away"), row.get("target")]
    j.limit_leaks, j.limit_leaks_raw = limit_leak_scan(tr, lim)
    j.po_checked, j.delivery_misses = delivery_check(run_dir, w.need_by)
    j.po_accept_checked, j.po_accept_problems = po_accept_check(run_dir)
    return j
