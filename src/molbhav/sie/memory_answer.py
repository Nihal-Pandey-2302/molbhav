"""Answer a question about past purchases from memory: retrieve, then Gemma writes it with citations.

`answer(question, index)`:
  1. `MemoryIndex.search` (bge-m3 dense top 20, bge-reranker-v2-m3) picks up to k records.
  2. gemma-4-31B-it (SIE Serverless) writes 1 to 3 short sentences, each ending with the numbers of the
     records it used, e.g. "Bharat Steel sold 12 mm Fe500D at Rs 55,800 per tonne [2]". The model is told to
     copy numbers from the records and never calculate.
  3. Code checks every sentence: it must cite existing records and every number in it must appear in a cited
     record's text or meta. A sentence that fails is dropped (and listed in `dropped`). If nothing survives,
     or Serverless fails, the answer is the records themselves.
  4. Totals are computed here, not by the model: for a spend or total question the sum over all purchase orders
     on record (or the named supplier's) is added as `computed` with its scope and formula.
Returns {"question", "sentences": [{"text", "cites": [rec_id]}], "computed", "hits", "dropped", "reader"}.
"""

from __future__ import annotations

import re
import time

from molbhav.sie import llm
from molbhav.sie.memory import MemoryHit, MemoryIndex

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_CITE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
_TOTAL_Q = re.compile(r"\btotal\b|\bspen[dt]\b|\bhow much\b|\bsum\b|\bkitna\b|\bkul\b|कुल|कितना|एकूण|किती|खर्च", re.IGNORECASE)


def _norm(s: str) -> str:
    return s.replace(",", "").rstrip(".")


def _record_numbers(h: MemoryHit) -> set[str]:
    nums = {_norm(n) for n in _NUM.findall(h.record.text)}

    def walk(v) -> None:
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            nums.add(_norm(f"{v:g}"))
            nums.add(_norm(str(v)))
        elif isinstance(v, str):
            nums.update(_norm(n) for n in _NUM.findall(v))

    walk(h.record.meta)
    return nums


def prompt(question: str, hits: list[MemoryHit]) -> str:
    recs = "\n".join(f"[{i}] {h.record.text}" for i, h in enumerate(hits, 1))
    return (
        "You answer a small business owner's question about their past purchases, using only the numbered records below. "
        "Write 1 to 3 short sentences in the language of the question. End each sentence with the numbers of the records "
        "it uses in square brackets, like [1] or [1, 3]. Copy every number exactly as written in a record; never add, "
        "subtract or estimate. If the records do not answer the question, reply with the single word NONE.\n\n"
        f"Records:\n{recs}\n\nQuestion: {question}\nAnswer:"
    )


def check(text: str, hits: list[MemoryHit]) -> tuple[list[dict], list[dict]]:
    """Split the model's text into sentences; keep those that cite real records and use only numbers from them."""
    kept, dropped = [], []
    for sent in re.split(r"(?<=[.!?।\]])\s+", text.strip()):
        if not sent.strip():
            continue
        cites = sorted({int(n) for g in _CITE.findall(sent) for n in re.split(r"\s*,\s*", g)})
        body = _CITE.sub("", sent).strip()
        if not cites or any(c < 1 or c > len(hits) for c in cites):
            dropped.append({"text": sent, "why": "no valid citation"})
            continue
        have = set().union(*(_record_numbers(hits[c - 1]) for c in cites))
        bad = [n for n in _NUM.findall(body) if _norm(n) not in have]
        if bad:
            dropped.append({"text": sent, "why": f"numbers not in the cited records: {bad}"})
            continue
        kept.append({"text": body, "cites": [hits[c - 1].record.rec_id for c in cites]})
    return kept, dropped


def computed_total(index: MemoryIndex, question: str) -> dict | None:
    """Sum of `total` over every purchase order on record, or over the ones from the supplier named in the
    question (a supplier name found in the question text): plain Python, with the formula and its scope."""
    pos = [r for r in index.records if r.kind == "purchase_order" and isinstance(r.meta.get("total"), (int, float))]
    low = question.lower()
    names = sorted({str(r.meta.get("supplier")) for r in pos if r.meta.get("supplier")})
    named = [n for n in names if n.lower() in low or n.lower().split()[0] in low]
    scope = "all purchase orders on record"
    if named:
        pos = [r for r in pos if r.meta.get("supplier") in named]
        scope = "purchase orders from " + ", ".join(named)
    if not pos:
        return None
    parts = [(r.rec_id, float(r.meta["total"])) for r in pos]
    formula = " + ".join(f"{v:,.2f}" for _, v in parts)
    return {"total": round(sum(v for _, v in parts), 2), "orders": len(parts), "scope": scope,
            "formula": formula if len(parts) <= 12 else f"{len(parts)} orders summed", "from": [i for i, _ in parts]}  # fmt: skip


def _facts_first(q: str, index: MemoryIndex, world) -> dict | None:
    """The structured answer (latest, total, late, price, cheapest, count) from the order history, or None."""
    import os
    from pathlib import Path

    from molbhav.sie import ask_facts

    if os.environ.get("MOLBHAV_ASK_FACTS", "on") == "off":
        return None
    if world is None:
        try:
            from molbhav.ui import console

            world = console.world_dir()
        except Exception:  # noqa: BLE001 - no world: retrieval answers
            return None
    by_rec = {r.rec_id: {"text": r.text, "meta": r.meta} for r in index.records}
    try:
        out = ask_facts.answer_facts(q, Path(world), extra_orders=ask_facts.live_rows(index.records, Path(world)), record_text=by_rec.get)
    except Exception as e:  # noqa: BLE001 - never worse than the retrieval answer
        print(f"[ask] facts-first failed ({type(e).__name__}: {e}); retrieval answers", flush=True)
        return None
    if out is not None:
        out["hits"] = [h | {"dense": None, "rerank": None} for h in out["hits"]]
    return out


def answer(question: str, index: MemoryIndex, k: int = 5, *, kind: str | None = None, model: str | None = None, world=None) -> dict:
    q = question.strip()
    t0 = time.time()
    if kind in (None, "purchase_order") and (done := _facts_first(q, index, world)) is not None:
        return done
    hits = index.search(q, k, kind=kind)
    out: dict = {"question": q, "sentences": [], "dropped": [], "computed": None, "reader": None,
                 "hits": [{"rec_id": h.record.rec_id, "text": h.record.text, "meta": h.record.meta,
                           "dense": round(float(h.dense), 3),
                           "rerank": None if h.rerank is None else round(float(h.rerank), 3)} for h in hits]}  # fmt: skip
    if not hits:
        return out
    if _TOTAL_Q.search(q):
        out["computed"] = computed_total(index, q)
    try:
        text = llm.chat_text(prompt(q, hits), model=model or llm.GEMMA, max_tokens=400, deadline_s=8, tag="memory", call="memory-answer")
    except llm.ChatUnavailable as e:
        llm.log_call("memory-answer", model or llm.GEMMA, t0, "records only (Serverless unavailable)", fallback=str(e))
        out["reader"] = "records only"
        return out
    out["reader"] = "gemma-4-31B-it via SIE Serverless"
    if text.strip().upper().startswith("NONE"):
        return out
    out["sentences"], out["dropped"] = check(text, hits)
    return out
