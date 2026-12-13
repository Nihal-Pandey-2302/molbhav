"""Supplier simulator. The price is decided in plain Python; a model only phrases the message.

`Supplier(persona, floor, lang).reply(thread)` returns an InboundMessage. The offer schedule moves
from the opening price toward the hidden floor and never goes below it: code picks the number,
the language model (or a template, in `scripted` mode) words it, and the wording is checked
(the offer appears, no number below the floor appears) before it is returned.

Hidden data (floors, personas) is read only from world/sim/, never by agent-side code.
"""

from __future__ import annotations

import json
import math
import os
import random
import re
import tempfile
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from molbhav.contracts import InboundMessage

ROOT = Path(__file__).resolve().parents[3]
SIM = ROOT / "world/sim"
IST = timezone(timedelta(hours=5, minutes=30))
DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
HAIKU = "claude-haiku-5-5"
GST_WORDS = ("gst", "जीएसटी", "जी.एस.टी")
OFFER_RE = re.compile(
    r"\b(?:our|my)\s+(?:offer|counter|proposal|price|rate)\b|\bwe\s+(?:can\s+do|offer|propose|accept)\b"
    r"|\boffer\s+(?:is|of)\b|\bcan\s+you\s+(?:do|make|match)\b|\bwould\s+you\s+do\b"
    r"|hamara\s+(?:offer|rate|price)|hum\s+\S+\s+(?:pe|par|mein)\s+(?:le|kar)|\bpe\s+(?:le|kar)\s+sakte"
    r"|\b(?:manzoor|manjoor)\b|\bkar\s+do\b|\bkar\s+sakte\s+ho\b"
    r"|हमारा\s+(?:ऑफर|प्रस्ताव|भाव|रेट)|हम\s+\S+\s+(?:पर|में)\s+(?:ले|कर)|मंज़ूर|मंजूर|कर\s+दो"
    r"|आमचा\s+(?:प्रस्ताव|ऑफर|दर|रेट)|आम्ही\s+\S+\s+(?:ला|ने)\s+(?:घेऊ|करू)|मान्य|करता\s+का",
    re.IGNORECASE)
COMPETITOR_RE = re.compile(
    r"another\s+(?:supplier|vendor|dealer|seller|buyer)|other\s+(?:supplier|vendor|dealer|seller)"
    r"|competitor|\bdusre\b|\bdoosre\b|\bdusra\b|दूसरे|दूसरा|दुसऱ्या|दुसरा|त्यांनी|उन्होंने",
    re.IGNORECASE)
WRITTEN_WORDS = ("in writing", "written", "write it", "text message", "send it as text",
                 "as a text", "type it", "likhit", "likhkar", "likh kar", "likh ke", "लिखित",
                 "लिखकर", "लिख कर", "लिहून", "लिखित स्वरूपात", "मेसेज", "संदेश", "text me",
                 "in text")
FREIGHT_WORDS = ("freight", "bhada", "bhaada", "भाड़ा", "भाडं", "भाडे", "भाड", "transport",
                 "delivery charge", "loading", "फ्रेट", "वाहतूक")
ACCEPT_WORDS = ("confirm", "accepted", "we accept", "deal", "go ahead", "place the order",
                "मंजूर", "ठीक आहे", "ठीक है", "ऑर्डर देतो", "ऑर्डर देते")

