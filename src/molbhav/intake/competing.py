"""FS41: two quotes for the same item in one document (two suppliers on one sheet, two dated quotes, a quote and its revision).

The extractors emit one line per quote, or silently only the later one. Nothing downstream may pick one of them unasked:
`mark` tags every line of such a group with `spans["_competing"] = {group, of, label}` (the underscore key has a prior example in
`_fuzzy`), and `question` writes the question that asks the supplier which one stands. Numbers in the question come from the
lines, never from a model. Works on QuoteLine objects and on the dict form the cascade readers return."""

from __future__ import annotations

import re

MARKER = re.compile(
    r"(?:quot(?:e|ation)\s*(?:no\.?|#)?\s*[\w/-]*\s*(?:dated|dt\.?|date)?\s*[:\-]?\s*\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}"
    r"|dated\s*:?\s*\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|revised[^\n]{0,40}|replaces[^\n]{0,30}|option\s*\d+|quote\s+[A-Z]\b|"
    r"quotation\s*(?:no\.?|#)?\s*[\w/-]+)", re.IGNORECASE)


def _get(ln, f):
    return ln.get(f) if isinstance(ln, dict) else getattr(ln, f, None)


def _key(ln) -> tuple:
    from molbhav.sie.ask_scope import content

    return (frozenset(content(_get(ln, "raw_item") or "")), _get(ln, "rate_unit"), _get(ln, "qty_unit"))


def groups(lines: list) -> list[list[int]]:
    """Indexes of lines that quote the same item in the same unit at different rates."""
    by: dict[tuple, list[int]] = {}
    for i, ln in enumerate(lines):
        if _get(ln, "rate") is not None and _key(ln)[0]:
            by.setdefault(_key(ln), []).append(i)
    return [ix for ix in by.values() if len({float(_get(lines[i], "rate")) for i in ix}) > 1]


def _label(text: str, start: int, prev_end: int) -> str:
    """What the sheet calls this quote: the last marker (a date, a quotation number, "REVISED", "Option 2") between the previous
    quote's item and this one's, else the nearest non-empty line above the item (a supplier's name)."""
    seg = text[max(prev_end, 0):start]
    found = list(MARKER.finditer(seg))
    if found:
        return re.sub(r"\s+", " ", found[-1].group()).strip(" :-")
    above = [x.strip() for x in seg.splitlines() if x.strip()]
    return above[-1][:60] if above else ""


def mark(lines: list, text: str) -> list:
    """Tag the lines of each competing group; returns `lines` (changed in place)."""
    for g, ix in enumerate(groups(lines), 1):
        ordered = sorted(ix, key=lambda i: ((_get(lines[i], "spans") or {}).get("raw_item") or {}).get("start", i))
        prev = 0
        for n, i in enumerate(ordered, 1):
            sp = (_get(lines[i], "spans") or {}).get("raw_item") or {}
            lab = _label(text, sp["start"], prev) if "start" in sp else ""
            prev = sp.get("end", prev)
            if isinstance(lines[i], dict):
                if not isinstance(lines[i].get("spans"), dict):
                    lines[i]["spans"] = {}
                spans = lines[i]["spans"]
            else:
                spans = lines[i].spans
            spans["_competing"] = {"group": g, "n": n, "of": len(ordered), "label": lab}
    return lines


def question(lines: list) -> str | None:
    """The one question that resolves a competing group, or None when there is none."""
    for ix in groups(lines):
        parts = []
        for i in ix:
            c = (_get(lines[i], "spans") or {}).get("_competing") or {}
            rate = _get(lines[i], "rate")
            unit = _get(lines[i], "rate_unit") or ""
            parts.append(f"{f'Rs {float(rate):,.0f}'} per {unit}".strip() + (f" ({c['label']})" if c.get("label") else ""))
        item = _get(lines[ix[0]], "raw_item") or "this item"
        return f"Your message has {len(ix)} different rates for {item}: " + "; ".join(parts) + ". Which one is your rate now?"
    return None


def restore(out: list, rules: list) -> list:
    """The cascade answered with fewer distinct rates for an item than the rules reader found quoted for it (the model kept only
    the later of two quotes). Add the rules reader's lines for the missing rates; the rules lines carry their spans."""
    from dataclasses import asdict

    have = {(_key(ln)[0], float(_get(ln, "rate"))) for ln in out if _get(ln, "rate") is not None}
    add = []
    for ix in groups(rules):
        for i in ix:
            r = rules[i]
            if (_key(r)[0], float(_get(r, "rate"))) not in have:
                add.append(asdict(r) if not isinstance(r, dict) else dict(r))
    return [*out, *add]


def finish(out: list, rules: list | None, text: str) -> list:
    """The cascade's last step: restore a quote the model dropped, mark every competing group, copy the sheet's labels (a date, a
    "REVISED") from the rules lines, which know where each quote sits in the text."""
    if not rules:
        return mark(out, text)
    mark(rules, text)
    out = restore(out, rules)
    mark(out, text)
    label = {float(r.rate): r.spans["_competing"]["label"] for r in rules if "_competing" in r.spans and r.rate is not None}
    for ln in out:
        c = (ln.get("spans") or {}).get("_competing") if isinstance(ln, dict) else None
        if c and ln.get("rate") is not None and not c["label"]:
            c["label"] = label.get(float(ln["rate"]), "")
    return out
