"""FS20/FS23: latency halves, in the quiet window. Solo and 3-at-once p50/p95 for Gemma extract (the re-probe), Qwen3.8-27B extract,
gliguard-300M, and the rerankers (bge local vs Qwen3-Reranker-4B Serverless). Output bench/results/advisor-latency-<date>/results.json."""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path


def pct(v, q):
    v = sorted(v)
    return round(v[min(len(v) - 1, int(q * len(v)))], 2)


def measure(fn, items, n3=None):
    solo = []
    for x in items:
        t = time.time()
        fn(x)
        solo.append(time.time() - t)
    three = []
    sub = items[: n3 or len(items)]
    for k in range(0, len(sub) - 2, 3):
        def one(x):
            t = time.time()
            fn(x)
            return time.time() - t

        with ThreadPoolExecutor(3) as pool:
            three += list(pool.map(one, sub[k : k + 3]))
    return {"n_solo": len(solo), "solo_s": {"p50": pct(solo, 0.5), "p95": pct(solo, 0.95)}, "n_three": len(three), "three_at_once_s": {"p50": pct(three, 0.5), "p95": pct(three, 0.95)} if three else None}


def main() -> int:
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    from sie_sdk import Item as SItem
    from sie_sdk import SIEClient

    from molbhav.intake import extract_latency as E
    from molbhav.intake.gemma_extract import PROMPT
    from molbhav.sie import Sie
    from molbhav.sie import client as c
    from molbhav.sie.llm import chat_text

    texts = [r["text"] for r in E.dataset(36)]
    sdk = SIEClient("https://api.superlinked.com", api_key=c._load_dotenv_key(), timeout_s=60)
    res = {"free_gb": None}
    from molbhav.sie.llm import GEMMA

    def ext(model):
        return lambda t: chat_text(f"{PROMPT.read_text()}\n\nSupplier message (read to text):\n{t}\n\nReturn the JSON array only.", model=model, max_tokens=1500, timeout=90, tag="extract", call="lat")

    res["gemma_extract"] = measure(ext(GEMMA), texts)
    res["qwen3.8_extract"] = measure(ext("Qwen/Qwen3.8-27B-FP8"), texts[:18])
    g = "fastino/gliguard-LLMGuardrails-300M"
    res["gliguard"] = measure(lambda t: sdk.extract(g, {"text": t}), texts)
    cands = ["TMT bar 12 mm Fe500D", "TMT bar 16 mm Fe500D", "TMT bar 10 mm Fe500", "Portland cement 50 kg", "OPC 53 cement 50 kg", "M sand per tonne", "Binding wire 1 kg", "Fly ash brick"]
    ments = ["12 mm saria", "16 mm sariya Fe500D", "10 mm TMT", "cement bag", "paanch sau bori", "m sand", "tar wire", "bricks"] * 3
    s = Sie()
    res["rerank_bge_local"] = measure(lambda q: s.score("BAAI/bge-reranker-v2-m3", q, cands), ments)
    res["rerank_qwen3_4b_serverless"] = measure(lambda q: sdk.score("Qwen/Qwen3-Reranker-4B", SItem(text=q), [SItem(text=x) for x in cands]), ments)
    d = Path(f"bench/results/advisor-latency-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
