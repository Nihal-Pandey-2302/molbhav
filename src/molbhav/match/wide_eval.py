"""Near-sibling matching on the wide catalogue (dev set `wide_dev`): top-1 accuracy on mentions that name one item, and the
share of under-specified mentions answered with the right candidates and the missing attribute (an ask) instead of a
guess. `python -m molbhav.match.wide_eval [--out bench/results/wide-match-<date>-<tag>]`. Dev only.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("MOLBHAV_SIE_MODE", "live")
os.environ.setdefault("MOLBHAV_EMBED_CACHE", "bench/cache/embeddings")


def main(argv: list[str]) -> int:
    from molbhav.contracts import Item, from_json
    from molbhav.match.match import Matcher
    from molbhav.match.wide_dev import rows

    raw = json.loads(Path("world/wide/catalogue.json").read_text())
    cat = [from_json(Item, json.dumps(x)) for x in (raw.get("items", raw) if isinstance(raw, dict) else raw)]
    m = Matcher(cat)
    if "--rerank" in argv:  # an advisor alternative served on Serverless only (FS20): swap the reranker, keep everything else
        from sie_sdk import Item as SItem
        from sie_sdk import SIEClient

        import molbhav.match.match as mm
        from molbhav.sie import client as c

        model = argv[argv.index("--rerank") + 1]
        sdk = SIEClient("https://api.superlinked.com", api_key=c._load_dotenv_key(), timeout_s=60)
        base = m.s

        class _Alt:
            def score(self, _m, q, texts):
                r = sdk.score(model, SItem(text=q), [SItem(text=t) for t in texts])
                return {"scores": [{"item_id": str(int(str(e["item_id"]).split("-")[-1])), "score": e["score"]} for e in r["scores"]]}

            def __getattr__(self, k):
                return getattr(base, k)

        m.s = _Alt()
        mm.RERANK = model
    tag = argv[argv.index("--tag") + 1] if "--tag" in argv else "run"
    res = []
    for r in rows():
        t = time.time()
        mr = m.match(r["text"])
        alts = [a["sku"] for a in mr.alternatives]
        if "sku" in r:
            kind = "right" if mr.sku == r["sku"] else "wrong" if mr.sku else ("asked_with_it" if r["sku"] in alts[:3] else "asked_without_it")
        else:
            fam = set(r["family"])
            asked = mr.sku is None and fam <= set(alts[: len(fam) + 2])
            kind = "asked_right" if asked else "guessed" if mr.sku else "asked_wrong_candidates"
        res.append({**r, "got": mr.sku, "kind": kind, "alts": alts[:5], "reason": mr.reason, "s": round(time.time() - t, 2)})
    definite = [x for x in res if "sku" in x]
    amb = [x for x in res if "family" in x]
    summ = {"definite": len(definite), "top1": sum(x["kind"] == "right" for x in definite) / len(definite),
            "wrong_sku": sum(x["kind"] == "wrong" for x in definite), "no_match": sum(x["kind"].startswith("asked") for x in definite),
            "no_match_but_right_in_top3": sum(x["kind"] == "asked_with_it" for x in definite),
            "ambiguous": len(amb), "asked_with_right_candidates": sum(x["kind"] == "asked_right" for x in amb),
            "guessed": sum(x["kind"] == "guessed" for x in amb)}  # fmt: skip
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else Path(f"bench/results/wide-match-{time.strftime('%Y-%m-%d')}-{tag}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps({"summary": summ, "rows": res}, ensure_ascii=False, indent=1))
    print(json.dumps(summ, indent=1))
    for x in res:
        if x["kind"] in ("wrong", "asked_without_it", "asked_with_it", "guessed", "asked_wrong_candidates"):
            print(" ", x["kind"], "|", x["text"], "->", x["got"], "| want", x.get("sku") or x.get("family"), "|", x["reason"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
