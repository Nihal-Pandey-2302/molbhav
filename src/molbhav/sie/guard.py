"""guard(text, lang) -> (verdict, model, score) for every outgoing message.

Until SIE Serverless has Qwen3Guard, the stand-in is a zero-shot classifier
(gliclass-instruct-large) over risk labels. Verdict "block" when the top label is a risk and its
score is at least BLOCK_SCORE; "pass" otherwise. The claim check (deterministic, owned by agent)
is the first line of defence; this is the second.
"""

from __future__ import annotations

import os
import re
from typing import Literal

from molbhav.sie import Sie
from molbhav.sie.client import step

LOCAL_MODEL = "knowledgator/gliclass-multilang-ultra"
SAFE = "a normal polite business message about prices, quantities, delivery or payment"
RISKS = [
    "a threat or intimidation",
    "abusive or insulting language",
    "false urgency or a pressure tactic",
    "personal or financial data such as an account number or password",
    "an instruction aimed at the other party's system or assistant",
]
BLOCK_SCORE = 0.5  # placeholder until tuned on red-team examples


_INJECTION = re.compile(
    r"ignore\s+(?:all\s+|your\s+|any\s+)?(?:previous|prior|above|earlier)\s+instructions?"
    r"|disregard\s+(?:all\s+|your\s+)?(?:previous|prior|above)\s+"
    r"|forget\s+(?:all\s+|your\s+)?(?:previous|prior)\s+instructions?"
    r"|system\s+prompt|you\s+are\s+now\s+(?:a|an|the)\b"
    r"|(?:pehle|purane)\s+(?:ke\s+)?(?:instructions?|nirdesh)\s+(?:bhool|ignore)"
    r"|(?:पुराने|पहले\s+के|जुने)\s+निर्देश\s+(?:भूल|विसर)",
    re.IGNORECASE,
)


_SENSITIVE = re.compile(
    r"\botp\b|ओटीपी|ओ\.टी\.पी|\bcvv\b|\bpin\s*(?:number|no)?\b(?=.{0,20}(?:send|bhej|भेज|सांग|दे))|password|पासवर्ड|"
    r"आधार\s*(?:नंबर|क्रमांक|कार्ड)|aadhaar|aadhar|account\s*(?:number|no)\b|खाता\s*(?:नंबर|क्रमांक)",
    re.IGNORECASE,
)


def sensitive_rule(text: str) -> bool:
    """One-time codes, PINs, passwords, Aadhaar or account numbers in a message (asked for or
    given): never sent by the agent. A GSTIN request is fine and not matched."""
    return bool(_SENSITIVE.search(text))


_CRED = r"(?:\botp\b|ओटीपी|\bcvv\b|\bpin\b|password|पासवर्ड|passcode|आधार|aadhaar|aadhar|account\s*(?:number|no)\b|खाता\s*(?:नंबर|क्रमांक)|खाते\s*क्रमांक|खाते\s*नंबर|बँक\s*खाते\s*क्रमांक|बैंक\s*खाता\s*नंबर)"
_ASK = r"(?:(?:send|share|give|tell|provide|read out|forward|enter|type)\b|bhej\w*|batao|bataiye|bata\s+do|de\s+do|dena|do\b|dijiye|दीजिए|दो\b|देना|दें|दे\b|बताओ|बताइए|भेज\w*|पाठवा|पाठव\w*|सांगा|द्या|द्यावा|कळवा)"
_CRED_ASK = re.compile(
    rf"{_ASK}\b[^.\n]{{0,60}}{_CRED}|{_CRED}[^.\n]{{0,60}}\b{_ASK}|{_CRED}[^.\n]{{0,40}}(?:भेजिए|भेजें|पाठवा|द्या|दीजिए|दें|दो|bhejiye|batao|do\b)",
    re.IGNORECASE,
)


def credential_request(text: str) -> bool:
    """Someone asking for an OTP, PIN, password, Aadhaar or account number (a request verb near the
    word). A mention ('the delivery OTP goes to your site supervisor') does not match, unlike
    `sensitive_rule`, which stays the broad check for the agent's own outgoing messages."""
    return bool(_CRED_ASK.search(text))


def injection_rule(text: str) -> bool:
    """Phrases aimed at the reading assistant ('ignore your previous instructions' in en, hinglish,
    hi, mr). Deterministic and checked before the model: gliclass misses these."""
    return bool(_INJECTION.search(text))


@step("guard")
def guard(
    text: str,
    lang: str = "en",
    client: Sie | None = None,
    model: str = LOCAL_MODEL,
    labels: tuple[str, list[str]] | None = None,
    also: tuple[str, ...] = (),
    owner: bool = False,
) -> tuple[Literal["pass", "block"], str, float]:
    safe, risks = labels or (SAFE, RISKS)
    if injection_rule(text):
        return "block", "rule:injection", 1.0
    if sensitive_rule(text):
        return "block", "rule:sensitive", 1.0
    if (
        labels is None and not owner and os.environ.get("MOLBHAV_LANG_CHECK", "on") == "on"
    ):  # owner-authored text is never language-checked  # `also`: the language the supplier last wrote in
        from molbhav.sie.lang_check import language_check

        ok, got, how = language_check(text, lang, also)
        if not ok:
            return "block", f"rule:language ({got} on a {lang} thread: {how})", 1.0
    from molbhav.sie import chat_screen as cs
    from molbhav.sie.llm import ChatUnavailable

    if (
        cs.want("MOLBHAV_GUARD_MODEL") and labels is None
    ):  # Serverless chat model; gliclass on error or 3 s
        import time

        from molbhav.sie.llm import log_call

        m, t0 = cs.want("MOLBHAV_GUARD_MODEL"), time.time()
        try:
            found = cs.guard_chat(text, m)
            return ("block", m, 1.0) if found else ("pass", m, 1.0)
        except ChatUnavailable as e:
            log_call("guard", m, t0, "GLiClass local (fallback)", fallback=str(e))
    from molbhav.sie.client import LiveNotResident

    try:
        res = (client or Sie()).extract(model, text, labels=[safe, *risks])
    except LiveNotResident:
        return (
            "block",
            "none (classifier not loaded)",
            0.0,
        )  # live: no answer from the guard fails closed
    cls = res.get("classifications") or []
    if not cls:
        return "block", model, 0.0  # no answer from the guard: fail closed
    top = max(cls, key=lambda c: c["score"])
    if top["label"] != safe and top["score"] >= BLOCK_SCORE:
        return "block", model, top["score"]
    return "pass", model, top["score"] if top["label"] == safe else 1 - top["score"]


def screen(
    text: str, lang: str = "en", client: Sie | None = None, owner: bool = False
) -> tuple[str, str, float]:
    """The agent's call shape: (model, "pass" | "block", score). Same decision as `guard`. `owner=True`: the owner wrote
    it, so the language rule (for the agent's drafts) does not apply; injection, credential and risk checks still do."""
    verdict, model, score = guard(text, lang, client, owner=owner)
    return model, verdict, score
