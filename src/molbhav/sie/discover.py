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


# Approximate centres (lat, lon) of the localities the world's suppliers and sites are in. Distance is plain
# great-circle arithmetic in code; the table is the only input, so the ranking can be explained line by line.
PLACES = {
    "hadapsar": (18.5089, 73.9259), "phursungi": (18.4733, 73.9486), "wanowrie": (18.4846, 73.8973),
    "katraj": (18.4575, 73.8677), "bhosari": (18.6298, 73.8478), "chakan": (18.7603, 73.8630),
    "pimpri": (18.6279, 73.8009), "chinchwad": (18.6298, 73.8000), "pune": (18.5204, 73.8567),
    "turbhe": (19.0770, 73.0200), "navi mumbai": (19.0330, 73.0297), "vashi": (19.0745, 72.9980),
    "mumbai": (19.0760, 72.8777), "kharadi": (18.5515, 73.9348), "wagholi": (18.5793, 73.9808),
    "magarpatta": (18.5130, 73.9290), "kondhwa": (18.4637, 73.8935), "baner": (18.5590, 73.7868),
    "hinjewadi": (18.5912, 73.7389), "talegaon": (18.7355, 73.6760),
}  # fmt: skip


def _place(text: str) -> tuple[float, float] | None:
    """The most specific known locality named in `text` (longest name wins)."""
    low = (text or "").lower()
    best = max((n for n in PLACES if n in low), key=len, default=None)
    return PLACES[best] if best else None


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    from math import asin, cos, radians, sin, sqrt

    (la1, lo1), (la2, lo2) = a, b
    h = (
        sin(radians(la2 - la1) / 2) ** 2
        + cos(radians(la1)) * cos(radians(la2)) * sin(radians(lo2 - lo1) / 2) ** 2
    )
    return 2 * 6371 * asin(sqrt(h))


def site_point(
    query: str, world: Path, site: str | None = None
) -> tuple[str, tuple[float, float]] | None:
    """Where the goods go: `site`, else a locality in the request text, else the buyer's site address."""
    for text in (
        site,
        query,
        _load(world / "buyer.json", {}).get("site_address"),
        _load(world / "buyer.json", {}).get("city"),
    ):
        p = _place(text or "")
        if p:
            low = (text or "").lower()
            return max((n for n in PLACES if n in low), key=len).title(), p
    return None


def enabled() -> bool:
    return os.environ.get("MOLBHAV_DISCOVERY", "off") == "on"


def _load(p: Path, default):
    return json.loads(p.read_text()) if p.exists() else default


def _cache_dir() -> Path:
    d = Path(
        os.environ.get("MOLBHAV_DISCOVER_CACHE", Path.home() / ".cache" / "molbhav" / "discover")
    )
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
        res = s.encode(
            EMBED,
            [texts[i] for i in need],
            output_types=["dense"],
            **({"is_query": True} if is_query else {}),
        )
        for i, r in zip(need, res, strict=True):
            v = np.array(r["dense"], dtype=np.float32)
            v /= np.linalg.norm(v)
            out[i] = v
            if not is_query:
                np.save(
                    _cache_dir() / (hashlib.sha256(texts[i].encode()).hexdigest()[:24] + ".npy"), v
                )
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
        docs.append({"supplier_id": sid, "name": s["name"], "text": text, "city": s.get("city", ""), "past_orders": s.get("past_orders"),
                     "orders_of_owner": sum(v["n"] for v in bought.get(sid, {}).values()), "stock": sorted(stocks.get(sid, set())),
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


def reason(doc: dict, skus: list[str], site: tuple[str, float] | None = None) -> str:
    """The deciding facts, in the order they decide: where they are against the site, what they stock, the
    owner's history with them, on-time share. Built from records only."""
    names = doc["names"]
    bits = []
    if site:
        name, d = site
        loc = doc["city"].split("(")[-1].rstrip(")") if "(" in doc["city"] else doc["city"]
        bits.append(
            f"{loc}, " + ("same area as the site" if d <= 8 else f"{d:.0f} km from the {name} site")
        )
    if site and doc["orders_of_owner"]:
        bits.append(f"{doc['orders_of_owner']} past orders")
    for sku in skus:
        b = doc["bought"].get(sku)
        if b:
            bits.append(
                f"bought {names.get(sku, sku)} from them {b['n']} time{'s' if b['n'] != 1 else ''} (last {b['last']})"
            )
    stocked = [names.get(k, k) for k in skus if k in doc["stock"]]
    bits = (
        [b for b in bits if not b.startswith("bought ")] if site else bits
    )  # the order count above covers it
    if stocked:
        bits.append("stocks " + ", ".join(stocked) if len(bits) < 2 else "stocks it")
    if not any(b.startswith(("stocks", "bought")) for b in bits):
        bits.append("no record of the requested item")
    if doc.get("on_time_rate") is not None:
        bits.append(f"{doc['on_time_rate'] * 100:.0f}% on time")
    return ", ".join(bits)


def discover(query: str, world: Path, *, stock: dict[str, list[str]] | None = None, skus: list[str] | None = None,
             k: int = 8, rerank_top: int = 12, client: Sie | None = None, site: str | None = None) -> list[dict]:  # fmt: skip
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
    where = site_point(query, world, site)

    def dist(i: int) -> float | None:
        p = _place(docs[i]["city"])
        return None if where is None or p is None else km(where[1], p)

    def key(i: int):
        """Item fit first, then how close to the site (10 km bands: a Hadapsar yard beats a Vashi one), then the
        owner's history with them (orders of the requested items, else any), on-time share; the reranker's
        score (it saturates near 1.0) only breaks what the facts leave tied."""
        d = docs[i]
        has = any(x in d["stock"] or x in d["bought"] for x in skus) if skus else True
        n = sum(d["bought"].get(x, {}).get("n", 0) for x in skus) or d["orders_of_owner"] * 0.01
        dd = dist(i)
        band = 99 if dd is None else int(dd // 10)
        return (has, -band, n, d.get("on_time_rate") or 0.0, round(scores.get(i, 0.0), 2))

    ranked = sorted(top, key=key, reverse=True)[:k]
    return [{"supplier_id": docs[i]["supplier_id"], "name": docs[i]["name"], "score": round(scores.get(i, 0.0), 3),
             "dense": round(float(sims[i]), 3), "distance_km": None if dist(i) is None else round(dist(i), 1),
             "reason": reason(docs[i], skus, None if where is None or dist(i) is None else (where[0], dist(i))),
             "stocks_request": any(x in docs[i]["stock"] or x in docs[i]["bought"] for x in skus) if skus else None,
             "items": skus} for i in ranked]  # fmt: skip
