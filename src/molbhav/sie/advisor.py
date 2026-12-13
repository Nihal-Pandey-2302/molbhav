"""SIE's model advisor (`recommend`, read-only, non-billable) next to the models Molbhav runs (FS20).
`molbhav sie advisor` asks, for each task family we use, which model SIE recommends (fast / best, with the basis: ranked,
curated or no_evidence, and for Hindi/Marathi when SIE compared the family in that language), and sets it next to our pick.
A difference is a finding, not an error: we measured our picks on our own dev data. Output: bench/results/sie-advisor-<date>/results.json."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

# task family -> (what Molbhav uses it for, the model we run)
OURS = {
    "rerank": ("item matching, second stage", "BAAI/bge-reranker-v2-m3"),
    "search": ("item matching, first stage / purchase memory", "BAAI/bge-m3"),
    "multi-vector": ("matching experiment (kept dense)", "BAAI/bge-m3"),
    "named-entities": ("quote terms from a reply", "fastino/gliner2-large-v1"),
    "document-field-extraction": ("quote lines from text, PDFs", "google/gemma-4-31B-it"),
    "document-to-markdown": ("PDF reading", "docling"),
    "ocr": ("photo of a rate slip (live mode: LightOnOCR-3-4B on Serverless; local container: PaddleOCR-VL-1.5)", "lightonai/LightOnOCR-3-4B (live) / PaddlePaddle/PaddleOCR-VL-1.5 (local)"),
    "speech-to-text": ("voice notes, owner's spoken request", "openai/whisper-large-v3-turbo"),
    "guardrails": ("screen every message in and out", "google/gemma-4-31B-it"),
    "classify": ("reply intent", "knowledgator/gliclass-multilang-ultra"),
    "typed-decisions": ("decision guard (tried, not adopted)", "fastino/GLiNER2.5-Decide"),
    "chat": ("Purchases Ask wording, drafts", "google/gemma-4-31B-it"),
    "translation": ("not used: Gemma writes in the supplier's language", "-"),
}
LANGS = {"hi": "hi_IN", "mr": "mr_IN"}


def _pick(p) -> dict:
    g = lambda o, k: (o.get(k) if isinstance(o, dict) else getattr(o, k, None))
    out = {"basis": g(p, "basis")}
    for k in ("fast", "best"):
        v = g(p, k)
        out[k] = (g(v, "model") or g(v, "runtime_id") or str(v)) if v else None
        out[f"{k}_alias"] = g(v, "alias") if v else None
    return out


def run() -> dict:
    from sie_sdk import SIEClient

    from molbhav.sie import client as c

    key = c._load_dotenv_key()
    if not key:
        return {"error": "no SIE_API_KEY"}
    s = SIEClient("https://api.superlinked.com", api_key=key, timeout_s=30)
    rows = []
    for fam, (use, ours) in OURS.items():
        row = {"family": fam, "used_for": use, "ours": ours}
        try:
            row["recommended"] = _pick(s.recommend(fam))
            for lg, loc in LANGS.items():
                try:
                    r = _pick(s.recommend(fam, target_language=loc))
                    if r != row["recommended"]:
                        row[f"recommended_{lg}"] = r
                except Exception as e:  # noqa: BLE001  # no per-language evidence is normal
                    row.setdefault("language_notes", {})[lg] = type(e).__name__
        except Exception as e:  # noqa: BLE001
            row["error"] = f"{type(e).__name__}: {e}"[:160]
        rows.append(row)
    res = {"date": date.today().isoformat(), "families": rows}
    d = Path(f"bench/results/sie-advisor-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, indent=1, default=str))
    return res


def _short(m: str | None) -> str:
    return (m or "-").split("/")[-1]


def table(res: dict) -> str:
    out = ["| family | we use | SIE best | SIE fast | basis |", "|---|---|---|---|---|"]
    for r in res.get("families", []):
        rec = r.get("recommended") or {}
        out.append(f"| {r['family']} | {_short(r['ours'])} | {_short(rec.get('best'))} | {_short(rec.get('fast'))} | {rec.get('basis') or r.get('error', '-')} |")
    return "\n".join(out)


if __name__ == "__main__":
    print(table(run()))
