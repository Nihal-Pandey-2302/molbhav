"""Drafting outgoing messages. The drafter gets *facts* (numbers pre-computed in code and already
formatted) and returns text plus the structured claims it made. It never does arithmetic."""

from __future__ import annotations

import json
import re
from typing import Protocol

from molbhav.contracts import Claim, Lang


class Drafter(Protocol):
    def draft(self, purpose: str, lang: Lang, facts: dict) -> tuple[str, list[Claim]]: ...


def _claims(facts: dict) -> list[Claim]:
    out = []
    if "offer_text" in facts:
        out.append(Claim(facts["offer_text"], "own_offer", facts["offer_value"],
                         facts.get("offer_record")))
    if "competitor_text" in facts:
        out.append(Claim(facts["competitor_text"], "competing_price", facts["competitor_value"],
                         facts["competitor_record"]))
    if "qty_text" in facts:
        out.append(Claim(facts["qty_text"], "quantity", facts.get("qty_value")))
    if facts.get("need_by"):
        out.append(Claim(facts["need_by"], "date", facts["need_by"]))
    if facts.get("deliver_by_text"):
        out.append(Claim(facts["deliver_by_text"], "date", facts.get("deliver_by_iso")))
    return out


class TemplateDrafter:
    """Deterministic, no model. Used in tests and as the fallback when the model is unavailable.
    English/Hinglish only; real drafting in other languages goes through LLMDrafter."""

    def draft(self, purpose, lang, facts):
        item = facts.get("item", "")
        if purpose == "ask" and (facts.get("readback") or facts.get("unit_confirm")):
            from molbhav.negotiate.templates import render

            t, claims = render("ask", lang, facts)  # type: ignore[misc]
            return t, claims
        if purpose == "enquiry":
            t = (f"Namaste. Hamein {facts['qty_text']} {item} chahiye, {facts.get('site', '')} "
                 f"pe delivery, {facts.get('need_by') or 'jaldi'} tak. Rate, GST included ya extra, "
                 f"freight, loading aur payment terms bataiye.")
        elif purpose == "ask":
            t = f"Ek baat clear kar dijiye {item} ke liye: " + "; ".join(facts["questions"]).rstrip("?") + "?"
        elif purpose == "counter":
            t = f"{item}: hum {facts['offer_text']} pe le sakte hain, baaki terms wahi."
            if "competitor_text" in facts:
                t += f" Hamare paas ek aur quote hai: {facts['competitor_text']}."
        elif purpose == "accept":
            t = f"Theek hai, {facts['offer_text']} pe {item} confirm. PO bhej rahe hain."
            if facts.get("deliver_by_text"):
                t += f" Delivery {facts['deliver_by_text']} tak chahiye; kripya reply mein date confirm kijiye."
        elif purpose == "decline":
            t = f"Shukriya. Is baar hum aage nahi badh paayenge {item} ke liye."
        else:
            t = facts.get("text", "")
        return t, _claims(facts)


SYSTEM = (
    "You write one short WhatsApp message from a buyer (a small building contractor in Pune) to a "
    "supplier, in the supplier's language and register (Marathi, Hindi, Hinglish or English as "
    "given; Latin script for Hinglish). Polite, direct, no pressure tactics, no flattery.\n"
    "HARD RULES: use ONLY the numbers and dates in FACTS, verbatim; never compute or invent a "
    "number, price, quantity, date or competitor; mention a competing quote only if FACTS has "
    "competitor_text, and say it exactly as given. Reply with one JSON object and nothing else: "
    '{"text": "<message>", "claims": [{"text": "<words from the message>", "kind": '
    '"competing_price|own_offer|quantity|date|term|other", "value": <number or string>}]}. '
    "List every number/date/quantity/price in your message as a claim. A pack size that is part of the item name (e.g. '50 kg' in 'cement 50 kg bag') is not a quantity: do not list it as kind quantity."
)


class LLMDrafter:
    def __init__(self, backend):
        self.backend = backend
        self.tokens_in = self.tokens_out = 0

    def draft(self, purpose, lang, facts):
        user = f"PURPOSE: {purpose}\nLANGUAGE: {lang}\nFACTS:\n{json.dumps(facts, ensure_ascii=False)}"
        r = self.backend.complete(SYSTEM, [{"role": "user", "content": user}])
        self.tokens_in += r.tokens_in
        self.tokens_out += r.tokens_out
        m = re.search(r"\{.*\}", r.text, re.DOTALL)
        d = json.loads(m.group(0)) if m else {"text": r.text.strip(), "claims": []}
        known = {k: facts.get(v) for k, v in
                 (("own_offer", "offer_record"), ("competing_price", "competitor_record"))}
        claims = [Claim(c.get("text", ""), c.get("kind", "other"), c.get("value"),
                        known.get(c.get("kind"))) for c in d.get("claims", [])]
        return d["text"], claims


WORDING_SYSTEM = (
    "You write only the greeting and an optional closing line of a short WhatsApp message from a "
    "buyer (a small building contractor in Pune) to a supplier, in the supplier's language and "
    "register (Marathi, Hindi, Hinglish in Latin script, or English). Polite, direct, no "
    "pressure, no flattery. The prices and facts are added by other code: you must NOT write any "
    "digit, price, quantity, date, number word, or any claim about other suppliers. Reply with "
    'one JSON object only: {"greeting": "<a few words>", "closing": "<one short line or empty>"}.'
)


