"""FS17: every live reader on world/scenarios/media-dev (48 synthetic carriers: voice, photo, scanned PDF; hi, mr,
hinglish, en; noise, crumple, forwarded scans). Live reads (Whisper / LightOnOCR / page OCR on Serverless), then two
extractors: rules-first `extract_quotes` and Gemma-4-31B-it `extract_text` (grounded). Per field of each label:
correct, wrong (a value that differs), missing (null where the label has a value), invented (a value where the label
has none). Per carrier and language. Dev data: fixes may be tuned on it. Writes bench/results/media-dev-<date>/.
`SIE_STOP_USD=5 uv run python -m molbhav.intake.media_dev_eval [--ids X001,X002]`
"""

from __future__ import annotations

import importlib
import json
import os
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

os.environ.setdefault("MOLBHAV_SIE_MODE", "live")
os.environ.setdefault("MOLBHAV_READ_STRICT", "0")
ROOT = Path("world/scenarios/media-dev")
FIELDS = ("rate", "qty", "gst_included", "gst_rate", "freight", "credit_days", "advance_pct", "freight_amount")


def _same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(float(a) - float(b)) <= max(0.01, abs(float(b)) * 1e-6)
    return a == b


def _freight(v):
    if v in ("included", "extra", "none", "unclear", None):
        return v
    return str(v).lower()


def score(label: dict, pred: dict | None) -> dict:
    out = {}
    for f in FIELDS:
        want = label.get(f)
        got = None if pred is None else pred.get(f)
        if f == "freight":
            got = _freight(got)
        if want is None and got is None:
            continue
        out[f] = "correct" if (want is not None and got is not None and _same(got, want)) else "invented" if want is None else "missing" if got is None else "wrong"
    return out


def pick(lines: list[dict], truth_rate) -> dict | None:
    if not lines:
        return None
    return min(lines, key=lambda x: 0 if _same(x.get("rate"), truth_rate) else 1)


def run_one(L: dict, cat) -> dict:
    from molbhav.contracts import InboundMessage

    read = importlib.import_module("molbhav.intake.read").read
    msg = InboundMessage(L["msg_id"], "t", L["supplier_id"], "2026-12-14T00:00:00", L["kind"], raw_path=str(ROOT / "inputs" / L["file"]), lang=L["lang"])
    row = {"id": L["msg_id"], "kind": L["kind"], "lang": L["lang"], "condition": L.get("condition"), "label": L["lines"][0]}
    try:
        rm = read(msg, lang_hint=L["lang"])
    except Exception as e:  # noqa: BLE001
        return row | {"read_error": f"{type(e).__name__}: {str(e)[:100]}"}
    text = rm.text or ""
    row["text"] = text[:600]
    truth = L["lines"][0].get("rate")
    try:
        from molbhav.intake.quotes import extract_quotes

        rules = [{k: getattr(q, k, None) for k in FIELDS} | {"fuzzy": bool(q.spans.get("_fuzzy"))} for q in extract_quotes(rm, cat)]
        row["rules"] = score(L["lines"][0], pick(rules, truth))
    except Exception as e:  # noqa: BLE001
        row["rules_error"] = f"{type(e).__name__}: {str(e)[:100]}"
    try:
        from molbhav.intake.gemma_extract import extract_text

        lines, dropped = extract_text(text)
        row["gemma"] = score(L["lines"][0], pick(lines, truth))
        row["gemma_dropped"] = [d["field"] for d in dropped]
    except Exception as e:  # noqa: BLE001
        row["gemma_error"] = f"{type(e).__name__}: {str(e)[:100]}"
    return row


def tally(rows: list[dict], reader: str, key) -> dict:
    d: dict = defaultdict(lambda: defaultdict(int))
    for r in rows:
        for v in (r.get(reader) or {}).values():
            d[key(r)][v] += 1
            d[key(r)]["fields"] += 1
    return {k: {**dict(v), "accuracy": round(v["correct"] / v["fields"], 3)} for k, v in sorted(d.items())}


def main(argv: list[str]) -> int:
    from molbhav.contracts import Item, from_json

    cat = [from_json(Item, json.dumps(x)) for x in (lambda c: c.get("items", c) if isinstance(c, dict) else c)(json.loads(Path("world/catalogue.json").read_text()))]  # noqa: PLC3002 CI lint: behaviour-neutral, 2026-12-19
    labels = json.loads((ROOT / "labels.json").read_text())
    ids = set(argv[argv.index("--ids") + 1].split(",")) if "--ids" in argv else None
    labels = [x for x in labels if not ids or x["msg_id"] in ids]
    with ThreadPoolExecutor(3) as ex:
        rows = list(ex.map(lambda L: run_one(L, cat), labels))
    out = Path(f"bench/results/media-dev-{date.today().isoformat()}")
    out.mkdir(parents=True, exist_ok=True)
    summ = {"n": len(rows), "unread": [r["id"] for r in rows if "read_error" in r]}
    for rd in ("rules", "gemma"):
        summ[rd] = {"overall": tally(rows, rd, lambda r: "all")["all"] if any(r.get(rd) for r in rows) else {},
                    "by_kind": tally(rows, rd, lambda r: r["kind"]), "by_lang": tally(rows, rd, lambda r: r["lang"]),
                    "by_kind_lang": tally(rows, rd, lambda r: f"{r['kind']}/{r['lang']}")}  # fmt: skip
    (out / "results.json").write_text(json.dumps({"summary": summ, "rows": rows}, indent=1, ensure_ascii=False, default=str))
    print(json.dumps(summ, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
