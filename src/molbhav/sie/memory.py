"""Memory search over the owner's past quote lines, purchase orders and supplier messages.

`MemoryIndex(root)` keeps records and their bge-m3 embeddings under `root` (records.jsonl plus
embeddings.npy; the live session passes its own folder, never a committed path). `search(query, k)`
embeds the query, takes the dense top candidates, reranks them with bge-reranker-v2-m3 and returns
`k` hits with both scores. A filter (kind, supplier, sku) narrows the pool before ranking. No
arithmetic on money happens here: a record carries the numbers it was made from in `meta`, and the
consumer (agent for a reference price, ship for the owner's "ask" box) uses those, not the text.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from molbhav.sie import Sie

EMBED = "BAAI/bge-m3"
RERANK = "BAAI/bge-reranker-v2-m3"
KINDS = ("quote_line", "purchase_order", "supplier_message")


@dataclass
class MemoryRecord:
    rec_id: str  # stable: "quote:<quote_line_id>", "po:<po_id>", "msg:<out_id or msg_id>"
    kind: str  # one of KINDS
    text: str  # what is embedded: one readable line, in the language of the source
    supplier_id: str | None = None
    sku: str | None = None
    ts: str | None = None  # ISO datetime
    meta: dict = field(default_factory=dict)  # the numbers and ids the text was made from


@dataclass
class MemoryHit:
    record: MemoryRecord
    dense: float  # cosine similarity to the query
    rerank: float | None = None  # reranker probability-like score (higher is better)


def quote_text(line: dict, supplier: str = "", sku_name: str = "", when: str = "") -> str:
    """One readable line for a quote line (a QuoteLine as a dict), for embedding."""
    parts = [
        f"Quote from {supplier or line.get('supplier_id', '?')}",
        sku_name or line.get("raw_item", ""),
    ]
    if line.get("rate") is not None:
        parts.append(f"{line['rate']:g} per {line.get('rate_unit') or '?'}")
    if line.get("gst_included") is not None:
        parts.append("GST included" if line["gst_included"] else "GST extra")
    if line.get("freight"):
        parts.append(f"freight {line['freight']}")
    if line.get("credit_days") is not None:
        parts.append(f"{line['credit_days']} days credit")
    if line.get("advance_pct"):
        parts.append(f"{line['advance_pct']:g}% advance")
    if when:
        parts.append(when)
    return ", ".join(p for p in parts if p)


class MemoryIndex:
    def __init__(self, root: Path | str, client: Sie | None = None):
        self.root = Path(root)
        self.s = client
        self.records: list[MemoryRecord] = []
        self.vecs = np.zeros((0, 1), dtype=np.float32)
        self._load()

    # -- storage ------------------------------------------------------------------------------
    def _load(self) -> None:
        rec, emb = self.root / "records.jsonl", self.root / "embeddings.npy"
        if rec.exists() and emb.exists():
            self.records = [
                MemoryRecord(**json.loads(ln)) for ln in rec.read_text().splitlines() if ln
            ]
            self.vecs = np.load(emb)

    def _save(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "records.jsonl").write_text(
            "\n".join(json.dumps(asdict(r), ensure_ascii=False) for r in self.records) + "\n"
        )
        np.save(self.root / "embeddings.npy", self.vecs)

    def __len__(self) -> int:
        return len(self.records)

    def _client(self) -> Sie:
        self.s = self.s or Sie()
        return self.s

    # -- writing ------------------------------------------------------------------------------
    def add(self, records: list[MemoryRecord]) -> int:
        """Add records, embedding only new or changed ones (same rec_id and text = no call).
        Returns how many were embedded."""
        have = {r.rec_id: (i, r.text) for i, r in enumerate(self.records)}
        fresh: list[MemoryRecord] = []
        for r in records:
            if r.kind not in KINDS:
                raise ValueError(f"unknown kind {r.kind!r}")
            if r.rec_id in have and have[r.rec_id][1] == r.text:
                self.records[have[r.rec_id][0]] = r  # same text: refresh the metadata only
            else:
                fresh.append(r)
        if not fresh:
            self._save() if records else None
            return 0
        res = self._client().encode(EMBED, [r.text for r in fresh], output_types=["dense"])
        m = np.array([x["dense"] for x in res], dtype=np.float32)
        m /= np.linalg.norm(m, axis=1, keepdims=True)
        if self.vecs.shape[0] == 0:
            self.vecs = np.zeros((0, m.shape[1]), dtype=np.float32)
        for r, v in zip(fresh, m, strict=True):
            if r.rec_id in have:  # text changed: replace in place
                i = have[r.rec_id][0]
                self.records[i], self.vecs[i] = r, v
            else:
                self.records.append(r)
                self.vecs = np.vstack([self.vecs, v])
        self._save()
        return len(fresh)

    # -- reading ------------------------------------------------------------------------------
    def search(
        self,
        query: str,
        k: int = 5,
        *,
        kind: str | None = None,
        supplier_id: str | None = None,
        sku: str | None = None,
        rerank_top: int = 20,
    ) -> list[MemoryHit]:
        pool = [
            i for i, r in enumerate(self.records)
            if (kind is None or r.kind == kind)
            and (supplier_id is None or r.supplier_id == supplier_id)
            and (sku is None or r.sku == sku)
        ]  # fmt: skip
        if not pool:
            return []
        q = np.asarray(
            self._client().encode(EMBED, query, output_types=["dense"], is_query=True)["dense"],
            dtype=np.float32,
        )
        sims = self.vecs[pool] @ (q / np.linalg.norm(q))
        order = np.argsort(-sims)[: max(k, rerank_top)]
        cand = [(pool[j], float(sims[j])) for j in order]
        scores = self._client().score(RERANK, query, [self.records[i].text for i, _ in cand])[
            "scores"
        ]
        rr = {int(e["item_id"]): float(e["score"]) for e in scores}
        hits = [MemoryHit(self.records[i], d, rr.get(n)) for n, (i, d) in enumerate(cand)]
        hits.sort(key=lambda h: (h.rerank if h.rerank is not None else -1e9, h.dense), reverse=True)
        return hits[:k]
