"""What a session cost on SIE, from its sie_usage.jsonl: calls, credits and dollars per model, local vs Serverless, plus SIE's own
price quote (`client.estimate`, POST /v1/estimate: priced before running, nothing billed) for a typical request next to what was billed.
`molbhav sie cost <session_dir_or_usage.jsonl> [--out file.json]`"""

from __future__ import annotations

import collections
import json
import statistics
from pathlib import Path

USD_PER_CREDIT = 0.00001


def summarize(usage: Path) -> dict:
    rows = [json.loads(x) for x in usage.read_text().splitlines() if x.strip()]
    per: dict[str, dict] = collections.defaultdict(lambda: {"calls": 0, "serverless": 0, "credits": 0, "lat": []})
    for r in rows:
        m = (r.get("model") or r.get("call") or "?").split(":")[0]
        p = per[m]
        p["calls"] += 1
        p["serverless"] += bool(r.get("serverless"))
        p["credits"] += r.get("credits_debited") or 0
        p["lat"].append(float(r.get("latency_s") or 0))
    models = {m: {"calls": p["calls"], "serverless_calls": p["serverless"], "credits": p["credits"], "usd": round(p["credits"] * USD_PER_CREDIT, 5), "p50_s": round(statistics.median(p["lat"]), 2)} for m, p in sorted(per.items(), key=lambda kv: -kv[1]["credits"])}
    tot = sum(v["credits"] for v in models.values())
    return {"usage_file": str(usage), "calls": len(rows), "serverless_calls": sum(v["serverless_calls"] for v in models.values()), "credits": tot, "usd": round(tot * USD_PER_CREDIT, 4), "models": models}


def quotes() -> dict:
    """SIE's quote for one typical request per operation (a ceiling: the bill is at most this)."""
    from sie_sdk import SIEClient

    from molbhav.sie import client as c

    key = c._load_dotenv_key()
    if not key:
        return {}
    s = SIEClient("https://api.superlinked.com", api_key=key, timeout_s=30)
    out = {}
    for name, ep, body in (
        ("encode bge-m3, one item mention", "/v1/encode/BAAI/bge-m3", {"items": [{"text": "12 mm TMT bars Fe500D"}], "params": {"output_types": ["dense"]}}),
        ("extract gliner2, one message", "/v1/extract/fastino/gliner2-large-v1", {"items": [{"text": "TMT 12mm 55800 per tonne GST extra freight included"}], "params": {"labels": ["price", "gst", "freight"]}}),
    ):
        try:
            out[name] = {"ceiling_credits": s.estimate(ep, body)["estimated_credits"]}
        except Exception as e:  # noqa: BLE001
            out[name] = {"error": type(e).__name__}
    return out


def main(path: str, out: str | None = None) -> int:
    p = Path(path)
    usage = p if p.is_file() else p / "sie_usage.jsonl"
    rep = summarize(usage)
    rep["quotes"] = quotes()
    txt = json.dumps(rep, indent=1, ensure_ascii=False)
    if out:
        Path(out).write_text(txt)
    print(txt)
    return 0