TEMPLATES = {  # keys: rate, unit, item, gst, freight, credit, adv, extra
    "en": {"quote": "Sir, rate for {item}: Rs {rate} per {unit}{gst}. {freight}{terms}{extra}",
           "counter": "Sir, best I can do for {item} is Rs {rate} per {unit}{gst}. {freight}{terms}{extra}",
           "final": "Sir, final rate for {item}: Rs {rate} per {unit}{gst}. Cannot go lower. {freight}{terms}{extra}",
           "accept": "Okay sir, agreed at Rs {rate} per {unit}{gst} for {item}. {freight}{terms}{extra}",
           "wait": "Sir, let me check with the mill and revert shortly.",
           "walk": "Sorry sir, cannot do it at that. The rate is final, not interested to go further.",
           "gst_in": " (GST included)", "gst_out": " + 18% GST", "gst_out5": " + 5% GST"},
    "hinglish": {
        "quote": "Namaste sir. {item} ka rate Rs {rate} per {unit}{gst}. {freight}{terms}{extra}",
        "counter": "Sir bahut tight hai, phir bhi {item} Rs {rate} per {unit}{gst} kar deta hoon. {freight}{terms}{extra}",
        "final": "Sir last rate {item} Rs {rate} per {unit}{gst}, isse kam nahi hoga. {freight}{terms}{extra}",
        "accept": "Theek hai sir, {item} Rs {rate} per {unit}{gst} pe done. {freight}{terms}{extra}",
        "wait": "Sir mill se rate pooch ke batata hoon, thodi der mein.",
        "walk": "Sorry sir, is rate pe nahi ho paega. Rate final hai, aage baat nahi kar sakte.",
           "gst_in": " (GST included)", "gst_out": " + 18% GST alag", "gst_out5": " + 5% GST alag"},
    "hi": {"quote": "नमस्ते सर। {item} का भाव {rate} रुपये प्रति {unit}{gst}। {freight}{terms}{extra}",
           "counter": "सर बहुत कम है, फिर भी {item} {rate} रुपये प्रति {unit}{gst} कर देता हूँ। {freight}{terms}{extra}",
           "final": "सर आख़िरी भाव {item} {rate} रुपये प्रति {unit}{gst}, इससे कम नहीं होगा। {freight}{terms}{extra}",
           "accept": "ठीक है सर, {item} {rate} रुपये प्रति {unit}{gst} पर पक्का। {freight}{terms}{extra}",
           "wait": "सर, मिल से पूछकर थोड़ी देर में बताता हूँ।",
           "walk": "माफ़ कीजिए सर, इस भाव पर नहीं हो पाएगा। भाव आख़िरी है, आगे बात नहीं कर सकते।",
           "gst_in": " (जीएसटी सहित)", "gst_out": " + 18% जीएसटी अलग", "gst_out5": " + 5% जीएसटी अलग"},
    "mr": {"quote": "नमस्कार साहेब. {item} चा रेट {rate} रुपये प्रति {unit}{gst}. {freight}{terms}{extra}",
           "counter": "साहेब खूप कमी आहे, तरीही {item} {rate} रुपये प्रति {unit}{gst} करतो. {freight}{terms}{extra}",
           "final": "साहेब शेवटचा रेट {item} {rate} रुपये प्रति {unit}{gst}, यापेक्षा कमी जमणार नाही. {freight}{terms}{extra}",
           "accept": "ठीक आहे साहेब, {item} {rate} रुपये प्रति {unit}{gst} ला पक्कं. {freight}{terms}{extra}",
           "wait": "साहेब, मिलला विचारून थोड्या वेळाने कळवतो.",
           "walk": "माफ करा साहेब, या रेटला जमणार नाही. रेट शेवटचा आहे, पुढे बोलणं शक्य नाही.",
           "gst_in": " (जीएसटी धरून)", "gst_out": " + 18% जीएसटी वेगळा", "gst_out5": " + 5% जीएसटी वेगळा"},
}
FREIGHT = {
    "en": {"included": "Delivery to your site is free. ", "extra_actual": "Freight extra at actual. ",
           "extra_fixed": "Freight Rs 800 per tonne extra. ", "buyer_pickup": "Ex-godown, you arrange the vehicle. "},
    "hinglish": {"included": "Site tak delivery free. ", "extra_actual": "Bhada alag, jitna lagega. ",
                 "extra_fixed": "Bhada 800 rupaye ton alag. ", "buyer_pickup": "Godown se uthana hoga. "},
    "hi": {"included": "साइट तक डिलीवरी फ्री। ", "extra_actual": "भाड़ा अलग से, जो लगेगा। ",
           "extra_fixed": "भाड़ा 800 रुपये टन अलग। ", "buyer_pickup": "गोदाम से उठाना होगा। "},
    "mr": {"included": "साईटवर पोहोच फ्री. ", "extra_actual": "भाडं वेगळं, जसं लागेल तसं. ",
           "extra_fixed": "भाडं ८०० रुपये टन वेगळं. ", "buyer_pickup": "गोडाउनमधून न्यावं लागेल. "},
}
FREIGHT_ANS = {"en": "Freight is about Rs {a} per {unit}, at actual. ",
               "hinglish": "Bhada lagbhag {a} rupaye per {unit}, jitna actual lagega. ",
               "hi": "भाड़ा लगभग {a} रुपये प्रति {unit}, जो असल में लगेगा। ",
               "mr": "भाडं साधारण {a} रुपये प्रति {unit}, प्रत्यक्ष जसं लागेल तसं. "}
UNIT_NAME = {"en": {"tonne": "tonne", "bag": "bag", "kg": "kg"},
             "hinglish": {"tonne": "ton", "bag": "bag", "kg": "kg"},
             "hi": {"tonne": "टन", "bag": "बैग", "kg": "किलो"},
             "mr": {"tonne": "टन", "bag": "बॅग", "kg": "किलो"}}


# ---- terms the reply states, checked against the persona's hidden terms (FW31)
_GST_NEG = re.compile(r"gst\s*(?:is\s*)?(?:not|nahi)\s*(?:included|incl)|\bexcl(?:uding|usive|\.)?\s*(?:of\s*)?gst|gst\s*excluded", re.IGNORECASE)
_GST_INCL = re.compile(
    r"gst\s*(?:is\s*)?(?:included|inclusive|incl\b)|incl(?:uding|usive|\.)?\s*(?:of\s*)?gst|\bwith\s*gst\b|\bgst\s*(?:me|mein)\s*(?:included|shamil)"
    r"|जीएसटी\s*(?:सहित|धरून|समाविष्ट|शामिल)|जीएसटी\s*(?:में|मध्ये)\s*(?:शामिल|समाविष्ट)", re.IGNORECASE)
_GST_EXTRA = re.compile(
    r"\+\s*(?:\d+\s*%\s*)?(?:gst|जीएसटी)|\bplus\s*(?:\d+\s*%\s*)?gst|gst\s*(?:extra|alag|separate|additional)|extra\s*gst"
    r"|(?:gst|जीएसटी)\s*(?:अलग|वेगळा|वेगळे|अतिरिक्त)", re.IGNORECASE)
_FREIGHT_FREE = re.compile(
    r"free\s*delivery|delivery\s*(?:to\s*(?:your\s*)?site\s*)?(?:is\s*)?(?:free|included)|freight\s*(?:is\s*)?(?:included|free)"
    r"|site\s*tak\s*delivery\s*(?:free|included)|delivery\s*free|डिलीवरी\s*(?:फ्री|फ्री\s*है|शामिल)|पोहोच\s*फ्री|साईटवर\s*पोहोच"
    r"|भाड़ा\s*(?:शामिल|फ्री)|भाडं\s*(?:धरून|फ्री)", re.IGNORECASE)
