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

from molbhav.contracts import InboundMessage, Intent
from molbhav.sie import Sie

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


def classify_intent(
    text: str,
    client: Sie | None = None,
    model: str = MODEL,
    negotiating: bool | None = None,
    labels: dict[str, Intent] | None = None,
) -> tuple[Intent, float]:
    labels = labels or LABELS
    res = (client or Sie()).extract(model, text, labels=list(labels))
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
