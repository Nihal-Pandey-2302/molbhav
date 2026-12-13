"""FS22: Gemma lines on the labelled dev texts before / after the silent-terms checks (one Gemma pass, the checks applied offline).
Output bench/results/silent-terms-<date>/results.json. Dev inputs only."""

from __future__ import annotations

import copy
import json
import os
from datetime import date
from pathlib import Path


def main() -> int:
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    from molbhav.intake import extract_latency as E
    from molbhav.intake.gemma_extract import PROMPT, ground_lines, parse_lines
    from molbhav.intake.silent_terms import apply
    from molbhav.sie.llm import GEMMA, chat_text

    rows = E.dataset(None)
    before, after, cleared_n = {}, {}, 0
    cache = Path("bench/cache/silent-before.json")
    saved = json.loads(cache.read_text()) if cache.exists() else {}
    for r in rows:
        if r["id"] in saved:
            lines = saved[r["id"]]
            before[r["id"]] = lines
            a, cl = apply(copy.deepcopy(lines), r["text"]) if r["id"].endswith((".pdf", ".txt")) or r["id"].startswith(("L", "M")) is False and "." not in r["id"] else (copy.deepcopy(lines), [])
            after[r["id"]] = a
            cleared_n += len(cl)
            continue
        out = chat_text(f"{PROMPT.read_text()}\n\nSupplier message (read to text):\n{r['text']}\n\nReturn the JSON array only.", model=GEMMA, max_tokens=1500, timeout=60, tag="extract", call="extract")
        lines, _ = ground_lines(parse_lines(out), r["text"])
        before[r["id"]] = lines
        a, cl = apply(copy.deepcopy(lines), r["text"]) if r["id"].endswith((".pdf", ".txt")) or r["id"].startswith(("L", "M")) is False and "." not in r["id"] else (copy.deepcopy(lines), [])
        after[r["id"]] = a
        cleared_n += len(cl)
    d0 = Path("bench/cache/silent-before.json")
    d0.parent.mkdir(parents=True, exist_ok=True)
    d0.write_text(json.dumps(before))
    res = {"n": len(rows), "before": E.score(rows, before), "after": E.score(rows, after), "fields_cleared": cleared_n}
    d = Path(f"bench/results/silent-terms-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
