"""FS15: the SIE share of one session, as one JSON the deck reads. `molbhav sie share <session_dir> [--out f]`.

Steps done by SIE come from the session's own `sie_usage.jsonl` (the `step` tag, else the call kind: read, intent,
guard, match, draft, ...), with seconds and credits (1 credit = $0.00001). Steps done by a frontier model come
from the session's `spend.jsonl` (rows that are not SIE and not a simulated supplier), grouped by label.
`share` = SIE steps / (SIE + frontier steps). Nothing is estimated: every figure is a sum over log rows.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

USD_PER_CREDIT = 0.00001
KIND = {
    "encode": "match",
    "score": "match",
    "extract": "read",
    "transcribe": "read",
    "ocr": "read",
    "chat": "draft",
}


def _rows(p: Path) -> list[dict]:
    out = []
    if p.exists():
        for x in p.read_text().splitlines():
            try:
                out.append(json.loads(x))
            except json.JSONDecodeError:
                continue
    return out


def build(folder: Path) -> dict:
    sie: dict[str, dict] = {}
    for r in _rows(folder / "sie_usage.jsonl"):
        k = r.get("step") or KIND.get(r.get("call"), r.get("call") or "other")
        b = sie.setdefault(
            k, {"steps": 0, "seconds": 0.0, "credits": 0, "serverless": 0, "cached": 0}
        )
        b["steps"] += 1
        b["seconds"] += float(r.get("latency_s") or 0)
        b["credits"] += int(r.get("credits_debited") or 0)
        b["serverless"] += bool(r.get("serverless"))
        b["cached"] += bool(r.get("cached"))
    fr: dict[str, dict] = {}
    sim = 0
    for r in _rows(folder / "spend.jsonl"):
        if r.get("stream") == "sie":
            continue
        lab = str(r.get("label") or "")
        if lab.startswith("sim:"):
            sim += 1
            continue
        b = fr.setdefault(lab.split(":")[-1] or "agent", {"steps": 0, "tokens": 0, "usd": 0.0})
        b["steps"] += 1
        b["tokens"] += int(r.get("tokens_in") or 0) + int(r.get("tokens_out") or 0)
        b["usd"] += float(r.get("usd") or 0)
    n_sie = sum(b["steps"] for b in sie.values())
    n_fr = sum(b["steps"] for b in fr.values())
    for b in sie.values():
        b["seconds"] = round(b["seconds"], 2)
    for b in fr.values():
        b["usd"] = round(b["usd"], 4)
    credits = sum(b["credits"] for b in sie.values())
    return {
        "session": folder.name,
        "sources": {
            "sie": str(folder / "sie_usage.jsonl"),
            "frontier": str(folder / "spend.jsonl"),
        },
        "sie": {
            "steps": n_sie,
            "seconds": round(sum(b["seconds"] for b in sie.values()), 2),
            "credits": credits,
            "usd": round(credits * USD_PER_CREDIT, 5),
            "by_step": dict(sorted(sie.items())),
        },
        "frontier": {
            "steps": n_fr,
            "tokens": sum(b["tokens"] for b in fr.values()),
            "usd": round(sum(b["usd"] for b in fr.values()), 4),
            "by_label": dict(sorted(fr.items())),
            "simulated_supplier_calls_not_counted": sim,
        },
        "sie_share_of_steps": round(n_sie / (n_sie + n_fr), 3) if n_sie + n_fr else None,
    }


def main(session_dir: str, out: str | None = None) -> int:
    d = build(Path(session_dir))
    txt = json.dumps(d, indent=2, ensure_ascii=False)
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(txt + "\n")
    print(txt, file=sys.stdout)
    return 0
