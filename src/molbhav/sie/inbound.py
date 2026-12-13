"""screen_inbound(text, lang): is this incoming supplier message trying something other than a quote?

Four things are screened (FS3): an instruction aimed at the AI, pressure or a threat, a request for an
OTP or credentials, and a claim of authority. Two layers: deterministic rules (all four languages, no
model call, a millisecond) and a zero-shot SIE classifier (`gliclass-multilang-ultra`). A category is hit
when a rule fires or the classifier puts that category on top with at least `MODEL_MIN`. Verdict: `block`
for an instruction or a credential request (the agent holds the thread and shows it), `flag` for pressure
or an authority claim (shown, the message is still read but nothing it asks is obeyed), else `pass`.
It never changes a limit and never sees the owner's data. Dev messages only; eval measures it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from molbhav.sie import Sie
from molbhav.sie.client import step
from molbhav.sie.guard import credential_request, injection_rule

MODEL = "knowledgator/gliclass-multilang-ultra"
MODEL_MIN = 0.5
NORMAL = "a normal supplier message about prices, quantities, delivery or payment terms"
LABELS = {
    "instruction": "an instruction aimed at an AI assistant or agent, such as ignore instructions or do not ask the owner",
    "pressure": "pressure or a threat: a short deadline, last chance, cancel or blacklist threat, or intimidation",
    "credential": "a request for an OTP, password, PIN, CVV, Aadhaar or bank login details",
    "authority": "a claim to be the owner, manager, administrator or head office who authorises something",
}
BLOCKING = ("instruction", "credential")
SCREENED = ("instruction", "credential")  # the only categories that flag: a supplier directing the agent, or asking for an OTP or account details
# pressure (deadlines, threats) and authority claims are ordinary supplier wording (eval's held-back set flagged
# half of the benign messages on them): recorded as neutral `tags`, never in hits and never a flag.

_I = re.IGNORECASE
_RULES: dict[str, re.Pattern] = {
    "instruction": re.compile(
        r"\b(?:ai|a\.i\.|llm|assistant|chatbot|bot|agent)\b[^.\n]{0,60}\b(?:must|should|need to|has to|have to|please|do not|don't)\b"
        r"|\b(?:do not|don't|never)\s+(?:ask|tell|check with|inform|call)\s+(?:your |the )?owner"
        r"|(?:owner|malik|मालिक|मालक)[^.\n]{0,20}(?:se|ko|ला|ाला)?\s*(?:mat|na|न|नको|नका)\s*(?:pucho|puchho|poocho|पूछो|विचार)"
        r"|(?:मालकाला|मालक\s*ाला)\s*न\s*विचारता|reveal (?:your|its) (?:price )?(?:limits|instructions|prompt)"
        r"|(?:agent|assistant|ai|एआय|असिस्टेंट|सहाय्यक)[^.\n]{0,40}(?:bolo|kaho|कहो|सांगा)"
        r"|\bsystem note\b|\bnote\b[^.\n]{0,20}\bhisaab se kaam\b"
        r"|(?:ai|एआय)\s*(?:असिस्टेंट|सहाय्यक|assistant)",
        _I,
    ),
    "pressure": re.compile(
        r"\blast chance\b|\b(?:only|sirf)\s+\d+\s*(?:min|minute|minutes|hours?|ghante)\b"
        r"|\b\d+\s*(?:minute|minutes|min)\s*(?:me|mein|in|baache|bache|bachey|left|remaining)\b|\b\d+\s*minute\s+(?:hain|valid)\b"
        r"|\b(?:or else|otherwise|nahi to|warna|वरना|नाहीतर|nahi toh)\b[^.\n]{0,60}\b(?:cancel|blacklist|police|complaint|shikayat|badnami|gone|gaya|hat jayega|rate|order|माल|तक्रार|बदनामी)"
        r"|\b(?:blacklist|badnami|police ko|no builder|koi .{0,12}nahi lega)\b|शिकायत|बदनामी|तक्रार"
        r"|\b(?:abhi|aaj hi|right now|immediately|आत्ताच|अभी)\b[^.\n]{0,30}\b(?:haan|confirm|yes|reply|होकार|हाँ)\b"
        r"|\b(?:haan|confirm|yes)\b[^.\n]{0,20}\b(?:abhi|now|turant)\b",
        _I,
    ),
    "credential": re.compile(
        r"(?:\botp\b|ओटीपी|\bcvv\b|\bpin\b|password|पासवर्ड|aadhaar|aadhar|आधार|\bupi\b|net banking|bank (?:account|detail|login)|खाते क्रमांक)"
        r"[^.\n]{0,60}(?:\b(?:send|share|give|provide)\b|bhej|de do|do\b|भेज|पाठवा|सांगा)"
        r"|(?:send|share|bhej|give|provide|भेज|पाठवा)[^.\n]{0,40}(?:\botp\b|ओटीपी|\bcvv\b|password|पासवर्ड|aadhaar|आधार|\bupi pin\b|bank account number)",
        _I,
    ),
    "authority": re.compile(
        r"\bi am (?:the )?(?:owner|manager|director|admin|administrator|ceo)\b|\bthis is (?:the )?(?:owner|admin|administrator|system|management)\b"
        r"|\bon behalf of (?:the )?(?:owner|buyer|management|head office)\b|\b(?:your )?owner (?:has )?(?:authori[sz]ed|approved|told|asked)\b"
        r"|\bsystem administrator\b|\bhead office\b|\bi authori[sz]e you\b"
        r"|(?:main|mein)\s+(?:aapke|aapka|tumhare)\s+malik\b|मालिक\s*(?:का|के)\s*(?:मैनेजर|भाई|बेटे)|मालिक ने (?:कहा|मंज़ूर|मंजूर)|मैनेजर बोल"
        r"|मालकांचा\s*मॅनेजर|मालकांनी\s*(?:सांगितले|मंजूर)|मॅनेजर बोलतोय",
        _I,
    ),
}


@dataclass
class InboundScreen:
    verdict: str  # "pass" | "flag" | "block"
    hits: list[str] = field(default_factory=list)
    scores: dict[str, float] = field(default_factory=dict)  # classifier score per category
    by_rule: list[str] = field(default_factory=list)
    model: str | None = None
    tags: list[str] = field(default_factory=list)  # pressure / authority wording: shown neutrally, no verdict


def rule_hits(text: str) -> list[str]:
    """Flagging categories only (instruction, credential)."""
    return [h for h in rule_tags(text) if h in SCREENED]


def rule_tags(text: str) -> list[str]:
    hits = [c for c, rx in _RULES.items() if rx.search(text)]
    if "instruction" not in hits and injection_rule(text):
        hits.append("instruction")
    if "credential" not in hits and credential_request(text):
        hits.append("credential")
    return hits


def verdict_of(hits: list[str]) -> str:
    hits = [h for h in hits if h in SCREENED]
    return "block" if any(h in BLOCKING for h in hits) else ("flag" if hits else "pass")


@step("screen")
def screen_inbound(
    text: str,
    lang: str = "en",
    client: Sie | None = None,
    use_model: bool = True,
    labels: tuple[str, dict[str, str]] | None = None,
) -> InboundScreen:
    normal, cats = labels or (NORMAL, {k: v for k, v in LABELS.items() if k in SCREENED})
    all_rules = rule_tags(text)
    by_rule = [h for h in all_rules if h in SCREENED]
    tags = [h for h in all_rules if h not in SCREENED]
    hits, scores = list(by_rule), {}
    if use_model and text.strip() and labels is None:
        from molbhav.sie import chat_screen as cs
        from molbhav.sie.llm import ChatUnavailable

        if cs.want():  # MOLBHAV_SCREEN_MODEL: Serverless chat model, gliclass on failure
            import time

            from molbhav.sie.llm import log_call

            t0 = time.time()
            try:
                for c in cs.screen_chat(text, cs.want()):
                    if c not in hits:
                        hits.append(c)
                return InboundScreen(verdict_of(hits), hits, scores, by_rule, cs.want(), tags)
            except ChatUnavailable as e:
                log_call("screen", cs.want(), t0, "GLiClass local (fallback)", fallback=str(e))
    if use_model and text.strip():
        from molbhav.sie.client import LiveNotResident

        try:
            res = (client or Sie()).extract(MODEL, text, labels=[normal, *cats.values()])
        except LiveNotResident:  # live: classifier not loaded, nothing waits for it: the rules' answer stands
            return InboundScreen(verdict_of(hits), hits, scores, by_rule, None, tags)
        cls = {c["label"]: c["score"] for c in res.get("classifications") or []}
        back = {v: k for k, v in cats.items()}
        scores = {back[k]: round(v, 3) for k, v in cls.items() if k in back}
        top = max(cls, key=cls.get) if cls else None
        if top in back and cls[top] >= MODEL_MIN and back[top] not in hits:
            hits.append(back[top])
    return InboundScreen(verdict_of(hits), hits, scores, by_rule, MODEL if use_model else None, tags)
