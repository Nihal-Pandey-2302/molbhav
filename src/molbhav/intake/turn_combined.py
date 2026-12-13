"""One Serverless Gemma call for a supplier reply's intent AND its quote lines (FS23). The extract prompt stays as is (its
quality is the F3 bar); the intent word is asked for in the same answer, so a reply costs one chat call instead of two.
`read_combined(text, negotiating) -> (intent, lines, dropped)`; raises ChatUnavailable like `extract_text`."""

from __future__ import annotations

import json
import re

from molbhav.intake.gemma_extract import PROMPT, ground_lines
from molbhav.intake.intent import INTENTS
from molbhav.sie.llm import GEMMA, ChatUnavailable, chat_text

_TAIL = (
    "\n\nAlso classify what the reply is doing as exactly one of: quote (gives a price), counter (counter-offers on price or terms "
    "after the buyer pushed), accept (accepts the deal), refuse (refuses or cannot supply), question (asks a question), other "
    "(greeting or unrelated). {state}\n"
    'Return one JSON object and nothing else: {{"intent": "<one word>", "lines": [<the JSON objects described above>]}}.'
)


def build_prompt(text: str, negotiating: bool) -> str:
    state = "The buyer has already pushed for a lower price or made an offer in this thread." if negotiating else "This is the supplier's first reply to the buyer's enquiry."
    return f"{PROMPT.read_text()}{_TAIL.format(state=state)}\n\nSupplier message (read to text):\n{text}"


def parse(out: str) -> tuple[str, list[dict]]:
    m = re.search(r"\{.*\}", out, re.DOTALL)
    try:
        d = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        d = {}
    intent = d.get("intent") if d.get("intent") in INTENTS else "other"
    return intent, [x for x in d.get("lines", []) if isinstance(x, dict)]


def read_combined(text: str, negotiating: bool = False, *, model: str = GEMMA) -> tuple[str, list[dict], list[dict]]:
    out = chat_text(build_prompt(text, negotiating), model=model, max_tokens=1500, timeout=60, tag="extract", call="extract-intent")
    intent, lines = parse(out)
    if not lines and "[" not in out:
        raise ChatUnavailable("combined reply was not JSON")
    lines, dropped = ground_lines(lines, text)
    return intent, lines, dropped
