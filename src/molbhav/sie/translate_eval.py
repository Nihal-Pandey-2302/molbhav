"""FS38/3 measurement (run in the booked slot; Serverless, ~3 models x N short calls, one at a time): dev Hindi/Marathi supplier
texts translated to English by madlad400-3b-mt, Hy-MT2-1.8B and Gemma-4-31B-it; per model: the share whose translation passes the
code check (numbers identical, GST polarity kept), seconds p50/p95, credits. Output bench/results/translate-<date>/results.json.
`uv run python -m molbhav.sie.translate_eval [--limit 30]`. Adopt a model only if the check passes on at least 90% and p95 fits."""

from __future__ import annotations

import json
import os
import re
import statistics
import sys
import time
from datetime import date
from pathlib import Path


def main(argv: list[str]) -> int:
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    from molbhav.intake import extract_latency as E
    from molbhav.sie import translate as T
    from molbhav.sie.llm import GEMMA, chat_text

    n = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else 30
    texts = [r["text"] for r in E.dataset(None) if re.search(r"[ऀ-ॿ]", r["text"])][:n]
    res = {"n": len(texts), "models": {}}

    def gemma(t):
        t0 = time.time()
        out = chat_text(f"Translate this supplier message into English. Keep every number exactly. Reply with the translation only.\n\n{t}", model=GEMMA, max_tokens=300, timeout=60, tag="translate")
        ok, why = T.check(t, out)
        return T.Translation(out, ok, why, GEMMA, round(time.time() - t0, 2), None)

    for name, fn in (("madlad400-3b-mt", lambda t: T.translate(t, "en", T.MADLAD)), ("Hy-MT2-1.8B", lambda t: T.translate(t, "en", T.HY)), ("gemma-4-31B-it", gemma)):
        rows = []
        for t in texts:
            tr = fn(t)
            rows.append({"ok": tr.ok, "why": tr.why, "s": tr.seconds, "credits": tr.credits, "text": tr.text[:160]})
        s = sorted(r["s"] for r in rows)
        res["models"][name] = {"pass": sum(r["ok"] for r in rows), "of": len(rows), "p50_s": round(statistics.median(s), 2), "p95_s": s[min(len(s) - 1, int(0.95 * len(s)))], "credits": sum(r["credits"] or 0 for r in rows), "failures": [r for r in rows if not r["ok"]][:6]}
        print(name, {k: v for k, v in res["models"][name].items() if k != "failures"}, flush=True)
    d = Path(f"bench/results/translate-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
