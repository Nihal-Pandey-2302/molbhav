"""Supplier discovery: rank the owner's suppliers for a request, with a reason made from records.

`discover(query, world, stock=...)`:
  1. Each supplier becomes one text: name, city, language, the items they stock (names) and the items the
     owner has bought from them (history, with counts). bge-m3 embeds these once (cached per text).
  2. The request is embedded; the dense top `rerank_top` go to bge-reranker-v2-m3; the reranker score orders them.
  3. The reason is built in Python from the same records, never by a model: "bought 12 mm Fe500D from you 4 times
     (last 2026-11-20), stocks 10-16 mm bars, 92% on time". Suppliers that neither stock nor ever sold an
     item of the request are ranked by score but flagged `stocks_request: false`.
`stock` is {sku: [supplier_id]} (the console's `sellers_by_sku`), passed in so this module reads no simulator
file. Without it only purchase history counts as stock.
Setting for the console: MOLBHAV_DISCOVERY=on (ship wires it); the static stock filter stays the default.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import numpy as np

from molbhav.sie import Sie

EMBED = "BAAI/bge-m3"
RERANK = "BAAI/bge-reranker-v2-m3"


def enabled() -> bool:
    return os.environ.get("MOLBHAV_DISCOVERY", "off") == "on"


def _load(p: Path, default):
    return json.loads(p.read_text()) if p.exists() else default


def _cache_dir() -> Path:
    d = Path(os.environ.get("MOLBHAV_DISCOVER_CACHE", Path.home() / ".cache" / "molbhav" / "discover"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _embed(s: Sie, texts: list[str], is_query: bool = False) -> np.ndarray:
    """Normalised bge-m3 vectors; document vectors are cached by text hash."""
    out: list[np.ndarray | None] = []
    need: list[int] = []
    for i, t in enumerate(texts):
        f = _cache_dir() / (hashlib.sha256(t.encode()).hexdigest()[:24] + ".npy")
        if not is_query and f.exists():
            out.append(np.load(f))
        else:
            out.append(None)
            need.append(i)
    if need:
        res = s.encode(EMBED, [texts[i] for i in need], output_types=["dense"], **({"is_query": True} if is_query else {}))
        for i, r in zip(need, res, strict=True):
            v = np.array(r["dense"], dtype=np.float32)
            v /= np.linalg.norm(v)
            out[i] = v
            if not is_query:
                np.save(_cache_dir() / (hashlib.sha256(texts[i].encode()).hexdigest()[:24] + ".npy"), v)
    return np.vstack(out)


def supplier_docs(world: Path, stock: dict[str, list[str]] | None = None) -> list[dict]:
    cat = _load(world / "catalogue.json", [])
    cat = cat.get("items", cat) if isinstance(cat, dict) else cat
    names = {i["sku"]: i["name"] for i in cat}
    sup = _load(world / "suppliers.json", [])
    hist = _load(world / "history.json", [])
    stocks: dict[str, set[str]] = {}
    for sku, sids in (stock or {}).items():
        for sid in sids:
            stocks.setdefault(sid, set()).add(sku)
    bought: dict[str, dict[str, dict]] = {}
    for o in hist:
        for ln in o.get("lines", []):
            b = bought.setdefault(o["supplier_id"], {}).setdefault(ln["sku"], {"n": 0, "last": ""})
            b["n"] += 1
            b["last"] = max(b["last"], o.get("date", ""))
    docs = []
    for s in sup:
        sid = s["supplier_id"]
        stk = sorted(stocks.get(sid, set()) | set(bought.get(sid, {})))
        text = (f"{s['name']}, {s.get('city', '')}. Speaks {s.get('lang', '')}. Sells: "
                + "; ".join(names.get(k, k) for k in stk)
                + ". Bought by the owner: " + "; ".join(f"{names.get(k, k)} x{v['n']}" for k, v in sorted(bought.get(sid, {}).items())))  # fmt: skip
        docs.append({"supplier_id": sid, "name": s["name"], "text": text, "stock": sorted(stocks.get(sid, set())),
                     "bought": bought.get(sid, {}), "on_time_rate": s.get("on_time_rate"), "names": names})  # fmt: skip
    return docs


def match_skus(s: Sie, query: str, world: Path, k: int = 3, floor: float = 0.45) -> list[str]:
    """Catalogue items the request is about: bge-m3 cosine of the request to each item's name and aliases."""
    cat = _load(world / "catalogue.json", [])
    cat = cat.get("items", cat) if isinstance(cat, dict) else cat
    texts = [f"{i['name']} ({', '.join(i.get('aliases', [])[:6])})" for i in cat]
    sims = _embed(s, texts) @ _embed(s, [query], is_query=True)[0]
    order = np.argsort(-sims)[:k]
    return [cat[i]["sku"] for i in order if sims[i] >= floor]


def reason(doc: dict, skus: list[str]) -> str:
    names = doc["names"]
    bits = []
    for sku in skus:
        b = doc["bought"].get(sku)
        if b:
            bits.append(f"bought {names.get(sku, sku)} from them {b['n']} time{'s' if b['n'] != 1 else ''} (last {b['last']})")
    stocked = [names.get(k, k) for k in skus if k in doc["stock"]]
    if stocked and not bits:
        bits.append("stocks " + ", ".join(stocked))
    elif stocked:
        bits.append("stocks it")
    if not bits:
        bits.append("no record of the requested item")
    if doc.get("on_time_rate") is not None:
        bits.append(f"{doc['on_time_rate'] * 100:.0f}% on time")
    return ", ".join(bits)


def discover(query: str, world: Path, *, stock: dict[str, list[str]] | None = None, skus: list[str] | None = None,
             k: int = 8, rerank_top: int = 12, client: Sie | None = None) -> list[dict]:  # fmt: skip
    s = client or Sie()
    docs = supplier_docs(world, stock)
    if not docs:
        return []
    skus = skus if skus is not None else match_skus(s, query, world)
    qtext = query + (" " + " ".join(docs[0]["names"].get(x, x) for x in skus) if skus else "")
    sims = _embed(s, [d["text"] for d in docs]) @ _embed(s, [qtext], is_query=True)[0]
    top = list(np.argsort(-sims)[:rerank_top])
    sc = s.score(RERANK, qtext, [docs[i]["text"] for i in top])["scores"]
    scores = {top[int(e["item_id"])]: float(e["score"]) for e in sc}
    def key(i: int):  # the reranker saturates near 1.0: ties go to who has sold it to the owner most, then on-time rate
        d = docs[i]
        has = any(x in d["stock"] or x in d["bought"] for x in skus) if skus else True
        n = sum(d["bought"].get(x, {}).get("n", 0) for x in skus)
        return (has, round(scores.get(i, 0.0), 2), n, d.get("on_time_rate") or 0.0)

    ranked = sorted(top, key=key, reverse=True)[:k]
    return [{"supplier_id": docs[i]["supplier_id"], "name": docs[i]["name"], "score": round(scores.get(i, 0.0), 3),
             "dense": round(float(sims[i]), 3), "reason": reason(docs[i], skus),
             "stocks_request": any(x in docs[i]["stock"] or x in docs[i]["bought"] for x in skus) if skus else None,
             "items": skus} for i in ranked]  # fmt: skip