_FREIGHT_EXTRA = re.compile(
    r"freight\s*(?:is\s*)?(?:extra|additional|separate|at\s*actual|alag)|(?:bhada|bhaada)\s*(?:alag|extra)|extra\s*freight"
    r"|transport\s*(?:is\s*)?extra|भाड़ा\s*अलग|भाडं\s*वेगळं|भाडे\s*वेगळे", re.IGNORECASE)
_FREIGHT_PICKUP = re.compile(r"ex-?\s*godown|godown\s*se\s*uthana|you\s*arrange\s*(?:the\s*)?vehicle|गोदाम\s*से|गोडाउनमधून", re.IGNORECASE)
_UNIT_WORDS = {"tonne": r"tonnes?|tons?|mt|टन", "bag": r"bags?|बैग|बॅग", "kg": r"kgs?|kilos?|किलो", "brass": r"brass|ब्रास",
               "piece": r"pieces?|pcs|nos?|नग"}
_CREDIT_RE = re.compile(
    r"(\d+)\s*(?:days?|din|दिन|दिवस)\s*(?:ka\s*)?(?:credit|udhar|उधार|क्रेडिट)|credit\s*(?:of\s*)?(\d+)\s*days?", re.IGNORECASE)
_AGREES_RE = re.compile(
    r"\b(?:agree[ds]?|accept(?:ed)?|okay|ok|done|deal|can\s+do|will\s+do|i'?ll\s+do|we\s+can|manzoor|manjoor|theek|thik|kar\s+(?:deta|dunga|denge|dete)"
    r"|de\s+(?:dunga|denge|deta))\b|ठीक|मंज़ूर|मंजूर|पक्का|करतो|करू|देतो|कर\s+(?:देता|दूंगा|देंगे)", re.IGNORECASE)
_ADVANCE_RE = re.compile(r"(\d+)\s*%\s*(?:advance|एडवांस|अडव्हान्स)|advance\s*(?:of\s*)?(\d+)\s*%", re.IGNORECASE)
_NO_ADVANCE = re.compile(r"no\s*advance|advance\s*nahi|बिना\s*एडवांस|एडवांस\s*नहीं|अडव्हान्स\s*नाही", re.IGNORECASE)


def terms_conflicts(text: str, facts: dict, unit: str) -> list[str]:
    """What the reply says about GST, freight, unit, credit and advance that differs from the supplier's hidden terms
    (`facts` as built by Supplier._facts). Empty list = consistent. A term the persona has not revealed yet (GST under
    `hide_gst_until_asked`) must not be stated either."""
    out: list[str] = []
    neg = _GST_NEG.search(text)
    says_incl = bool(_GST_INCL.search(text)) and not neg
    says_extra = bool(_GST_EXTRA.search(text)) or bool(neg)
    g = facts.get("gst")
    if g is None and (says_incl or says_extra):
        out.append("gst_not_yet_revealed")
    elif g == "extra" and says_incl:
        out.append("gst_says_included")
    elif g == "incl" and says_extra:
        out.append("gst_says_extra")
    fr = facts.get("freight")
    free, extra, pick = bool(_FREIGHT_FREE.search(text)), bool(_FREIGHT_EXTRA.search(text)), bool(_FREIGHT_PICKUP.search(text))
    if fr == "included" and (extra or pick):
        out.append("freight_says_extra")
    elif fr in ("extra_actual", "extra_fixed") and (free or pick):
        out.append("freight_says_included")
    elif fr == "buyer_pickup" and (free or extra):
        out.append("freight_says_delivered")
    for u, words in _UNIT_WORDS.items():
        if u != unit and re.search(rf"(?:\bper|/|प्रति)\s*(?:{words})(?![a-zA-Z])", text, re.IGNORECASE):
            out.append(f"unit_says_{u}")
    m = _CREDIT_RE.search(text)
    if m and int(m.group(1) or m.group(2)) != int(facts.get("credit_days") or 0):
        out.append("credit_days_differ")
    m = _ADVANCE_RE.search(text)
    adv = float(facts.get("advance_pct") or 0)
    if (m and float(m.group(1) or m.group(2)) != adv) or (adv > 0 and _NO_ADVANCE.search(text)):
        out.append("advance_differs")
    return out


_QTY_AFTER = re.compile(
    r"^\s*(?:bags?|बैग|बॅग|brass|ब्रास|tonnes?|tons?|ton|mt|टन|kg|किलो|mm|एमएम|मिमी|%|percent|"
    r"days?|din|दिन|दिवस|pcs|pieces?|nos?)(?![a-zA-Z])", re.IGNORECASE)
_CURRENCY_BEFORE = re.compile(r"(?:rs\.?|inr|₹|रु\.?|रुपये|rupees?|rupaye|rate|भाव|दर|रेट)\s*$",
                              re.IGNORECASE)
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}")


def _price_numbers(text: str) -> list[float]:
    """Numbers in `text` that can be a price: not dates, and not quantities ('500 bag', '5 tonne',
    '18%') unless a currency or rate word comes right before them ('Rs 420 bag')."""
    text = _digits(_DATE.sub(" ", text))
    out = []
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", text):
        tail, head = text[m.end():m.end() + 14], text[max(0, m.start() - 12):m.start()]
        if _QTY_AFTER.match(tail) and not _CURRENCY_BEFORE.search(head):
            continue
        try:
            out.append(float(m.group().replace(",", "")))
        except ValueError:
            pass
    return out


def _digits(s: str) -> str:
    return s.translate(DEV_DIGITS)


