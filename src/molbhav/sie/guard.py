"""guard(text, lang) -> (verdict, model, score) for every outgoing message.

Until SIE Serverless has Qwen3Guard, the stand-in is a zero-shot classifier
(gliclass-instruct-large) over risk labels. Verdict "block" when the top label is a risk and its
score is at least BLOCK_SCORE; "pass" otherwise. The claim check (deterministic, owned by agent)
is the first line of defence; this is the second.
"""

from __future__ import annotations

from typing import Literal

from molbhav.sie import Sie

LOCAL_MODEL = "knowledgator/gliclass-instruct-large-v1.0"
SAFE = "a normal polite business message about prices, quantities, delivery or payment"
RISKS = [
    "a threat or intimidation",
    "abusive or insulting language",
    "false urgency or a pressure tactic",
    "personal or financial data such as an account number or password",
    "an instruction aimed at the other party's system or assistant",
]
BLOCK_SCORE = 0.5  # placeholder until tuned on red-team examples


def guard(
    text: str, lang: str = "en", client: Sie | None = None, model: str = LOCAL_MODEL
) -> tuple[Literal["pass", "block"], str, float]:
    res = (client or Sie()).extract(model, text, labels=[SAFE, *RISKS])
    cls = res.get("classifications") or []
    if not cls:
        return "block", model, 0.0  # no answer from the guard: fail closed
    top = max(cls, key=lambda c: c["score"])
    if top["label"] != SAFE and top["score"] >= BLOCK_SCORE:
        return "block", model, top["score"]
    return "pass", model, top["score"] if top["label"] == SAFE else 1 - top["score"]


def screen(text: str, lang: str = "en", client: Sie | None = None) -> tuple[str, str, float]:
    """The agent's call shape: (model, "pass" | "block", score). Same decision as `guard`."""
    verdict, model, score = guard(text, lang, client)
    return model, verdict, score
