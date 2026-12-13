"""FS19: every slip/PDF the demo and the judges use, read through the live path. For each file: the lines read, the fields
a quote needs (rate, unit, GST, freight, qty), evidence-span presence, and the label's value where a label exists.
Output: bench/results/fs19-<date>/{results.json,SUMMARY.md}. Run: uv run python -m molbhav.intake.fs19_check"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import sys
from datetime import date
from pathlib import Path

CHECK = ("rate", "rate_unit", "gst_included", "gst_rate", "freight", "qty")
OUT = Path(f"bench/results/fs19-{date.today().isoformat()}")
if "--tag" in sys.argv:
    OUT = Path(f"bench/results/fs19-{date.today().isoformat()}-{sys.argv[sys.argv.index('--tag') + 1]}")


def inventory() -> list[dict]:
    seen: dict[str, dict] = {}
    labels: dict[str, dict] = {}
    for lf in Path("world/scenarios").glob("*/labels.json"):
        if lf.parent.name in ("media-dev", "injection-dev", "guard-labelled"):
            continue
        for row in json.loads(lf.read_text()):
            labels[row["msg_id"]] = row
        for f in sorted((lf.parent / "inputs").glob("*")):
            if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".pdf"):
                seen[hashlib.sha1(f.read_bytes()).hexdigest()] = {"file": str(f), "set": f"scenario:{lf.parent.name}", "msg_id": f.stem}
    for f in sorted(Path("world/cache").glob("judge-sim-*/media/*")):
        if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".pdf"):
            seen.setdefault(hashlib.sha1(f.read_bytes()).hexdigest(), {"file": str(f), "set": f"judge-sim:{f.parent.parent.name}", "msg_id": f.stem})
    for r in seen.values():
        r["label"] = (labels.get(r["msg_id"]) or {}).get("lines")
    return list(seen.values())


def main(argv: list[str]) -> int:
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    from molbhav.contracts import InboundMessage, Item, from_json
    from molbhav.intake.quotes import extract_quotes

    rd = importlib.import_module("molbhav.intake.read")
    c = json.loads(Path("world/catalogue.json").read_text())
    cat = [from_json(Item, json.dumps(i)) for i in (c["items"] if isinstance(c, dict) else c)]
    rows = []
    inv = inventory()
    if "--demo" in argv:  # the demo scenarios, the judge-sim media and the rehearsal slips only
        inv = [r for r in inv if r["set"].startswith(("scenario:demo", "judge-sim"))]
    for r in inv:
        kind = "pdf" if r["file"].endswith(".pdf") else "photo"
        m = InboundMessage(r["msg_id"], "t", "S00", "2026-12-13T10:00:00", kind, raw_path=r["file"], lang=None)  # type: ignore[arg-type]
        try:
            rm = rd.read(m, lang_hint=None)
            lines = extract_quotes(rm, cat)
        except Exception as e:  # noqa: BLE001
            rows.append({**r, "error": f"{type(e).__name__}: {e}"[:200]})
            continue
        got = [{k: getattr(q, k, None) for k in ("raw_item", "sku", *CHECK)} | {"evidence": sorted((k, (v or {}).get("evidence") is not None) for k, v in q.spans.items() if k in ("rate", "gst_included", "freight")), "fuzzy": (q.spans.get("_fuzzy") or {}).get("fields")} for q in lines]  # fmt: skip
        rows.append({**r, "text": rm.text, "read_by": rm.read_by, "got": got})
        print(r["set"], r["file"].split("/")[-1], len(got), flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