WORDING_SYSTEM_LIVE = (
    "You write only a greeting and an optional closing line for a short WhatsApp message from a "
    "buyer (a small building contractor in Pune) to a supplier, in the supplier's language and "
    "register (Marathi, Hindi, Hinglish in Latin script, or English). Polite, direct, no pressure, "
    "no flattery. Other code adds every price, quantity, date and item name after your greeting. "
    "So your text must contain NO digits at all, no number words (not 'one', 'two', 'ek', 'do', "
    "'sau', 'hazaar'), no item name, no price and no claim about other suppliers: only warm words. "
    'Reply with one JSON object only, for example {"greeting": "Namaste bhaiya,", '
    '"closing": "Dhanyavaad."} or {"greeting": "Hello,", "closing": ""}.'
)


def _wording(self, purpose: str, lang: str, facts: dict) -> tuple[str, str]:
    """Greeting and closing from the model. Gets no numbers to repeat: only the purpose."""
    if getattr(self, "live_wording", False):  # live: no item name (it has digits), stricter prompt
        user = (f"PURPOSE: {purpose}\nLANGUAGE: {lang}\n"
                f"FIX: {'no digits or number words, greeting words only' if facts.get('fix') else 'none'}")
        system = WORDING_SYSTEM_LIVE
    else:
        user = (f"PURPOSE: {purpose}\nLANGUAGE: {lang}\nITEM: {facts.get('item', '')}\n"
                f"FIX: {facts.get('fix') or 'none'}")
        system = WORDING_SYSTEM
    r = self.backend.complete(system, [{"role": "user", "content": user}])
    self.tokens_in += r.tokens_in
    self.tokens_out += r.tokens_out
    m = re.search(r"\{.*\}", r.text, re.DOTALL)
    d = json.loads(m.group(0)) if m else {}
    return str(d.get("greeting", "")), str(d.get("closing", ""))


LLMDrafter.wording = _wording  # type: ignore[attr-defined]


class HybridDrafter:
    """Routine messages (enquiry, questions, written requests) come from templates; only the
    messages that negotiate (counter, accept, decline) are worded by the model."""

    def __init__(self, llm: Drafter):
        self.llm = llm
        self.templated = 0
        self.speculative = False   # live: wording is fetched ahead, off the turn's critical path
        self.template_only = None  # live: a callable that is true while the guard is down: no model wording, templates only
        self._ahead: dict = {}     # (purpose, lang) -> Future of (greeting, closing)
        self._pool = None

    def prefetch(self, purpose: str, lang: str) -> None:
        """Start the model's greeting/closing for a message we are likely to send. The wording
        needs only the purpose and the language (no figures), so it can be had before the turn's
        reading and matching are finished."""
        if not (self.speculative and hasattr(self.llm, "wording")) or (purpose, lang) in self._ahead:
            return
        from concurrent.futures import ThreadPoolExecutor

        self._pool = self._pool or ThreadPoolExecutor(max_workers=4, thread_name_prefix="wording")
        self._ahead[(purpose, lang)] = self._pool.submit(self.llm.wording, purpose, lang, {})

    def _wording(self, purpose, lang, facts):
        fut = self._ahead.pop((purpose, lang), None) if facts.get("attempt", 1) == 1 else None
        if fut is not None:
            try:
                out = fut.result(timeout=30)
                self.prefetch(purpose, lang)  # the next message of this kind is fetched now
                return out
            except Exception:  # noqa: BLE001, S110  # a failed prefetch falls back to the direct call
                pass
        out = self.llm.wording(purpose, lang, facts)
        self.prefetch(purpose, lang)
        return out

    @property
    def tokens_in(self):
        return getattr(self.llm, "tokens_in", 0)

    @property
    def tokens_out(self):
        return getattr(self.llm, "tokens_out", 0)

    def draft(self, purpose, lang, facts):
        from molbhav.negotiate.templates import compose, has_number, render

        only = bool(self.template_only and self.template_only())
        if purpose in ("counter", "accept", "decline") and "item" in facts:
            greeting = closing = ""
            if not only and facts.get("attempt", 1) < 3 and hasattr(self.llm, "wording"):
                greeting, closing = self._wording(purpose, lang, facts)
                if has_number(greeting) or has_number(closing):
                    raise ValueError("model wording contains a digit or number word")
            from molbhav.negotiate.human import script_ok

            if not (script_ok(greeting, lang) and script_ok(closing, lang)):
                greeting = closing = ""  # one script per message: the model's words are dropped, the template's stand
            self.templated += 1
            return compose(purpose, lang, facts, greeting, closing)
        r = render(purpose, lang, facts)
        if r is not None:
            self.templated += 1
            return r
        if only:  # the guard is down: no free-form model text
            raise ValueError("guard down: template wording only")
        text, claims = self.llm.draft(purpose, lang, facts)
        if purpose == "accept" and facts.get("offer_value") is not None and not any(
                (c.kind if hasattr(c, "kind") else c.get("kind")) == "own_offer" for c in claims):
            if facts.get("offer_text") and facts["offer_text"] in text and "item" not in facts:
                claims = [*claims, Claim(facts["offer_text"], "own_offer", facts["offer_value"], facts.get("offer_record"))]
            else:  # the figure is not written as given: the template's own wording (which carries the claim) stands in
                from molbhav.negotiate.templates import compose

                self.templated += 1
                return compose("accept", lang, {"item": facts.get("item", ""), **facts}, "", "")
        return text, claims
