"""FS35: the "Models, chosen with SIE" panel as one generated JSON: task -> SIE's recommendation -> our choice -> our measured result ->
adopted or not. Regenerate: `uv run python -m molbhav.sie.advisor_panel` (reads the advisor, extract, guard, latency and match result
files; every number is read from them). Output: bench/results/sie-advisor-panel/models.json (a stable path ship can read)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

D = "2026-12-14"


def J(p: str):
    return json.loads(Path(p).read_text())


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def build() -> dict:
    adv = {r["family"]: r for r in J(f"bench/results/sie-advisor-{D}/results.json")["families"]}
    gx, gq = J(f"bench/results/advisor-extract-{D}/results.json"), J(f"bench/results/advisor-guard-{D}/results.json")
    lat, wq = J(f"bench/results/advisor-latency-{D}/results.json"), J(f"bench/results/wide-match-{D}-advisor-qwen4b/results.json")["summary"]
    dec, hyb = J("bench/results/decide-2026-12-13/results.json"), J("bench/results/hybrid-2026-12-13/results.json")
    g5 = gq["bad_good_blocked_by_threshold"]["0.5"]
    bad = sum(1 for r in dec["rows"] if r["label"] == "bad")
    sweep = dec["sweep_bad_good_blocked"]
    sys_one = max(((t, v) for t, v in sweep.items() if v[1] <= 1), key=lambda tv: tv[1][0])[1][0]
    tr = J("bench/results/translate-2026-12-14/results.json")["models"]
    tn = lambda m: f"{tr[m]['pass_all_checks']}/{tr[m]['of']}"
    measured = {
        "translation": ("not_adopted", f"Tried and measured, not adopted: on {tr['gemma-4-31B-it']['of']} Hindi/Marathi dev texts, translations that kept every number and the GST wording: madlad400-3b-mt {tn('madlad400-3b-mt')}, Hy-MT2-1.8B {tn('Hy-MT2-1.8B')}, Gemma-4-31B-it {tn('gemma-4-31B-it')} (bar: 90%). Replies are written in the supplier's language by Gemma and checked in code.", ["bench/results/translate-2026-12-14"]),
        "rerank": ("adopted_setting", f"Qwen3-Reranker-4B ties bge-reranker-v2-m3 on the wide catalogue ({pct(wq['top1'])} top-1, {wq['wrong_sku']} wrong picks); at 3 requests at once {lat['rerank_qwen3_4b_serverless']['three_at_once_s']['p50']} s vs {lat['rerank_bge_local']['three_at_once_s']['p50']} s. On with SIE_SERVERLESS_SUBSTITUTES=rerank.", [f"bench/results/wide-match-{D}-advisor-qwen4b", f"bench/results/advisor-latency-{D}"]),
        "document-field-extraction": ("not_adopted", f"Qwen3.8-27B got {pct(gx['alt']['fields'])} of fields and {pct(gx['alt']['rates'])} of rates on {gx['n']} labelled texts; Gemma-4-31B-it {pct(gx['gemma']['fields'])} and {pct(gx['gemma']['rates'])}; solo p50 {lat['qwen3.8_extract']['solo_s']['p50']} s vs {lat['gemma_extract']['solo_s']['p50']} s.", [f"bench/results/advisor-extract-{D}"]),
        "chat": ("not_adopted", "Same Qwen3.8-27B result as extraction; Gemma-4-31B-it stays for drafts and Ask wording.", [f"bench/results/advisor-extract-{D}"]),
        "guardrails": ("not_adopted", f"gliguard-300M caught {g5[0]} of {gq['n_bad']} bad messages and blocked {g5[1]} of {gq['n_good']} good ones (p50 {gq['p50_s']} s): too weak to sit in front of the Gemma guard.", [f"bench/results/advisor-guard-{D}"]),
        "typed-decisions": ("not_adopted", f"System One (GLiNER2.5-Decide) as a guard caught {sys_one} of {bad} bad messages with at most 1 good blocked.", ["bench/results/decide-2026-12-13"]),
        "multi-vector": ("kept_ours", f"SIE recommends bge-m3 itself; we use its dense output and tested adding the multivector output: top-1 dense {pct(hyb['top1']['dense'])}, dense+multivector {pct(hyb['top1']['dense+multivector'])}: within noise, dense kept.", ["bench/results/hybrid-2026-12-13"]),
        "search": ("kept_ours", f"bge-m3 dense: top-1 {pct(hyb['top1']['dense'])} on {hyb['mentions']} mentions before rerank; the advisor's fast pick was not measured.", ["bench/results/hybrid-2026-12-13"]),
        "ocr": ("adopted_default_live", "SIE's ocr pick is LightOnOCR-2-1B. In live mode we run LightOnOCR-3-4B (the newer, larger release of the same family) on Serverless: it read more numbers than PaddleOCR-VL on our dev slips; the local container keeps PaddleOCR-VL.", ["bench/results/fs19-2026-12-13-after2"]),
    }
    rows = []
    for fam, r in adv.items():
        rec = r.get("recommended") or {}
        same = (rec.get("best") or "").split("/")[-1] == r["ours"].split("/")[-1]
        status, result, ev = measured.get(fam, ("matches_sie", "SIE recommends the model we already run.", []) if same else ("not_tested", "Not measured: no change planned.", []))
        rows.append({"task": fam, "used_for": r["used_for"], "sie_best": rec.get("best"), "sie_fast": rec.get("fast"), "basis": rec.get("basis"), "ours": r["ours"], "status": status, "measured": result, "evidence": ev})
    return {"generated": date.today().isoformat(), "source": "molbhav sie advisor + dev measurements", "rows": rows}


def main() -> int:
    out = Path("bench/results/sie-advisor-panel")
    out.mkdir(parents=True, exist_ok=True)
    (out / "models.json").write_text(json.dumps(build(), indent=1, ensure_ascii=False))
    print(out / "models.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
