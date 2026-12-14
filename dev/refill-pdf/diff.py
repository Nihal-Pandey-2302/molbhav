"""Which fields the rules-only refill (`cascade.fill_missing`) turns from right to wrong on stored dev rows (no SIE, no LLM).
KIND=pdf uv run python dev/refill-pdf/diff.py"""
import copy
import json
import os

import molbhav.intake.cascade as C
from molbhav.eval.extraction import load_labels, score_input, to_message
from molbhav.intake.rules import extract_rules

C.extract_quotes = lambda msg, cat: extract_rules(msg, cat)
from molbhav.intake.cascade import fill_missing
from molbhav.intake.voice_numbers import transcript
from molbhav.world import loaders

kind = os.environ.get("KIND", "pdf")
cat = loaders.load_catalogue()
L = {i.input_id: i for i in load_labels()}
rows = [json.loads(x) for x in open("bench/results/cascade-eval-final-2026-12-14/results.jsonl")]
for r in rows:
    if r["error"] or r["kind"] != kind:
        continue
    it = L[r["input_id"]]
    m = to_message(it)
    t = transcript(it)  # the stored read text (docling for a PDF), from the read cache
    if not t:
        continue
    m.text = t
    pre = score_input(r["pred_today"], it)
    lines = copy.deepcopy(r["pred_today"])
    try:
        lines, filled = fill_missing(lines, m, cat)
    except Exception as e:  # noqa: BLE001
        print("ERR", r["input_id"], e)
        continue
    post = score_input(lines, it)
    for f, vs in post["fields"].items():
        for i, v in enumerate(vs):
            if v != "right" and i < len(pre["fields"].get(f, [])) and pre["fields"][f][i] == "right":
                print(json.dumps({"input": r["input_id"], "field": f, "pre": "right", "post": v,
                                  "filled": [x for x in filled if x.get("field") == f]}, ensure_ascii=False)[:400])