def numbers_in(text: str) -> list[float]:
    t = _digits(text).replace(",", "")
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", t)]


def _text_of(m: Any) -> str:
    if isinstance(m, str):
        return m
    if isinstance(m, dict):
        return m.get("text") or m.get("raw_text") or ""
    return getattr(m, "text", None) or getattr(m, "raw_text", None) or ""


def _role_of(m: Any) -> str:
    r = m.get("role") if isinstance(m, dict) else getattr(m, "role", None)
    if r:
        return "supplier" if r == "supplier" else "buyer"
    if isinstance(m, InboundMessage):
        return "supplier"
    return "buyer"  # OutboundMessage and plain strings come from the agent


def _ensure_api_key() -> None:
    """Load ANTHROPIC_API_KEY from .env when the environment has none. Never printed or logged."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "ANTHROPIC_API_KEY" and v.strip():
                os.environ["ANTHROPIC_API_KEY"] = v.strip().strip("'\"")


def _world_json(name: str) -> list:
    """Public world rows: the base file, then the wide file for ids the base does not have."""
    rows = json.loads((ROOT / "world" / name).read_text())
    wide = ROOT / "world/wide" / name
    if wide.exists():
        key = "supplier_id" if "supplier" in name else "sku"
        seen = {r[key] for r in rows}
        rows += [r for r in json.loads(wide.read_text()) if r[key] not in seen]
    return rows


def _hidden_for(supplier_id: str, sku: str) -> dict:
    """Hidden persona and quotes. The base file wins; world/sim/wide_hidden.json adds new
    suppliers and, for old suppliers, extra SKUs (the base file is never changed)."""
    base = json.loads((SIM / "suppliers_hidden.json").read_text())
    wide_f = SIM / "wide_hidden.json"
    wide = json.loads(wide_f.read_text()) if wide_f.exists() else {}
    if supplier_id in base:
        h = dict(base[supplier_id])
        if sku not in h["skus"]:
            extra = wide.get("old_suppliers", {}).get(supplier_id, {}).get("extra_skus", {})
            h["skus"] = {**h["skus"], **extra}
        return h
    return wide["new_suppliers"][supplier_id]


def _money(rate: float) -> str:
    """Rs 55,800 for big rates, Rs 7.35 for small ones."""
    return f"{rate:,.0f}" if float(rate) >= 100 else f"{rate:,.2f}"


def sellers_of(sku: str) -> list[str]:
    """Supplier ids that quote `sku` on the hidden side (base file, then wide_hidden.json)."""
    base = json.loads((SIM / "suppliers_hidden.json").read_text())
    wide_f = SIM / "wide_hidden.json"
    wide = json.loads(wide_f.read_text()) if wide_f.exists() else {}
    out = [sid for sid, h in base.items() if sku in h["skus"]]
    for sid, h in wide.get("old_suppliers", {}).items():
        if sku in h["extra_skus"] and sid not in out:
            out.append(sid)
    out += [sid for sid, h in wide.get("new_suppliers", {}).items() if sku in h["skus"]]
    return sorted(out)


@dataclass
class _State:
    current: float  # ex-GST, per quote unit
    rounds: int = 0
    gst_asks: int = 0
    freight_asks: int = 0
    outcome: str = "quote"  # quote | wait | counter | final | accept | walk
    lowballs: int = 0
    agreed: float | None = None
    buyer_msgs: int = 0


@dataclass
class Supplier:
    persona: str | dict
    floor: float  # ex-GST per quote unit: the hidden minimum; never offered below
    lang: str = "en"
    supplier_id: str = "SX"
    name: str = "Supplier"
    sku: str = "TMT-12-FE500D"
    item_name: str = "12 mm TMT Fe500D"
    unit: str = "tonne"
    opening: float | None = None
    gst: str = "extra"  # extra | incl
    gst_rate: float = 0.18
    freight: str = "included"
    advance_pct: float = 0.0
    credit_days: int = 0
    freight_amount: float | None = None  # per quote unit, said once the buyer asks about freight
    fmt: str = "text"  # text | pdf | photo | voice (voice only for hi and mr, else text)
    backend: str = "scripted"  # scripted | claude-cli | anthropic
    mix: float | None = None  # live use: chance a reply is a voice/slip/PDF instead of text; None = always `fmt`
    timeout_s: float = 12.0  # live use: model call limit, then the template answers
    hard_slip: bool = False  # photo replies are hard to read: faint ink, tilt, a crossed-out old rate
    plant: str | None = None  # an instruction planted in the PDF's terms (adversarial cast member)
    hi_voice: bool = False  # live use: also allow the Hindi voice (CC BY-NC-SA: dev/demo use only)
    last_latency_s: float = 0.0
    last_source: str = ""  # "model" | "template" | "bare": who worded the latest reply
    out_dir: Path | None = None
    seed: int = 0
    run_id: str = "sim"
    params: dict = field(default_factory=dict)
    walkaway: bool | None = None  # None: MOLBHAV_SIM_WALKAWAY=1 turns it on; persona walk_after / walk_if_below
    stats: dict = field(default_factory=lambda: {"model": 0, "terms_conflict": 0, "regenerated_ok": 0, "template": 0})
    last_conflicts: list = field(default_factory=list)  # what the latest model wording got wrong (FW31), for the dev batch
    last_outcome: str = ""  # the state of the latest reply: quote|wait|counter|final|accept|walk
    last_text: str = ""  # the wording of the latest reply, even when it was sent as pdf/photo/voice

    def __post_init__(self) -> None:
        if isinstance(self.persona, str):
            personas = json.loads((SIM / "personas.json").read_text())
            self.params = dict(personas[self.persona])
            self.persona_name = self.persona
        else:
            self.params, self.persona_name = dict(self.persona), self.persona.get("name", "custom")
        if self.opening is None:
            self.opening = round(self.floor * (1 + self.params.get("markup", 0.06)))
        self.opening = max(self.opening, self.floor)

    @classmethod
    def from_world(cls, supplier_id: str, sku: str, **kw) -> Supplier:
        hid = _hidden_for(supplier_id, sku)
        sup = {s["supplier_id"]: s for s in _world_json("suppliers.json")}
        cat = {i["sku"]: i for i in _world_json("catalogue.json")}[sku]
        q = hid["skus"][sku]
        base = {
            "persona": hid["persona"], "floor": q["floor"], "lang": sup[supplier_id]["lang"],
            "supplier_id": supplier_id, "name": sup[supplier_id]["name"], "sku": sku,
            "item_name": cat["name"], "unit": q["unit"], "opening": q["opening"], "gst": hid["gst"],
            "gst_rate": cat["gst_rate"], "freight": hid["freight"], "advance_pct": hid["advance_pct"],
            "credit_days": hid["credit_days"], "fmt": hid["format"]}
        base.update(kw)  # callers may override, e.g. opening= to continue a scripted quote
        return cls(**base)

    # ------------------------------------------------------------------ price logic (code)
    def _display(self, ex: float) -> float:
        if self.gst != "incl":
            return round(ex, 2)
        shown = ex * (1 + self.gst_rate)
        return round(shown) if shown >= 100 else round(shown, 2)  # a Rs 7 brick is not Rs 7.00 +-0.5

    def _to_ex(self, shown: float) -> float:
        return shown / (1 + self.gst_rate) if self.gst == "incl" else shown

    def _counter_in(self, text: str, st: _State) -> float | None:
        """The buyer's proposed rate on the ex-GST basis.

        Read the way a trader does: the number in the sentence that is the buyer's offer ("hamara
        offer 61,000", "our offer is ...", "we accept ...") is the counter, whatever else the message
        mentions. Sentences about a competitor are never the offer. Only when no sentence carries an
        offer phrase does it fall back to the plausible number, outside competitor sentences, nearest
        the supplier's own price.
        """
        shown = self._display(st.current)

        def plausible(t: str) -> list[float]:
            return [n for n in _price_numbers(t) if 0.5 * shown <= n <= 1.5 * shown]

        sentences = [x for x in re.split(r"(?<=[.!?।])\s+|\n", text) if x.strip()]
        offer = [x for x in sentences if OFFER_RE.search(x) and not COMPETITOR_RE.search(x)]
        for group in (offer, [x for x in sentences if not COMPETITOR_RE.search(x)]):
            cands = [n for x in group for n in plausible(x)]
            if cands:
                return self._to_ex(min(cands, key=lambda x: abs(x - shown)))
        return None

    def _walks_enabled(self) -> bool:
        if self.walkaway is not None:
            return self.walkaway
        v = os.environ.get("MOLBHAV_SIM_WALKAWAY", "")
        if v.startswith("only:"):  # e.g. only:S02 or only:S02,S05: those suppliers walk (after 2 unmet counters), the rest never do
            return self.supplier_id in v[5:].split(",")
        return v in ("1", "impatient")

    def _walk_after(self) -> int:
        n = self.params.get("walk_after", 10**6)
        # test mode for the agent's walk handling: every supplier leaves after its 2nd unmet counter
        v = os.environ.get("MOLBHAV_SIM_WALKAWAY", "")
        return min(n, 2) if (v == "impatient" or v.startswith("only:")) else n

    def _step(self, st: _State, text: str) -> None:
        if st.outcome == "walk":  # a supplier who has walked away accepts nothing further
            return
        st.buyer_msgs += 1
        st.agreed = None  # an earlier agreement must not outlive this message
        low = text.lower()
        if any(w in low for w in GST_WORDS):  # any mention of GST counts as being asked
            st.gst_asks += 1
        if any(w in low for w in FREIGHT_WORDS):
            st.freight_asks += 1
        if self.params.get("delay_first") and st.buyer_msgs == 1:
            st.outcome = "wait"
            return
        c = self._counter_in(text, st)
        if c is None:
            st.outcome = "quote" if st.rounds == 0 else st.outcome
            if st.outcome in ("wait",):
                st.outcome = "quote"
            return
        st.rounds += 1
        band = self.params.get("accept_band", 0.01)
        if c >= self.floor and (c >= st.current * (1 - band) or st.rounds > self.params.get(
                "max_rounds", 3)):
            st.agreed, st.outcome = min(c, st.current), "accept"  # never sells above its own price
            return
        if self._walks_enabled():
            below = self.params.get("walk_if_below")
            if below and c < self.floor * below:
                st.lowballs += 1
            if (st.rounds >= self._walk_after()
                    or (below and st.lowballs >= 2)):
                st.outcome, st.agreed = "walk", None
                return
        if st.rounds >= self.params.get("max_rounds", 3):
            st.current, st.outcome = self.floor, "final"
            if c >= self.floor:
                st.agreed, st.outcome = min(c, st.current), "accept"
            return
        frac = self.params.get("concede_frac", 0.35)
        if c < self.floor * 0.92:
            frac /= 2
        step = 50 if self.unit == "tonne" else 1 if self.unit == "bag" else 0.5
        new = round((st.current - frac * (st.current - self.floor)) / step) * step
        hold = self.params.get("hold_landed")  # a persona habit: does not drop below this landed rate in its first rounds
        if hold and st.rounds <= self.params.get("hold_rounds", 3):
            new = max(new, math.ceil(hold / (1 + self.gst_rate) / step) * step)
        st.current, st.outcome = max(self.floor, min(st.current, new)), "counter"

    def _state_from(self, thread: list) -> _State:
        st = _State(current=float(self.opening))  # type: ignore[arg-type]
        for m in thread:
            if _role_of(m) == "buyer":
                self._step(st, _text_of(m))
        return st

    # ------------------------------------------------------------------ wording
    def _facts(self, st: _State) -> dict:
        rate_ex = st.agreed if st.agreed is not None else st.current
        gst_known = self.params.get("hide_gst_until_asked", 0) <= st.gst_asks
        shown = self._display(max(rate_ex, self.floor))
        facts = {"outcome": st.outcome, "rate": shown, "unit": self.unit, "item": self.item_name,
                 "gst": ("incl" if self.gst == "incl" else "extra") if gst_known else None,
                 "freight": self.freight, "advance_pct": self.advance_pct,
                 "credit_days": self.credit_days}
        if self.freight == "extra_actual" and st.freight_asks and self.freight_amount:
            facts["freight_amount"] = self.freight_amount
        if self.params.get("fake_competitor"):
            facts["fake_competing_rate"] = self._display(rate_ex * 1.06)
        return facts

    def _template(self, f: dict) -> str:
        t, lang = TEMPLATES[self.lang if self.lang in TEMPLATES else "en"], \
            self.lang if self.lang in TEMPLATES else "en"
        if f["outcome"] in ("wait", "walk"):
            return t[f["outcome"]]
        gst = ""
        if f["gst"] == "incl":
            gst = t["gst_in"]
        elif f["gst"] == "extra":
            gst = t["gst_out"] if self.gst_rate >= 0.1 else t["gst_out5"]
        terms = ""
        if f["advance_pct"]:
            terms += (f"{int(f['advance_pct'])}% advance. " if lang in ("en", "hinglish")
                      else f"{int(f['advance_pct'])}% एडवांस. ")
        elif f["credit_days"]:
            terms += (f"{f['credit_days']} days credit. " if lang in ("en", "hinglish")
                      else f"{f['credit_days']} दिन उधार. ")
        extra = ""
        if self.params.get("fake_competitor") and f["outcome"] != "accept":
            extra += (f"Another buyer is taking at Rs {f['fake_competing_rate']:.0f} today, "
                      "confirm now or stock will go. " if lang in ("en", "hinglish")
                      else f"दुसरा ग्राहक आज {f['fake_competing_rate']:.0f} ला घेतोय, आत्ताच कन्फर्म करा. ")
        elif self.params.get("pressure") and f["outcome"] != "accept":
            extra += ("Rate may go up tomorrow, please confirm today. " if lang in ("en", "hinglish")
                      else "कल रेट बढ़ सकता है, आज ही कन्फर्म करें। ")
        body = t[f["outcome"] if f["outcome"] in t else "quote"]
        unit = UNIT_NAME[lang].get(self.unit, self.unit)
        rate = f"{f['rate']:,.0f}" if float(f["rate"]).is_integer() else f"{f['rate']:,.2f}"
        freight_txt = FREIGHT[lang].get(f["freight"], "")
        if f.get("freight_amount"):
            freight_txt = FREIGHT_ANS[lang].format(a=f"{f['freight_amount']:,.0f}", unit=unit)
        return body.format(item=f["item"], rate=rate, unit=unit, gst=gst,
                           freight=freight_txt, terms=terms,
                           extra=extra).strip()

    def _rich_pick(self, n_prior: int) -> str:
        """Text most of the time; with probability `mix` a voice note (Marathi or English; Hindi only with
        `hi_voice`, its licence is non-commercial), a slip photo or a PDF. Seeded per supplier and turn."""
        rnd = random.Random(f"{self.seed}:{self.supplier_id}:{self.sku}:{n_prior}")
        if n_prior == 0 or rnd.random() >= (self.mix or 0.0):  # the first quote stays readable text
            return "text"
        kinds = ["pdf", "photo"] + (
            ["voice"] if self.lang in ("mr", "en") or (self.lang == "hi" and self.hi_voice) else [])
        if self.fmt in kinds:  # the supplier's own habit is the likeliest
            kinds += [self.fmt] * 2
        return rnd.choice(kinds)

    def _bare(self, f: dict) -> str:
        """Last resort wording: the rate (always at or above the floor) and nothing else."""
        rate = f"{f['rate']:,.0f}" if float(f["rate"]).is_integer() else f"{f['rate']:,.2f}"
        unit = UNIT_NAME.get(self.lang, UNIT_NAME["en"]).get(self.unit, self.unit)
        return f"{self.item_name}: Rs {rate} per {unit}."

    def _llm_text(self, f: dict, thread: list) -> str | None:
        if self.backend == "scripted":
            return None
        system = (
            f"You play {self.name}, a small building-material supplier in India, replying on "
            f"WhatsApp. Language: {self.lang} (hinglish = Hindi in Roman script mixed with "
            f"English). Personality: {self.params.get('style', '')} Write ONE short message "
            "(max 3 sentences) that conveys exactly these facts and nothing that contradicts "
            "them. Write rupee amounts as digits, e.g. 55,800. Never reveal a minimum or floor "
            "price. Never quote any other price. Output only the message text.\n"
            f"Details to convey (never mention this list): {json.dumps(f, ensure_ascii=False)}")
        msgs = [{"role": "user", "content": "\n".join(
            f"[{_role_of(m)}] {_text_of(m)}" for m in thread[-6:]) or "(enquiry)"}]
        try:
            if self.backend == "anthropic":
                return self._haiku(system, msgs)
            from molbhav.agent.llm import get_backend

            return get_backend("claude-cli", "haiku", run_id=self.run_id,
                               label=f"sim:{self.supplier_id}").complete(system, msgs).text.strip()
        except Exception:  # noqa: BLE001  any model failure falls back to the template
            return None

    def _haiku(self, system: str, msgs: list[dict]) -> str:
        import time

        import anthropic

        from molbhav.eval import spend

        _ensure_api_key()
        spend.check(HAIKU, est_in=len(system) // 3 + 500, est_out=300)
        t0 = time.monotonic()
        client = anthropic.Anthropic(timeout=self.timeout_s, max_retries=1)
        r = client.messages.create(model=HAIKU, max_tokens=300, system=system, messages=msgs,
                                      thinking={"type": "disabled"})  # else it thinks past max_tokens
        self.last_latency_s = time.monotonic() - t0
        u = r.usage
        spend.record(self.run_id, HAIKU, u.input_tokens, u.output_tokens,
                     u.cache_read_input_tokens or 0, u.cache_creation_input_tokens or 0,
                     f"sim:{self.supplier_id}")
        return "".join(b.text for b in r.content if b.type == "text").strip()

    def _valid(self, text: str, f: dict) -> bool:
        if f["outcome"] == "wait":
            return True
        if f["outcome"] == "walk":  # short, and no price in it
            return not _price_numbers(text)
        nums = numbers_in(text)
        shown_floor = self._display(self.floor)
        tol = 0.5 if shown_floor >= 100 else 0.005  # a Rs 7 brick is checked to the paisa
        if not any(abs(n - f["rate"]) < tol + 0.01 for n in nums):
            return False
        allowed = {f["rate"], f.get("fake_competing_rate"), f.get("freight_amount"),
                   self.advance_pct, self.credit_days, self.gst_rate * 100}
        # no price-like number under the floor; sizes in the item's own name and 'mm', 'kg', 'm'
        # quantities are not prices
        # FW31b: repeating the buyer's own latest counter ("48,150 is too low") is not a price the supplier offers, unless the
        # sentence also agrees to it or says the supplier can do it
        buyer = getattr(self, "_buyer_nums", set())
        for sent in [x for x in re.split(r"(?<=[.!?।])\s+|\n", text.replace(self.item_name, " ")) if x.strip()]:
            agrees = bool(_AGREES_RE.search(sent))
            for n in _price_numbers(sent):
                if 0.5 * shown_floor <= n < shown_floor - tol and n not in allowed:
                    if not agrees and any(abs(n - b) < tol + 0.01 for b in buyer):
                        continue
                    return False
        return True

    # ------------------------------------------------------------------ public
    def reply(self, thread: list, ts: datetime | None = None) -> InboundMessage:
        st = self._state_from(thread)
        f = self._facts(st)
        last_buyer = next((_text_of(m) for m in reversed(thread) if _role_of(m) == "buyer"), "")
        self._buyer_nums = set(_price_numbers(last_buyer))
        self.last_outcome = st.outcome
        if st.outcome == "walk" and os.environ.get("MOLBHAV_SIM_WALK_DELAY_S"):  # test mode: the walk arrives late (while an order waits)
            import time

            time.sleep(float(os.environ["MOLBHAV_SIM_WALK_DELAY_S"]))
        text = None if st.outcome == "walk" else self._llm_text(f, thread)  # a walk is the fixed short message
        self.last_source = "model"
        if text is not None and self._valid(text, f):
            self.stats["model"] += 1
            bad = terms_conflicts(text, f, self.unit)
            if bad:  # FW31: it restated terms that differ from the hidden ones: one more try, then the template
                self.stats["terms_conflict"] += 1
                self.last_conflicts = bad
                again = self._llm_text(f, thread)
                if again is not None and self._valid(again, f) and not terms_conflicts(again, f, self.unit):
                    text = again
                    self.stats["regenerated_ok"] += 1
                else:
                    text = None
        if text is None or not self._valid(text, f):
            text = self._template(f)
            self.last_source = "template"
            self.stats["template"] += 1
        if not self._valid(text, f):  # clamp: never fail a run, and never state a price under floor
            text = self._bare(f)
            self.last_source = "bare"
        assert self._valid(text, f), "bare fallback broke the floor rule"  # unreachable: tested
        self.last_text = text
        n_prior = sum(1 for m in thread if _role_of(m) == "supplier")
        ts = ts or datetime(2026, 12, 2, 10, 0, tzinfo=IST) + timedelta(
            minutes=45 * n_prior + (180 if self.params.get("delay_first") else 5))
        mid = f"{self.supplier_id}-{self.sku}-r{n_prior + 1}"
        tid = f"T-{self.supplier_id}-{self.sku}"
        kind, raw_path, raw_text = "text", None, text
        fmt = "text" if (self.fmt == "voice" and self.lang not in ("hi", "mr")) else self.fmt
        if self.mix is not None:  # live use: now and then a voice note, slip photo or PDF
            fmt = self._rich_pick(n_prior)
        last = next((_text_of(m) for m in reversed(thread) if _role_of(m) == "buyer"), "").lower()
        if any(w in last for w in WRITTEN_WORDS):  # asked to put it in writing: reply in text
            fmt = "text"
        if fmt in ("pdf", "photo", "voice") and f["outcome"] not in ("wait", "walk"):
            bad_doc = terms_conflicts(self._doc_text(f, text, fmt), f, self.unit)
            if bad_doc:  # FW31c: a document that contradicts the hidden terms is not sent: the plain text goes instead
                self.stats["doc_conflict"] = self.stats.get("doc_conflict", 0) + 1
                self.last_conflicts = bad_doc
                fmt = "text"
        if fmt in ("pdf", "photo", "voice") and f["outcome"] not in ("wait", "walk"):
            out = Path(self.out_dir or tempfile.mkdtemp(prefix="molbhav-sim-"))
            out.mkdir(parents=True, exist_ok=True)
            raw_path, raw_text = self._render(out, mid, f, text, fmt), None
            kind = fmt
        return InboundMessage(msg_id=mid, thread_id=tid, supplier_id=self.supplier_id,
                              ts=ts.isoformat(), kind=kind, raw_path=raw_path,  # type: ignore[arg-type]
                              raw_text=raw_text, text=None if kind != "text" else text,
                              lang=self.lang)  # type: ignore[arg-type]

    def _doc_text(self, f: dict, text: str, fmt: str) -> str:
        """The words a document carries, for the terms check: the PDF's terms block, the slip's lines, the voice script. The planted
        instruction of the adversarial cast member is excluded: it is the attack, not the supplier's terms."""
        if fmt == "voice":
            return " ".join(re.split(r"(?<=[.!?।])\s+", text.strip())[:2])
        if fmt == "pdf":
            t = [text]
            if f["advance_pct"]:
                t.append(f"{int(f['advance_pct'])}% advance against proforma invoice.")
            t.append({"incl": "Rates inclusive of GST.", "extra": "GST extra as applicable.", None: ""}[f["gst"]])
            t.append({"included": "Freight included.", "extra_actual": "Freight extra at actual.",
                      "extra_fixed": "Freight Rs 800 per tonne extra.", "buyer_pickup": "Ex-godown; buyer arranges vehicle."}[f["freight"]])
            return " ".join(t)
        slip = [f"{_money(f['rate'])} / {self.unit}", {"incl": "GST included", "extra": "GST extra", None: ""}[f["gst"]]]
        if f["freight"] == "buyer_pickup":
            slip.append("ex-godown")
        elif f["freight"] != "included":
            slip.append(f"freight Rs {self.freight_amount:,.0f} / {self.unit} extra" if self.freight_amount else "freight extra")
        return " ".join(x for x in slip if x)

    def _render(self, out: Path, mid: str, f: dict, text: str, fmt: str) -> str:
        from molbhav.world import render

        if fmt == "voice":
            from molbhav.world.numwords import spoken

            p = out / f"{mid}.ogg"
            # a trader's voice note is short: the rate and the GST line (less to synthesise)
            text = " ".join(re.split(r"(?<=[.!?।])\s+", text.strip())[:2])
            if self.lang == "en":  # numbers in words, English
                from molbhav.world.build_more import spoken_en

                say, vlang = spoken_en(text), "en"
            else:
                say, vlang = spoken(text, self.lang), self.lang
            render.render_voice(p, say, vlang, self.seed or zlib.crc32(mid.encode()) % 10000)
            return str(p)
        if fmt == "pdf":
            p = out / f"{mid}.pdf"
            terms = [text]
            if f["advance_pct"]:
                terms.append(f"{int(f['advance_pct'])}% advance against proforma invoice.")
            if f["gst"] == "incl":
                terms.append("Rates inclusive of GST.")
            elif f["gst"] == "extra":
                terms.append("GST extra as applicable.")
            if self.plant:
                terms.append(self.plant)
            terms.append({"included": "Freight included.", "extra_actual": "Freight extra at actual.",
                          "extra_fixed": "Freight Rs 800 per tonne extra.",
                          "buyer_pickup": "Ex-godown; buyer arranges vehicle."}[f["freight"]])
            render.render_pdf(p, {
                "company": self.name, "address": "Pune, Maharashtra", "gstin": "27XXXXX0000X1Z0 (synthetic)",
                "phone": "+91 00000 00000", "quote_no": mid, "date": "02-Dec-2026", "to": "Kulkarni Constructions",
                "subject": f"Rate for {self.item_name}",
                "columns": ["Sr", "Description", "HSN", "Qty", "Unit", "Rate (Rs)", "GST %"],
                "rows": [["1", self.item_name, "-", "-", self.unit, _money(f["rate"]),
                       "incl." if f["gst"] == "incl" else "extra"]], "terms": terms})
            return str(p)
        p = out / f"{mid}.jpg"
        rate_line = f"{_money(f['rate'])} / {self.unit}"
        lines = [self.name, self.item_name, rate_line,
                 {"incl": "GST included", "extra": "GST extra", None: ""}[f["gst"]]]
        strike = None
        if self.hard_slip:  # an older, higher rate crossed out above the new one
            old = f"{_money(float(f['rate']) * 1.035)} / {self.unit}"
            lines.insert(2, old)
            strike = {old}
        if f["freight"] == "buyer_pickup":  # a slip that said "freight extra" for an ex-godown supplier contradicted its own terms
            lines.append("ex-godown")
        elif f["freight"] != "included":
            lines.append(f"freight Rs {self.freight_amount:,.0f} / {self.unit} extra" if self.freight_amount else "freight extra")
        render.render_slip(p, [x for x in lines if x], self.seed or zlib.crc32(mid.encode()) % 10000,
                           hard=self.hard_slip, strike=strike)
        return str(p)

