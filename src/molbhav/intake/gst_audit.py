"""FS33: where does the GST rate go? Over the labelled dev texts with a gst_rate label, counts the lines whose Gemma gst_rate differs
from the label, split by carrier, and whether the source text states a percentage at all (a reader loss) or only says
"GST extra/included" (the rate is then the catalogue's, which the ledger falls back to: ledger/landed.py). Uses the Gemma lines cached
by silent_eval. Output bench/results/gst-audit-<date>/results.json."""

from __future__ import annotations

import collections
import json
import re
from datetime import date
from pathlib import Path

PCT = re.compile(r"(?:^|\D)(5|12|18|28|५|१२|१८|२८)\s*(?:%|टक्के|प्रतिशत|percent|pct)", re.IGNORECASE)


def main() -> int:
    from molbhav.intake import extract_latency as E

    cached = json.loads(Path("bench/cache/silent-before.json").read_text())
    by = collections.defaultdict(lambda: collections.Counter())
    for r in E.dataset(None):
        carrier = r["id"].rsplit(".", 1)[-1] if "." in r["id"] else "text"
        for lab in r["label"]:
            if lab.get("gst_rate") is None:
                continue
            lines = cached[r["id"]] or [{}]
            g = next((x for x in lines if x.get("rate") == lab.get("rate")), lines[0])
            by[carrier]["labelled"] += 1
            if g.get("gst_rate") == lab["gst_rate"]:
                by[carrier]["right"] += 1
            elif PCT.search(r["text"]):
                by[carrier]["text_states_pct_but_reader_missed"] += 1
            else:
                by[carrier]["text_states_no_pct_catalogue_rate"] += 1
    res = {c: dict(v) for c, v in by.items()}
    d = Path(f"bench/results/gst-audit-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
