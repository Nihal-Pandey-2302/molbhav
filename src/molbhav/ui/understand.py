"""Run agent's FA6 request parser for the console in its own process: `python -m molbhav.ui.understand` reads
{"text", "today", "settings"} on stdin and prints {"request", "questions", "notes", "match"} on stdout.

Its own process so that its LLM spend and SIE usage go to <live root>/console-parse/ (set before anything
that reads those paths is imported), never to the committed bench/ logs, and the console server's own
environment is left alone.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def main() -> int:
    from molbhav.agent.live.worker import _load_env

    root = Path(os.environ.get("MOLBHAV_LIVE_DIR") or Path.home() / ".cache" / "molbhav" / "live") / "console-parse"
    root.mkdir(parents=True, exist_ok=True)
    _load_env(Path(__file__).resolve().parents[3])
    os.environ["MOLBHAV_SPEND_LEDGER"] = str(root / "spend.jsonl")
    os.environ["SIE_USAGE_PATH"] = str(root / "sie_usage.jsonl")
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    req = json.loads(sys.stdin.read())

    from molbhav.agent.live import plan
    from molbhav.agent.live.parse import parse_request
    from molbhav.negotiate.adapters import SieMatcher
    from molbhav.world.loaders import load_buyer, load_catalogue

    seen: list = []

    class Matcher(SieMatcher):  # keeps SIE's match result so the screen can show its score
        def match(self, raw_item, cat):
            r = super().match(raw_item, cat)
            seen.append(r)
            return r

    from molbhav.sie import book

    st = plan.merge_settings(req.get("settings") or {})
    cat = {i.sku: i for i in load_catalogue()}
    tag = f"console-parse-{os.getpid()}"
    book.live_start(tag)  # the owner is waiting: measurements yield to this as to a live session
    try:
        p = parse_request(req["text"], req["today"], plan._backend(st, "console-parse"), Matcher(), cat, load_buyer())
    finally:
        book.live_end(tag)
    m = seen[-1] if seen else None
    print(json.dumps({"request": p.request, "questions": p.questions, "notes": p.notes,
                      "match": {"score": m.score, "alternatives": m.alternatives[:4]} if m else None}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
