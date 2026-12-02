"""Before/after of tolerant number-word parsing on voice transcripts.

(1) world's labelled voice notes, read by whisper (cached readings, plain and with the language=mr
hint): numbers in the read text vs the numbers in world's gold transcript, strict vs tolerant;
rate accuracy of the rule extractor on the same texts. (2) the agent's g12-demo2 transcripts (no
gold): every number the tolerant parser adds, listed with its text, so wrong parses can be judged.
Writes bench/results/intake-tolerant-<date>.md. Run: uv run python -m molbhav.intake.tolerant_eval
"""

from __future__ import annotations

import glob
import json
from datetime import date
from pathlib import Path

from molbhav.contracts import InboundMessage
from molbhav.intake.dev_eval import D, load_catalogue, same
from molbhav.intake.numbers import parse_numbers, tolerant_numbers
from molbhav.intake.read import _cache_get, cache_key, read_variant
from molbhav.intake.rules import AliasIndex, _extract_rules, extract_rules


def vals(text: str, tolerant: bool) -> list[float]:
    with tolerant_numbers(tolerant):
        return sorted(n.value for n in parse_numbers(text))


def main() -> None:
    ix = AliasIndex(load_catalogue())
    suppliers = {
        s["supplier_id"]: s["lang"] for s in json.loads(Path("world/suppliers.json").read_text())
    }
    labs = [lab for lab in json.loads((D / "labels.json").read_text()) if lab["kind"] == "voice"]
    L = ["# Tolerant number-word parsing on voice transcripts", ""]
    tot = {"gold": 0, "strict_hit": 0, "tol_hit": 0, "strict_extra": 0, "tol_extra": 0, "rate_n": 0,
           "rate_strict": 0, "rate_tol": 0}  # fmt: skip
    rows = []
    for lab in labs:
        gold_text = lab["transcript"]
        gold = sorted(n.value for n in parse_numbers(gold_text))
        for variant, hint in (("plain", None), ("hint_mr", "mr")):
            if hint and suppliers.get(lab["supplier_id"]) != "mr":
                continue
            f = D / "inputs" / lab["file"]
            rec = _cache_get(cache_key(f, "voice", read_variant("voice", hint)))
            if not rec:
                continue
            text = rec["text"]
            s_vals, t_vals = vals(text, False), vals(text, True)
            tot["gold"] += len(gold)
            for key, v in (("strict", s_vals), ("tol", t_vals)):
                pool = list(v)
                hit = 0
                for g in gold:
                    if g in pool:
                        pool.remove(g)
                        hit += 1
                tot[f"{key}_hit"] += hit
                tot[f"{key}_extra"] += len(pool)  # numbers read that are not in the gold
            m = InboundMessage(msg_id=lab["msg_id"], thread_id="t", supplier_id=lab["supplier_id"],
                               ts="2026-12-02T10:00:00+05:30", kind="voice", raw_text=text, text=text)  # fmt: skip
            strict_q = _extract_rules(m, [], ix)
            tol_q = extract_rules(m, [], ix)
            for i, g in enumerate(lab["lines"]):
                if g.get("rate") is None:
                    continue
                tot["rate_n"] += 1
                tot["rate_strict"] += same(
                    strict_q[i].rate if i < len(strict_q) else None, g["rate"]
                )
                tot["rate_tol"] += same(tol_q[i].rate if i < len(tol_q) else None, g["rate"])
            rows.append((lab["msg_id"], variant, gold, s_vals, t_vals))
    L += ["## world's labelled voice notes (whisper readings from the read cache)", "",
          f"- gold numbers across {len(rows)} readings: {tot['gold']}",
          f"- recovered: strict {tot['strict_hit']}, tolerant {tot['tol_hit']}",
          f"- numbers read that are not in the gold text (wrong or extra): strict {tot['strict_extra']}, tolerant {tot['tol_extra']}",
          f"- rate field exactly right: strict {tot['rate_strict']}/{tot['rate_n']}, tolerant {tot['rate_tol']}/{tot['rate_n']}",
          "", "| msg | reading | gold numbers | strict | tolerant |", "|---|---|---|---|---|"]  # fmt: skip
    for mid, variant, gold, sv, tv in rows:
        if sv != tv:
            L.append(f"| {mid} | {variant} | {gold} | {sv} | {tv} |")
    L += ["", "## g12-demo2 voice transcripts (no gold): numbers added by tolerant parsing", ""]
    for f in sorted(glob.glob("bench/results/g12-demo2/*/transcript.jsonl")):
        for ln in Path(f).read_text().splitlines():
            r = json.loads(ln)
            if r.get("kind") != "voice" or not r.get("text"):
                continue
            with tolerant_numbers(True):
                added = [(n.value, n.text) for n in parse_numbers(r["text"]) if n.fuzzy]
            L.append(
                f"- strict {vals(r['text'], False)} -> tolerant {vals(r['text'], True)}; added {added}"
            )
            L.append(f"  - text: {r['text'][:140]}")
    p = Path(f"bench/results/intake-tolerant-{date.today().isoformat()}.md")
    p.write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
