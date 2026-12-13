"""classify_intent(text, negotiating=False) -> (Intent, score): what is this supplier reply doing?

gliclass-multilang-ultra (SIE extract, single-label) over natural-language label descriptions.
`negotiating` is thread state the agent knows: True once the buyer has asked for a lower rate or
made an offer in this thread. The text alone cannot tell a counter-offer from a quote (both state
a price), so a price statement in a negotiating thread is a counter, and in a first reply it is a
quote. The agent treats a low top score as "other" and asks.
Measured on world's intent labels: bench/results/intent-*.md (edge predicted one class and was
replaced by ultra).
"""

from __future__ import annotations

import os

from molbhav.contracts import InboundMessage, Intent
from molbhav.sie import Sie
from molbhav.sie.client import step

MODEL = "knowledgator/gliclass-multilang-ultra"
LABELS: dict[str, Intent] = {
    "the supplier gives a price quote": "quote",
    "the supplier makes a counter offer on price or terms": "counter",
    "the supplier accepts the deal": "accept",
    "the supplier refuses or says they cannot supply": "refuse",
    "the supplier asks a question": "question",
    "something else, a greeting or unrelated": "other",
}
MIN_SCORE = 0.35  # placeholder until tuned on dev labels


TIMEOUT_S = 3.0  # Gemma intent: past this the local classifier answers
INTENTS = ["quote", "counter", "accept", "refuse", "question", "other"]


def chat_prompt(text: str, negotiating: bool) -> str:
    state = (
        "The buyer has already pushed for a lower price or made an offer in this thread."
        if negotiating
        else "This is the supplier's first reply to the buyer's enquiry."
    )
    return (
        "A supplier replied to a buyer on WhatsApp (Hindi, Marathi, Hinglish or English). Classify what the reply is doing "
        "as exactly one word of: quote (gives a price), counter (counter-offers on price or terms after the buyer pushed), "
        "accept (accepts the deal), refuse (refuses or cannot supply), question (asks a question), other (greeting or unrelated).\n"
        f"{state}\nReply: {text}\nAnswer with the one word only."
    )


def chat_intent(text: str, negotiating: bool, model: str | None = None) -> Intent:
    """Reply intent from a Serverless chat model (gemma-4-31B-it by default). Raises ChatUnavailable."""
    from molbhav.sie.llm import GEMMA, chat_text

    out = chat_text(chat_prompt(text, bool(negotiating)), model=model or GEMMA, tag="intent",
                    deadline_s=TIMEOUT_S, call="intent").lower()
    words = [w.strip(".*`\"' \n:") for w in out.split()]
    return next((w for w in reversed(words) if w in INTENTS), "other")  # type: ignore[return-value]


@step("intent")
def classify_intent(
    text: str,
    client: Sie | None = None,
    model: str = MODEL,
    negotiating: bool | None = None,
    labels: dict[str, Intent] | None = None,
) -> tuple[Intent, float]:
    want = os.environ.get("MOLBHAV_INTENT_MODEL")  # "serverless-chat" (gemma-4-31B-it) or a chat model id
    why = None
    if want and labels is None:
        import time

        from molbhav.sie.llm import GEMMA, ChatUnavailable, log_call

        t0, m = time.time(), (GEMMA if want == "serverless-chat" else want)
        try:
            out = chat_intent(text, bool(negotiating), m)
            return out, 1.0
        except ChatUnavailable as e:
            why = str(e)  # any Serverless failure or 3 s timeout: local gliclass below
            log_call("intent", m, t0, "GLiClass local (fallback)", fallback=why)
    labels = labels or LABELS
    from molbhav.sie.client import LiveNotResident

    try:
        res = (client or Sie()).extract(model, text, labels=list(labels))
    except LiveNotResident as e:  # live: the local classifier is not loaded and nothing waits for it
        if want:
            from molbhav.sie.llm import log_call

            log_call("intent", model, time.time(), "none (not loaded)", fallback=str(e)[:80])
        return "other", 0.0  # the agent asks instead of guessing
    cls = res.get("classifications") or []
    if not cls:
        return "other", 0.0
    top = max(cls, key=lambda c: c["score"])
    intent = labels.get(top["label"], "other")
    if negotiating is not None and top["score"] >= MIN_SCORE:
        if negotiating and intent == "quote":
            intent = "counter"
        elif not negotiating and intent == "counter":
            intent = "quote"
    return (intent, top["score"]) if top["score"] >= MIN_SCORE else ("other", top["score"])


def tag(
    msg: InboundMessage, client: Sie | None = None, negotiating: bool | None = None
) -> InboundMessage:
    msg.intent, msg.intent_score = classify_intent(
        msg.text or msg.raw_text or "", client, negotiating=negotiating
    )
    return msg
