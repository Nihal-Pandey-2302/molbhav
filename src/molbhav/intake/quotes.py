"""extract_quotes(msg, catalogue): the extraction entry point for the agent.

Rules first (they work on Devanagari, Hinglish and English, with spans); if the rules find no
rate and the text is mostly Latin, GLiNER2 runs as a second opinion. GLiNER2 and gliner_multi
return nothing useful on Devanagari words, measured in bench/results/ner-compare-*.
"""

from __future__ import annotations

from molbhav.contracts import InboundMessage, Item, QuoteLine
from molbhav.intake.extract import extract as extract_ner
from molbhav.intake.rules import AliasIndex, extract_rules
from molbhav.sie import Sie
from molbhav.sie.client import step


def _latin_share(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    return sum(c.isascii() for c in letters) / len(letters) if letters else 0.0


@step("extract")
def extract_quotes(
    msg: InboundMessage,
    catalogue: list[Item] | dict[str, Item],
    client: Sie | None = None,
    index: AliasIndex | None = None,
) -> list[QuoteLine]:
    lines = extract_rules(msg, catalogue, index)
    if not any(q.rate is not None for q in lines) and _latin_share(msg.text or "") > 0.8:
        lines = extract_ner(msg, client) or lines
    from molbhav.intake import evidence

    evidence.attach(lines, msg)  # FS16: cached layout only (no model call); live reads prefetch it
    return lines
