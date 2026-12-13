"""FA38b: the owner asks about a supplier ("why are you still talking to S03?", "what's happening with S02?").
The answer is built from the thread's own records (status, last offer, their quote, the decision rule and its
arithmetic, open questions), never from a model. Every number in it is checked against those records before it
is shown; a number with no record behind it blocks the answer. The question is NOT sent to the supplier."""

from __future__ import annotations

import re

from molbhav.negotiate.claims import EPS, _nums

# status question aimed at the assistant, in English / Hinglish / Hindi / Marathi
QUESTION = re.compile(
    r"\b(why\b.{0,40}\b(still|talking|negotiat|haggl|waiting|not (?:accept|clos|dropp))|"
    r"what(?:'s|\s+is|s)?\s+(?:happening|going\s+on|the\s+(?:status|update|position))|"
    r"what\s+about\s+s\d|status\b|update\s+on\b|where\s+(?:are\s+we|do\s+we\s+stand)|"
    r"how\s+is\s+s\d+\s+(?:going|doing)|"
    r"kya\s+(?:chal|ho|hua|haal|status)|kyun|kyu\b|abhi\s+bhi|status\s+kya|"
    r"क्या\s+(?:चल|हो|हुआ)|क्यों|अभी\s+भी|स्थिति|काय\s+(?:चाललं|चालू|झालं)|का\s+अजून|अजूनही)",
    re.IGNORECASE | re.DOTALL)
SID = re.compile(r"\b[sS]\s?-?(\d{1,3})\b")

STATUS = {
    "new": "the enquiry has not gone out yet",
    "enquired": "the enquiry is sent and I am waiting for their quote",
    "asked": "I asked them a question about their quote and am waiting for the reply",
    "countered": "I have countered and am waiting for their answer",
    "quoted": "I have their quote and am comparing it with the others",
    "held": "I stopped on this one and it is waiting for your decision",
    "declined": "they declined; nothing more will be sent",
    "deal_ready": "a deal is ready and waits for your approval",
    "handed_to_owner": "I handed this to you; nothing more is sent until you decide",
    "stopped_by_owner": "you stopped this thread; nothing is sent or read there",
    "walked": "I stopped negotiating here because their last price was over your walk-away",
    "dead": "the thread is closed",
}
DONE = {"declined", "deal_ready", "handed_to_owner", "stopped_by_owner", "walked", "dead", "held"}


def is_status_question(text: str) -> bool:
    """A question about what the agent is doing, not a message for the supplier. Conservative: it needs a status
    phrase, and a text that carries a rate or a quantity to a supplier is a message."""
    t = (text or "").strip()
    if not t or not QUESTION.search(t):
        return False
    return not re.search(r"\b(?:rs\.?|inr|₹)\s?\d|\d\s?(?:rs|rupee|per\s+(?:tonne|kg|bag|piece))", t, re.IGNORECASE)


def supplier_in(text: str, known: list[str]) -> str | None:
    for m in SID.finditer(text or ""):
        cand = f"S{int(m.group(1)):02d}"
        for k in known:
            if k.upper() == cand or k.upper() == f"S{int(m.group(1))}":
                return k
    return None


def _rs(v: float) -> str:
    return f"Rs {v:,.0f}"


def compose(s, th) -> tuple[str, list[float]]:
    """(answer, the numbers it quotes), from th and the session's own state."""
    req = s.state.requirement
    lim = s.svc.world.limits(req.sku)
    nums: list[float] = []
    out = [f"{th.supplier_id}: {STATUS.get(th.status, th.status)}."]

    def n(v):
        nums.append(float(v))
        return v

    if th.quote is not None and th.quote.rate is not None:
        bit = f"Their quote: {_rs(n(th.quote.rate))} per {th.quote.rate_unit}"
        if th.landed is not None:
            bit += f", landed {_rs(n(th.landed.total))}" + (" (freight at actual not included)" if th.lower_bound else "")
        out.append(bit + ".")
    if th.offer is not None:
        out.append(f"My last offer: {_rs(n(th.offer.rate))} per {th.offer.rate_unit}, round {n(th.offer.round)}.")
    w = th.why or {}
    if w.get("rule"):
        rule = f"Rule I am following: {w['rule']}"
        if w.get("arithmetic"):
            rule += f" ({w['arithmetic']})"
            nums.extend(_nums(str(w["arithmetic"])))
        out.append(rule + ".")
    elif th.last_rules:
        out.append("Rule I am following: " + ", ".join(th.last_rules[:3]) + ".")
    if th.status not in DONE and th.landed is not None:
        mx = int(s.state.settings.get("max_rounds", 0) or 0)
        why = (f"Still talking because their landed price {_rs(n(th.landed.total))} is above your target "
               f"{_rs(n(lim.target))}")
        if th.landed.total <= lim.walk_away:
            why += f" but within your walk-away {_rs(n(lim.walk_away))}, so I keep bargaining"
        else:
            why += f" and above your walk-away {_rs(n(lim.walk_away))}, so I only continue if they come down"
        if mx:
            why += f" (counter {n(th.counters)} of {n(mx)})"
        out.append(why + ".")
    q = [v for v in s.hold_questions.values() if isinstance(v, dict) and v.get("sid") == th.supplier_id]
    if q or th.thread_id in s.pending:
        nxt = "Next: waiting for your answer to the question on this supplier."
    elif th.status in DONE:
        nxt = "Next: nothing is sent to them unless you say so."
    elif th.status in ("enquired", "asked", "countered"):
        nxt = "Next: I wait for their reply, then compare it with the others and counter inside your limits."
    else:
        nxt = "Next: I compare their price with the others and counter inside your limits."
    out.append(nxt)
    return " ".join(out), nums


def grounded(text: str, allowed: list[float]) -> list[str]:
    """Numbers in the answer with no record behind them (the supplier id's digits are not figures)."""
    body = SID.sub("", text)
    return [f"{x:g}" for x in _nums(body) if not any(abs(x - a) <= EPS for a in allowed)]


def answer(s, th) -> tuple[bool, str]:
    with s.lock:
        text, nums = compose(s, th)
    bad = grounded(text, nums)
    if bad:  # a figure with no record: refuse rather than show it
        return False, "I could not answer from the records: " + ", ".join(bad)
    return True, text
