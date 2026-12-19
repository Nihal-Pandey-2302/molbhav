"""Real-input check: read publicly posted dealer rate lists and a news rate post through the real intake path
(read -> cascade reader -> fill_missing -> Matcher) and score against hand labels written first in
bench/results/real-quotes-2026-12-15/manifest.json. Inputs are third-party pages kept in the gitignored
bench/cache/real-quotes/inputs/; only URLs, dates and labels are committed.
`uv run python -m molbhav.sie.real_quotes [--out DIR]` (book SIE first; live mode, nice -n 10)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("MOLBHAV_SIE_MODE", "live")
os.environ.setdefault("MOLBHAV_READ_STRICT", "0")
OUT = Path("bench/results/real-quotes-2026-12-15")
INPUTS = Path("bench/cache/real-quotes/inputs")
NOT_STATED = (None, "unclear", "none")


def _num(a, b) -> bool:
    return isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(float(a) - float(b)) <= max(0.01, abs(float(b)) * 1e-6)


def pair(labels: list[dict], lines: list[dict]) -> tuple[list[tuple[dict, dict | None]], list[dict]]:
    left = list(lines)
    out = []
    for L in labels:
        hit = next((x for x in left if _num(x.get("rate"), L["rate"])), None)
        if hit is not None:
            left.remove(hit)
        out.append((L, hit))
    return out, left


def score_line(L: dict, got: dict | None, common: dict) -> dict:
    """Per field: correct | wrong | missing (label has it, reader doesn't) | invented (label has none, reader gives one)."""
    if got is None:
        return {"rate": "missing"}
    s = {"rate": "correct"}
    s["rate_unit"] = "correct" if got.get("rate_unit") == L["rate_unit"] else ("missing" if got.get("rate_unit") is None else "wrong")
    for f in ("gst_included", "gst_rate", "loading_amount"):
        want, v = common.get(f), got.get(f)
        if f == "gst_rate" and v is not None and v < 1:
            v = round(v * 100, 4)
        if want is None:
            if v not in NOT_STATED and not (f == "gst_included" and v is None):
                s[f] = "invented"
        else:
            s[f] = "correct" if v == want else ("missing" if v is None else "wrong")
    acc = common.get("freight_accept")
    v = got.get("freight")
    if acc is None:
        if v not in NOT_STATED:
            s["freight"] = "invented"
    else:
        s["freight"] = "correct" if v in acc else ("missing" if v in NOT_STATED else "wrong")
    return s


def match_verdict(L: dict, sku: str | None) -> str:
    acc = L["sku_accept"]
    if acc is None:
        return "correct_none" if sku is None else "false_match"
    if sku is None:
        return "asked"
    return "correct" if sku in acc else "wrong_sku"


def run_quote(q: dict, cat, matcher, reader) -> dict:
    from molbhav.contracts import InboundMessage
    from molbhav.intake.cascade import fill_missing
    from molbhav.intake.read import read

    f = INPUTS / q["file"]
    msg = InboundMessage(f"RQ-{q['id']}", "rq", f"real-{q['id']}", "2026-12-15T12:00:00", q["kind"], lang=q["lang"])
    if q["kind"] == "text":
        msg.raw_text = f.read_text()
    else:
        msg.raw_path = str(f.resolve())
    row: dict = {"id": q["id"], "kind": q["kind"], "lang": q["lang"], "what": q["what"], "n_labels": len(q["lines"])}
    try:
        rm = read(msg, lang_hint=q["lang"])
        lines = reader(msg)
        lines, filled = fill_missing(lines, rm, cat)  # noqa: RUF059 CI lint: behaviour-neutral, 2026-12-19
    except Exception as e:  # noqa: BLE001
        return row | {"error": f"{type(e).__name__}: {str(e)[:160]}"}
    row["answered_by"] = getattr(reader, "last", {}).get("answered_by")
    row["reasons"] = getattr(reader, "last", {}).get("reasons")
    row["read_chars"] = len(rm.text or "")
    row["extracted"] = [{k: ln.get(k) for k in ("raw_item", "rate", "rate_unit", "gst_included", "gst_rate", "freight", "loading_amount")} for ln in lines]
    paired, extra = pair(q["lines"], lines)
    row["extra_lines"] = [{k: x.get(k) for k in ("raw_item", "rate", "rate_unit")} for x in extra]
    row["lines"] = []
    for L, got in paired:
        r = {"item": L["item"], "rate": L["rate"], "got_item": None if got is None else got.get("raw_item"), "fields": score_line(L, got, q["common"])}
        if got is not None:
            m = matcher.match(got.get("raw_item") or L["item"])
            r["sku"], r["match_score"], r["match"] = m.sku, m.score, match_verdict(L, m.sku)
        row["lines"].append(r)
    return row


def summarise(rows: list[dict]) -> dict:
    tot: dict[str, int] = {}
    mt: dict[str, int] = {}
    inv_lines = 0
    for r in rows:
        inv_lines += len(r.get("extra_lines", []))
        for ln in r.get("lines", []):
            for v in ln["fields"].values():
                tot[v] = tot.get(v, 0) + 1
            if "match" in ln:
                mt[ln["match"]] = mt.get(ln["match"], 0) + 1
    n = sum(tot.values())
    return {"fields": tot, "fields_total": n, "field_accuracy": round(tot.get("correct", 0) / n, 3) if n else None, "match": mt, "extra_lines_total": inv_lines, "extra_with_rate": sum(1 for r in rows for x in r.get("extra_lines", []) if x.get("rate") is not None),
            "labelled_lines": sum(r["n_labels"] for r in rows), "errors": [r["id"] for r in rows if "error" in r]}


def write_summary(manifest: dict, rows: list[dict], summ: dict, out: Path) -> None:
    by = {q["id"]: q for q in manifest["quotes"]}
    L = ["# Real posted rate lists through the intake path", "",
         "Inputs are real, publicly posted dealer and news rate pages (captured 2026-12-15), not suppliers' quotation PDFs or hand-photographed slips; none came from IndiaMART or civilinfo. "  # noqa: ISC004 CI lint: behaviour-neutral, 2026-12-19
         "Hand labels in `manifest.json` were written before the run. Every figure below is computed by `src/molbhav/sie/real_quotes.py` from `results.json`. Page content is not committed (third-party licence).", "",
         f"Overall: {summ['fields'].get('correct', 0)} of {summ['fields_total']} labelled fields correct ({summ['field_accuracy']}); fields {summ['fields']}; catalogue match {summ['match']}; "  # noqa: ISC004 CI lint: behaviour-neutral, 2026-12-19
         f"extra lines beyond the labels: {summ['extra_lines_total']} ({summ['extra_with_rate']} carry a rate, the rest are rate-less 'Price on Request' rows); quotes that errored: {summ['errors'] or 'none'}.", ""]
    for r in rows:
        q = by[r["id"]]
        L += [f"## {r['id']} — {q['kind']}/{q['lang']}: {q['what']}", f"Source: {q['url']} (accessed {q['accessed']}). Label note: {q['notes']}", ""]
        if "error" in r:
            L += [f"**Read failed:** {r['error']}", ""]
            continue
        L += [f"Answered by: {r['answered_by']}; escalation reasons: {r['reasons']}; OCR/read text chars: {r['read_chars']}; lines extracted: {len(r['extracted'])}; labelled: {r['n_labels']}; extra: {len(r['extra_lines'])}", ""]
        if r["lines"]:
            L += ["| item (label) | rate | fields | catalogue |", "|---|---|---|---|"]
            for ln in r["lines"]:
                fl = ", ".join(f"{k}:{v}" for k, v in ln["fields"].items() if v != "correct") or "all correct"
                L.append(f"| {ln['item']} | {ln['rate']} | {fl} | {ln.get('sku')} ({ln.get('match', 'no line')}) |")
            L.append("")
        if r["extra_lines"]:
            L += ["Extra lines (no label): " + "; ".join(f"{x['raw_item']!r} {x['rate']} {x['rate_unit']}" for x in r["extra_lines"]), ""]
        if not r["n_labels"]:
            L += [f"Label: no priced lines. Reader produced {len(r['extracted'])} lines" + (f" ({sum(1 for x in r['extracted'] if x.get('rate') is not None)} with a rate = invented; the rest are rate-less lines for the 'Price on Request' rows)."), ""]
    (out / "SUMMARY.md").write_text("\n".join(L) + "\n")


def resummarise(out: Path = OUT) -> None:
    """Rebuild summary and SUMMARY.md from the saved results.json (no reads)."""
    manifest = json.loads((out / "manifest.json").read_text())
    rows = json.loads((out / "results.json").read_text())["rows"]
    summ = summarise(rows)
    (out / "results.json").write_text(json.dumps({"summary": summ, "rows": rows}, indent=1, ensure_ascii=False, default=str))
    write_summary(manifest, rows, summ, out)


def main(argv: list[str]) -> int:
    from molbhav.contracts import Item, from_json
    from molbhav.eval.extraction import cli_reader_factory
    from molbhav.intake.cascade import make_cascade_reader
    from molbhav.match.match import Matcher
    from molbhav.sie.client import Sie

    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else OUT
    manifest = json.loads((out / "manifest.json").read_text())
    raw = json.loads(Path("world/catalogue.json").read_text())
    cat = [from_json(Item, json.dumps(x)) for x in (raw.get("items", raw) if isinstance(raw, dict) else raw)]
    reader = make_cascade_reader(cli_reader_factory("real-quotes"), cat)
    matcher = Matcher(cat, Sie())
    rows = [run_quote(q, cat, matcher, reader) for q in manifest["quotes"]]
    summ = summarise(rows)
    (out / "results.json").write_text(json.dumps({"summary": summ, "rows": rows}, indent=1, ensure_ascii=False, default=str))
    write_summary(manifest, rows, summ, out)
    if "--append-to" in argv:  # second run: its section goes after the first run's SUMMARY.md, which is kept as is
        main_md = Path(argv[argv.index("--append-to") + 1])
        label = argv[argv.index("--label") + 1] if "--label" in argv else "Second run"
        body = (out / "SUMMARY.md").read_text().replace("\n# ", "\n").split("\n", 1)[1]
        main_md.write_text(main_md.read_text().rstrip("\n") + f"\n\n---\n\n# {label}\n" + body.replace("\n## ", "\n### "))
    print(json.dumps(summ, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
