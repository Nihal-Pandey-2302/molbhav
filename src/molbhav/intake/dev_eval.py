"""I7: run intake, extraction and matching on world's labelled dev inputs; write per-format and
per-language accuracy to bench/results/intake-<date>/{results.json,SUMMARY.md}.

Dev labels only: world/scenarios/s00-labelled. The match threshold is tuned on these (grid in
`sweep`) and nothing here touches bench/holdout. Run: uv run python -m molbhav.intake.dev_eval
Options: --no-read  skip reading (use the label's transcript/slip_text/file text, isolating
extraction from reading errors), --only L01,L17
"""

from __future__ import annotations

import json
import sys
import time
from collections import defaultdict
from dataclasses import fields
from datetime import date
from pathlib import Path

from molbhav.contracts import InboundMessage, Item
from molbhav.intake.quotes import extract_quotes
from molbhav.intake.read import read_ex
from molbhav.intake.rules import AliasIndex
from molbhav.match import Matcher
from molbhav.sie import Sie

D = Path("world/scenarios/s00-labelled")
OUT = Path(f"bench/results/intake-{date.today().isoformat()}")
FIELDS = [
    "rate",
    "rate_unit",
    "qty",
    "qty_unit",
    "gst_included",
    "gst_rate",
    "freight",
    "freight_amount",
    "loading_amount",
    "advance_pct",
    "credit_days",
    "delivery_date",
    "valid_until",
    "brand",
    "grade",
]


def load_catalogue() -> list[Item]:
    known = {f.name for f in fields(Item)}
    return [
        Item(**{k: v for k, v in c.items() if k in known})
        for c in json.loads(Path("world/catalogue.json").read_text())
    ]


def same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) < 1e-6 * max(1.0, abs(b))
    return str(a).strip().lower() == str(b).strip().lower()


def main(argv: list[str]) -> None:
    no_read = "--no-read" in argv
    only = next((a.split("=", 1)[1].split(",") for a in argv if a.startswith("--only=")), None)
    manifest = {m["msg_id"]: m for m in json.loads((D / "inputs/manifest.json").read_text())}
    labels = json.loads((D / "labels.json").read_text())
    s = Sie(timeout_s=1800)
    catalogue = load_catalogue()
    index = AliasIndex(catalogue)
    matcher = Matcher(catalogue, s)
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for lab in labels:
        mid = lab["msg_id"]
        if only and mid not in only:
            continue
        m = InboundMessage(
            **{
                k: v
                for k, v in manifest[mid].items()
                if k in {f.name for f in fields(InboundMessage)}
            }
        )
        if m.raw_path:
            m.raw_path = str(D / "inputs" / Path(m.raw_path).name)
        row = {"msg_id": mid, "kind": lab["kind"], "lang": lab["lang"], "tags": lab.get("tags", [])}
        t0 = time.time()
        try:
            if no_read:
                src = (
                    lab.get("transcript")
                    or lab.get("slip_text")
                    or ((D / "inputs" / lab["file"]).read_text() if lab["kind"] == "text" else None)
                )
                m.text = "\n".join(src) if isinstance(src, list) else (src or m.raw_text)
            else:
                m, flags = read_ex(m, s)
                row["read_by"], row["n_number_flags"] = m.read_by, len(flags)
            row["text"], row["read_s"] = m.text, round(time.time() - t0, 1)
            ref = lab.get("transcript") or lab.get("slip_text")
            ref = "\n".join(ref) if isinstance(ref, list) else ref
            row["ref_text"] = ref
            t1 = time.time()
            pred = extract_quotes(m, catalogue, s, index)
            row["extract_s"] = round(time.time() - t1, 1)
            row["n_pred"], row["n_gold"] = len(pred), len(lab["lines"])
            fa = []
            for i, g in enumerate(lab["lines"]):
                p = pred[i] if i < len(pred) else None
                ask = set(lab.get("must_ask", []))
                for f in FIELDS:
                    gv = g.get(f)
                    pv = getattr(p, f, None) if p else None
                    fa.append(
                        {
                            "line": g["quote_line_id"],
                            "field": f,
                            "gold": gv,
                            "pred": pv,
                            "ok": same(pv, gv),
                            "must_ask": f in ask,
                            "wrong_nonnull": pv is not None and not same(pv, gv),
                        }
                    )
                mr = matcher.match(g["raw_item"])
                row.setdefault("match", []).append(
                    {
                        "raw_item": g["raw_item"],
                        "gold": g["sku"],
                        "pred": mr.sku,
                        "score": mr.score,
                        "margin": mr.margin,
                        "alts": mr.alternatives[:3],
                    }
                )
            row["fields"] = fa
        except Exception as e:  # noqa: BLE001 - record per-message failure, keep going
            row["error"] = f"{type(e).__name__}: {e}"[:300]
        rows.append(row)
        (OUT / "results.json").write_text(
            json.dumps(rows, ensure_ascii=False, indent=1, default=str)
        )
        print(mid, row.get("error", "ok"), flush=True)
    summarize(rows)


def summarize(rows: list[dict]) -> None:
    g: dict = defaultdict(
        lambda: {
            "msgs": 0,
            "fields": 0,
            "ok": 0,
            "wrong_nonnull": 0,
            "m_n": 0,
            "m_top1": 0,
            "m_ask": 0,
            "m_wrong": 0,
            "err": 0,
        }
    )
    for r in rows:
        for key in (("kind", r["kind"]), ("lang", r["lang"]), ("all", "all")):
            a = g[key]
            a["msgs"] += 1
            a["err"] += "error" in r
            for f in r.get("fields", []):
                if f["gold"] is None and f["pred"] is None:
                    continue  # nothing to read, nothing read
                a["fields"] += 1
                a["ok"] += f["ok"]
                a["wrong_nonnull"] += f["wrong_nonnull"]
            for mt in r.get("match", []):
                a["m_n"] += 1
                if mt["gold"] is None:
                    a["m_ask"] += mt["pred"] is None
                    a["m_wrong"] += mt["pred"] is not None
                elif mt["pred"] is None:
                    a["m_ask"] += 1
                else:
                    a["m_top1"] += mt["pred"] == mt["gold"]
                    a["m_wrong"] += mt["pred"] != mt["gold"]
    L = [
        "# Intake dev accuracy (world s00-labelled, 21 inputs)",
        "",
        "Generated by `molbhav.intake.dev_eval`; data in results.json. Field accuracy counts fields",
        "where gold or prediction is non-null. `wrong` = a value was read but differs from gold.",
        "",
        "| group | msgs | errors | field acc | wrong values | match top1 | match ask | match wrong |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for (k, v), a in sorted(g.items()):
        pct = lambda x, n: f"{x}/{n} ({100 * x / n:.0f}%)" if n else "-"
        L.append(
            f"| {k}={v} | {a['msgs']} | {a['err']} | {pct(a['ok'], a['fields'])} | "
            f"{a['wrong_nonnull']} | {pct(a['m_top1'], a['m_n'])} | {pct(a['m_ask'], a['m_n'])} | "
            f"{pct(a['m_wrong'], a['m_n'])} |"
        )
    (OUT / "SUMMARY.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1:])
