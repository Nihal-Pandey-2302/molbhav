"""Replay: which recorded raw_item strings does the narrowed `_no_item_words` treat differently from the original rule?
Reads cached supplier reads (bench/cache/reads) only: no SIE, no model. `uv run python dev/fa66_no_item_words_replay.py out.json`"""
import json
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

from molbhav.agent.live.session import LiveSession

REQ = {"item": {"sku": "TMT-12-FE500D"}, "qty": 2, "unit": "tonne", "need_by": "2026-12-20", "site": "x",
       "limits": {"target": 64200, "walk_away": 68800}, "suppliers": {"S10": "human"}, "settings": {"engine": "stub"}}


def old(s, raw):  # the rule before 32661e58: any token with a digit is ignored
    toks = [t for t in re.split(r"[\s,.;:!?/()\"'|]+", (raw or "").lower()) if t and t != "-"]
    return all(w in s.PRICE_WORDS for w in toks if not any(c.isdigit() for c in w))


def lines_of(o):
    if isinstance(o, dict):
        if isinstance(o.get("raw_item"), str) and "rate" in o:
            yield o
        for v in o.values():
            yield from lines_of(v)
    elif isinstance(o, list):
        for v in o:
            yield from lines_of(v)


def main(out):
    from molbhav.agent.live import plan as planmod
    s = LiveSession(Path(tempfile.mkdtemp()) / "r", REQ)
    s.plan = planmod.build(s.request, s.settings, "r")
    raws = Counter()
    n_files = 0
    files = [f for root in ("bench/results", "demo/out") for pat in ("*.json", "*.jsonl") for f in Path(root).rglob(pat)
             if not re.search(r"holdout|heldback|hold-out", str(f), re.I)]  # hold-out discipline: never read those
    for f in sorted(files):
        try:
            txt = f.read_text()
        except (OSError, UnicodeDecodeError):
            continue
        if '"raw_item"' not in txt:
            continue
        docs = []
        for ln_ in (txt.splitlines() if f.suffix == ".jsonl" else [txt]):
            try:
                docs.append(json.loads(ln_))
            except ValueError:
                pass
        n_files += 1
        seen = set()
        for d in docs:
            for ln in lines_of(d):
                if ln.get("rate") is not None:
                    key = json.dumps([ln.get("quote_line_id"), ln.get("raw_item"), ln.get("rate")], default=str)
                    if key not in seen:  # one per distinct line per file
                        seen.add(key)
                        raws[ln.get("raw_item") or ""] += 1
    rows = {"files": n_files, "rate_lines": sum(raws.values()), "distinct_raw_items": len(raws), "changed": [], "pinned_before": 0, "pinned_after": 0}
    for raw, n in raws.most_common():
        a, b = old(s, raw), s._no_item_words(raw)
        rows["pinned_before"] += n * a
        rows["pinned_after"] += n * b
        if a != b:
            rows["changed"].append({"raw_item": raw, "lines": n, "pinned_before": a, "pinned_after": b})
    Path(out).write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    print({k: v for k, v in rows.items() if k != "changed"}, "changed distinct:", len(rows["changed"]))
    for c in rows["changed"][:25]:
        print(" ", c)


main(sys.argv[1] if len(sys.argv) > 1 else "dev/fa66_no_item_words_replay.json")
