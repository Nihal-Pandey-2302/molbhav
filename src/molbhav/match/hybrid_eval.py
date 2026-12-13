"""FS20: does bge-m3's sparse and multivector (ColBERT-style) output help item matching beyond the dense vector we use?
Top-1 of each signal alone and blended, over the definite mentions of the wide dev set, no reranker and no attribute fit
(so the signals are compared on their own). Output: bench/results/hybrid-<date>/results.json. Dev only."""

from __future__ import annotations

import json
import os
import sys
from datetime import date
from pathlib import Path

import numpy as np

os.environ.setdefault("MOLBHAV_SIE_MODE", "live")


def sparse_dot(a, b) -> float:
    ia, va = np.asarray(a["indices"]), np.asarray(a["values"])
    ib, vb = np.asarray(b["indices"]), np.asarray(b["values"])
    common, xa, xb = np.intersect1d(ia, ib, return_indices=True)
    return float(np.dot(va[xa], vb[xb])) if len(common) else 0.0


def maxsim(q: np.ndarray, d: np.ndarray) -> float:
    q = q / (np.linalg.norm(q, axis=1, keepdims=True) + 1e-9)
    d = d / (np.linalg.norm(d, axis=1, keepdims=True) + 1e-9)
    return float((q @ d.T).max(axis=1).mean())


def main(argv: list[str]) -> int:
    from molbhav.match.wide_dev import rows
    from molbhav.sie import Sie

    s = Sie()
    raw = json.loads(Path("world/wide/catalogue.json").read_text())
    items = raw.get("items", raw) if isinstance(raw, dict) else raw
    docs = [(i["sku"], t) for i in items for t in [i["name"], *i.get("aliases", [])]]
    ot = ["dense", "sparse", "multivector"]

    def enc(texts):
        out = []
        for k in range(0, len(texts), 16):
            out += s.encode("BAAI/bge-m3", texts[k : k + 16], output_types=ot)
        return out

    D = enc([t for _, t in docs])
    dd = np.array([r["dense"] for r in D], dtype=np.float32)
    dd /= np.linalg.norm(dd, axis=1, keepdims=True)
    defin = [r for r in rows() if "sku" in r]
    Q = enc([r["text"] for r in defin])
    sk = np.array([k for k, _ in docs])
    hits = {"dense": 0, "sparse": 0, "multivector": 0, "dense+sparse": 0, "dense+multivector": 0, "all3": 0}
    n = len(defin)
    for r, q in zip(defin, Q, strict=True):
        qd = np.array(q["dense"], dtype=np.float32)
        qd /= np.linalg.norm(qd)
        sc = {"dense": dd @ qd, "sparse": np.array([sparse_dot(q["sparse"], d["sparse"]) for d in D]), "multivector": np.array([maxsim(np.asarray(q["multivector"]), np.asarray(d["multivector"])) for d in D])}

        def z(x):
            return (x - x.mean()) / (x.std() + 1e-9)

        sc["dense+sparse"] = z(sc["dense"]) + z(sc["sparse"])
        sc["dense+multivector"] = z(sc["dense"]) + z(sc["multivector"])
        sc["all3"] = z(sc["dense"]) + z(sc["sparse"]) + z(sc["multivector"])
        for k, v in sc.items():
            hits[k] += sk[int(np.argmax(v))] == r["sku"]
    res = {k: round(v / n, 3) for k, v in hits.items()}
    print(n, res)
    d = Path(f"bench/results/hybrid-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps({"mentions": n, "docs": len(docs), "top1": res}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
