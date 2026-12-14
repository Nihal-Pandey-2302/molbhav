"""FS41 follow-up: how often does the unplaced-price mark fire on the live path? Takes every inbound text message of world's pinned
slot-8 sessions (world/cache/fw30/*/live/*/run.db) with the quote lines the live session saved for it, and counts the marks.
`python -m molbhav.intake.competing_live_check` writes bench/results/multi-quote-<date>/live-path-check.json."""

from __future__ import annotations

import glob
import json
import sqlite3
import sys
from datetime import date
from pathlib import Path

from molbhav.intake import competing


def main(argv: list[str]) -> None:
    n = marked = 0
    ex = []
    for db in sorted(glob.glob("world/cache/fw30/*/live/*/run.db")):
        c = sqlite3.connect(db)
        lines: dict[str, list[dict]] = {}
        for (b,) in c.execute("select body from quote_lines"):
            d = json.loads(b)
            lines.setdefault(d["quote_line_id"].rsplit("-q", 1)[0], []).append(d)
        for (b,) in c.execute("select body from messages where direction='in'"):
            m = json.loads(b)
            ls = lines.get(m.get("msg_id"))
            text = m.get("text") or m.get("raw_text") or ""
            if not ls or not text:
                continue
            n += 1
            for d in ls:
                d["spans"] = {k: v for k, v in (d.get("spans") or {}).items() if not k.startswith("_competing")}
            competing.flag_unplaced(ls, text)
            if any((d.get("spans") or {}).get("_competing") for d in ls):
                marked += 1
                ex.append({"db": db.split("/")[3], "msg_id": m["msg_id"], "text": text[:200], "rates": [d.get("rate") for d in ls],
                           "unplaced": next(d["spans"]["_competing"].get("unplaced") for d in ls if d["spans"].get("_competing"))})
    out = Path(f"bench/results/multi-quote-{date.today().isoformat()}/live-path-check.json")
    out.write_text(json.dumps({"messages_with_lines": n, "marked": marked, "examples": ex}, ensure_ascii=False, indent=1))
    print(n, "messages with saved lines;", marked, "marked ->", out)
    for e in ex[:12]:
        print(e["msg_id"], e["rates"], e["unplaced"], "::", e["text"][:110].replace("\n", " | "))


if __name__ == "__main__":
    main(sys.argv[1:])
