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
                      "match": {"score": m.score, "alternatives": m.alternatives[:4]} if m else None,
                      "discovery": _discovery(req["text"], ((p.request or {}).get("item") or {}).get("sku"))}, ensure_ascii=False, default=str))
    return 0


def _discovery(text: str, sku: str | None) -> dict | None:
    """sie's FS10: which suppliers fit the request, and why, from the owner's records (bge-m3, then the
    reranker; the reason line is built in code). The item the parser matched is passed, so reasons are about
    that item, not its neighbours. Only when MOLBHAV_DISCOVERY=on; never fails the parse."""
    try:
        from molbhav.sie import discover
    except ImportError:
        return None
    if not discover.enabled():
        return None
    from molbhav.ui import console

    try:
        world = console.world_dir()
        skus = [i["sku"] for i in console.config_catalogue(world)]
        rows = discover.discover(text, world, stock=console.sellers_by_sku(skus), skus=[sku] if sku else None, k=20)
    except Exception as exc:  # noqa: BLE001  # the static stock filter still works without it
        return {"error": f"{type(exc).__name__}: {exc}"[:200], "rows": []}
    return {"models": {"embed": "BAAI/bge-m3", "rerank": "BAAI/bge-reranker-v2-m3"}, "rows": rows}


if __name__ == "__main__":
    raise SystemExit(main())
