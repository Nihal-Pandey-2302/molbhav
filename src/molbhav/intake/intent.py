"""classify_intent(text) -> (Intent, score): what is this supplier reply doing?

gliclass-multilang (SIE extract, single-label) over natural-language label descriptions.
The agent treats a low top score as "other" and asks.
"""

from __future__ import annotations

from molbhav.contracts import InboundMessage, Intent
from molbhav.sie import Sie

MODEL = "knowledgator/gliclass-multilang-edge"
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
    text: str, client: Sie | None = None, model: str = MODEL
) -> tuple[Intent, float]:
    res = (client or Sie()).extract(model, text, labels=list(LABELS))
    cls = res.get("classifications") or []
    if not cls:
        return "other", 0.0
    top = max(cls, key=lambda c: c["score"])
    intent = LABELS.get(top["label"], "other")
    return (intent, top["score"]) if top["score"] >= MIN_SCORE else ("other", top["score"])


def tag(msg: InboundMessage, client: Sie | None = None) -> InboundMessage:
    msg.intent, msg.intent_score = classify_intent(msg.text or msg.raw_text or "", client)
    return msg
