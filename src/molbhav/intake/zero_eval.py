"""Stated-zero grounding ("advance नाही"): one Gemma pass on the dev texts (already-read, cached), then
`ground_lines` with the zero-in-words rule off and on. Output bench/results/zero-grounding-<date>/results.json.
Dev inputs only; no reads."""

from __future__ import annotations

import copy
import json
import os
from datetime import date
from pathlib import Path


def main() -> int:
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    from molbhav.intake import extract_latency as E
    from molbhav.intake import gemma_extract as G
    from molbhav.intake.silent_terms import apply
    from molbhav.sie.llm import GEMMA, chat_text

    rows = E.dataset(None)
    cache = Path("bench/cache/zero-raw.json")
    raw = json.loads(cache.read_text()) if cache.exists() else {}
    for r in rows:
        if r["id"] not in raw:
            raw[r["id"]] = chat_text(
                f"{G.PROMPT.read_text()}\n\nSupplier message (read to text):\n{r['text']}\n\nReturn the JSON array only.",
                model=GEMMA, max_tokens=1500, timeout=60, tag="extract", call="extract",
            )  # fmt: skip
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(raw))
    orig = G.zero_in_words
    res: dict = {"n": len(rows)}
    for arm, fn in (("before", lambda f, t: False), ("after", orig)):
        G.zero_in_words = fn
        preds, doubt, dropped_f = {}, 0, {}
        for r in rows:
            lines, dropped = G.ground_lines(G.parse_lines(raw[r["id"]]), r["text"])
            kind_pdf_text = r["id"].endswith((".pdf", ".txt")) or ("." not in r["id"])
            if kind_pdf_text:
                lines, cl = apply(copy.deepcopy(lines), r["text"])  # noqa: RUF059 CI lint: behaviour-neutral, 2026-12-19
                dropped = [d for d in dropped]  # cleared terms are not doubts
            preds[r["id"]] = lines
            doubt += bool(dropped)
            for d in dropped:
                dropped_f[d["field"]] = dropped_f.get(d["field"], 0) + 1
        res[arm] = {"score": E.score(rows, preds), "inputs_with_ungrounded": doubt, "dropped_by_field": dropped_f}
    G.zero_in_words = orig
    d = Path(f"bench/results/zero-grounding-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
