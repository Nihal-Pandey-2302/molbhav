"""Answer the owner's question about past purchases, in its own process: `python -m molbhav.ui.ask` reads
{"question", "world", "k"} on stdin and prints the answer on stdout.

The records are found by sie's memory search (bge-m3, then the reranker). When sie's FS9 reader is there,
gemma-4-31B-it on SIE Serverless writes one to three sentences, each citing the records it used; code drops
any sentence whose numbers are not in a cited record, and a total is summed in Python, never by the model.

Its own process for the same reason as `understand`: SIE usage and spend go to <live root>/console-ask/,
never to the committed bench/ logs.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def main() -> int:
    from molbhav.agent.live.worker import _load_env

    live = Path(os.environ.get("MOLBHAV_LIVE_DIR") or Path.home() / ".cache" / "molbhav" / "live")
    root = live / "console-ask"
    root.mkdir(parents=True, exist_ok=True)
    _load_env(Path(__file__).resolve().parents[3])
    os.environ["MOLBHAV_SPEND_LEDGER"] = str(root / "spend.jsonl")
    os.environ["SIE_USAGE_PATH"] = str(root / "sie_usage.jsonl")
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    req = json.loads(sys.stdin.read())

    from molbhav.sie import book, memory
    from molbhav.ui import console

    q, k = req["question"], int(req.get("k") or 5)
    recs = console._purchase_records(Path(req["world"]))
    tag = f"console-ask-{os.getpid()}"
    book.live_start(tag)  # the owner is waiting: measurements yield to this as to a live session
    try:
        idx = memory.MemoryIndex(live / "memory" / "purchases")
        embedded = idx.add([memory.MemoryRecord(**r) for r in recs])
        try:
            from molbhav.sie import memory_answer
        except ImportError:
            memory_answer = None
        if memory_answer is not None:
            out = memory_answer.answer(q, idx, k, kind="purchase_order")
        else:
            hits = idx.search(q, k, kind="purchase_order")
            out = {"question": q, "sentences": [], "dropped": [], "computed": None, "reader": "records only",
                   "hits": [{"rec_id": h.record.rec_id, "text": h.record.text, "meta": h.record.meta,
                             "dense": round(float(h.dense), 3),
                             "rerank": None if h.rerank is None else round(float(h.rerank), 3)} for h in hits]}
    finally:
        book.live_end(tag)
    out |= {"searched": len(recs), "embedded_now": embedded,
            "models": {"embed": getattr(memory, "EMBED", ""), "rerank": getattr(memory, "RERANK", "")}}
    print(json.dumps(out, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
