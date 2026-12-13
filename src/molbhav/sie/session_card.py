"""The per-session SIE card (FS38/1): what SIE did in one negotiation, from the session's usage logs by script; no typed numbers.
`build(session_dir) -> dict`; `write(session_dir)` saves `<session_dir>/sie_card.json`. CLI: `molbhav sie card <session_dir>`.
Fields (all numbers computed here from `sie_usage.jsonl` and `spend.jsonl` in the session dir):
  session, generated, sources{sie,frontier}
  sie_calls, serverless_calls, local_calls, credits, usd, fallbacks (calls that took their fallback path), seconds
  sie_steps, frontier_steps, frontier_tokens, frontier_usd, sie_share (0..1), sie_share_pct (0..100, one decimal)
  by_step[{step, steps, seconds, credits}], by_model[{model, calls, serverless_calls, credits, usd, p50_s}]
  line   one sentence for a footer or slide, built from the numbers above"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path


def build(session_dir: str | Path) -> dict:
    from molbhav.sie import cost, share

    d = Path(session_dir)
    usage = d / "sie_usage.jsonl"
    if not usage.exists():  # a session that is only starting: an empty card, not an error
        return {"session": d.name, "generated": datetime.now(UTC).isoformat(timespec="seconds"), "sources": {}, "sie_calls": 0, "serverless_calls": 0, "local_calls": 0, "credits": 0, "usd": 0.0, "fallbacks": 0, "seconds": None, "sie_steps": None, "frontier_steps": None, "frontier_tokens": None, "frontier_usd": None, "sie_share": None, "sie_share_pct": None, "by_step": [], "by_model": [], "line": ""}
    c = cost.summarize(usage)
    sh = share.build(d)
    sie, fr = sh.get("sie") or {}, sh.get("frontier") or {}
    fallbacks = 0
    if usage.exists():
        for ln in usage.read_text().splitlines():
            try:
                fallbacks += bool(json.loads(ln).get("fallback"))
            except ValueError:
                continue
    share_f = sh.get("sie_share_of_steps")
    card = {
        "session": d.name,
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "sources": sh.get("sources") or {"sie": str(usage)},
        "sie_calls": c["calls"],
        "serverless_calls": c["serverless_calls"],
        "local_calls": c["calls"] - c["serverless_calls"],
        "credits": c["credits"],
        "usd": c["usd"],
        "fallbacks": fallbacks,
        "seconds": sie.get("seconds"),
        "sie_steps": sie.get("steps"),
        "frontier_steps": fr.get("steps"),
        "frontier_tokens": fr.get("tokens"),
        "frontier_usd": fr.get("usd"),
        "sie_share": share_f,
        "sie_share_pct": round(100 * share_f, 1) if share_f is not None else None,
        "by_step": [{"step": k, "steps": v["steps"], "seconds": v["seconds"], "credits": v["credits"]} for k, v in (sie.get("by_step") or {}).items()],
        "by_model": [{"model": m, **{k: v[k] for k in ("calls", "serverless_calls", "credits", "usd", "p50_s")}} for m, v in c["models"].items()],
    }
    card["line"] = (
        f"This negotiation: {card['sie_calls']} SIE calls, {card['sie_share_pct']}% of the steps done by SIE, "
        f"{card['credits']} credits (${card['usd']:.3f}); the frontier model handled the rest."
        if card["sie_share_pct"] is not None
        else f"This negotiation: {card['sie_calls']} SIE calls, {card['credits']} credits (${card['usd']:.3f})."
    )
    return card


def write(session_dir: str | Path) -> Path:
    out = Path(session_dir) / "sie_card.json"
    out.write_text(json.dumps(build(session_dir), indent=1, ensure_ascii=False))
    return out
