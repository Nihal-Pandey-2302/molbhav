"""FS41: two quotes in one document. Dev fixtures (drawn, synthetic) and a probe of what read + extraction does with them.
`python -m molbhav.intake.multi_quote` writes bench/cache/multiquote/ and bench/results/multi-quote-<date>/probe.json."""

from __future__ import annotations

import json
import os
import sys
from datetime import date
from pathlib import Path

OUT = Path("bench/cache/multiquote")

TWO_SUPPLIERS = [
    ["QUOTATION", "Shree Ganesh Steel Traders, Pune", "TMT bar 12 mm Fe500D, 2 tonne", "Rate Rs 58,000 per tonne + GST 18%", "Delivery free, 7 days credit",
     "", "QUOTATION", "Om Sai Metals, Pimpri", "TMT bar 12 mm Fe500D, 2 tonne", "Rate Rs 56,500 per tonne + GST 18%", "Freight Rs 1,500 extra, advance 50%"],
]
TWO_DATED = [
    ["Shree Ganesh Steel Traders", "Quote dated 02-12-2026", "TMT bar 12 mm Fe500D, 2 tonne", "Rate Rs 58,000 per tonne + GST 18%", "Delivery free",
     "", "Quote dated 09-12-2026", "TMT bar 12 mm Fe500D, 2 tonne", "Rate Rs 57,200 per tonne + GST 18%", "Delivery free"],
]
REVISION = [
    ["Shree Ganesh Steel Traders", "Quotation Q-101", "TMT bar 12 mm Fe500D, 2 tonne", "Rate Rs 58,000 per tonne + GST 18%", "Delivery free",
     "", "REVISED QUOTATION Q-101/R1 (replaces Q-101)", "TMT bar 12 mm Fe500D, 2 tonne", "Rate Rs 57,000 per tonne + GST 18%", "Delivery free"],
]
# u07 class (eval's capability description): two named suppliers, different sizes of one product family, one quote per page
TWO_PAGES = [
    ["QUOTATION", "Shree Ganesh Steel Traders, Pune", "TMT bar 10 mm Fe500D, 1 tonne", "Rate Rs 59,000 per tonne + GST 18%", "Delivery free, 7 days credit"],
    ["QUOTATION", "Om Sai Metals, Pimpri", "TMT bar 16 mm Fe500D, 1 tonne", "Rate Rs 61,500 per tonne + GST 18%", "Freight Rs 1,500 extra, advance 50%"],
]
CASES = {"two_suppliers": TWO_SUPPLIERS, "two_dated": TWO_DATED, "revision": REVISION, "two_pages": TWO_PAGES}
EXPECT_RATES = {"two_suppliers": {58000.0, 56500.0}, "two_dated": {58000.0, 57200.0}, "revision": {58000.0, 57000.0}, "two_pages": {59000.0, 61500.0}}


def make() -> list[tuple[str, str, Path]]:
    from molbhav.intake.junk_fixtures import OUT as JOUT
    from molbhav.intake.junk_fixtures import _pdf, slip

    OUT.mkdir(parents=True, exist_ok=True)
    out = []
    for name, pages in CASES.items():
        p = OUT / f"{name}.pdf"
        if name == "two_pages":  # image-only, one quote per page (the u07 class)
            ims = [slip(pg, size=(900, 600)) for pg in pages]
            ims[0].save(p, "PDF", save_all=True, append_images=ims[1:])
        else:
            _pdf(p, pages)
        out.append((name, "pdf", p))
        im = slip(pages[0], size=(900, 1000))
        q = OUT / f"{name}.jpg"
        im.save(q, "JPEG")
        out.append((name, "photo", q))
    del JOUT
    return out


def probe() -> list[dict]:
    os.environ.setdefault("MOLBHAV_SIE_MODE", "live")
    from molbhav.contracts import InboundMessage
    from molbhav.intake import junk
    from molbhav.intake.gemma_extract import extract_text

    rows = []
    for name, kind, path in make():
        msg = InboundMessage(f"mq-{name}", "t", "S01", "2026-12-14T10:00:00+05:30", kind, raw_path=str(path))
        v = junk.safe_read(msg, deadline_s=90)
        row = {"case": name, "kind": kind, "outcome": v.outcome, "code": v.code}
        if v.msg is not None and v.msg.text:
            text = v.msg.text
            row["text"] = text
            lines, _dropped = extract_text(text, kind=kind, ref=msg.ts)
            row["lines"] = [{k: ln.get(k) for k in ("raw_item", "qty", "rate", "rate_unit", "gst_rate", "freight", "freight_amount", "advance_pct", "credit_days", "valid_until")} for ln in lines]
            rates = {float(ln["rate"]) for ln in lines if ln.get("rate") is not None}
            row["rates_in_text"] = sorted(r for r in EXPECT_RATES[name] if f"{int(r):,}" in text or str(int(r)) in text)
            row["rates_extracted"] = sorted(rates)
            row["both_kept"] = EXPECT_RATES[name] <= rates  # Gemma alone, before the fix
            import json as _j

            from molbhav.contracts import Item, from_json
            from molbhav.intake import competing
            from molbhav.intake.quotes import extract_quotes

            cat = [from_json(Item, _j.dumps(x)) for x in _j.loads(Path("world/catalogue.json").read_text())]
            m2 = InboundMessage(msg.msg_id, "t", "S01", msg.ts, "text", text=text, raw_text=text, lang="en")
            rules = extract_quotes(m2, cat)
            final = competing.finish([dict(ln) for ln in lines], rules, text)
            row["final_rates"] = sorted(float(x["rate"]) for x in final if x.get("rate") is not None)
            row["final_both_kept"] = EXPECT_RATES[name] <= set(row["final_rates"])
            row["final_marked"] = all(x.get("spans", {}).get("_competing") for x in final)
            row["ask"] = competing.question(final)
            row["rules_lines"] = [(q.raw_item, q.rate) for q in rules]
            try:
                from molbhav.intake.extract import extract as gliner

                row["gliner_lines"] = len(gliner(m2))
            except Exception as e:  # noqa: BLE001
                row["gliner_lines"] = f"{type(e).__name__}"
        rows.append(row)
        print({k: row[k] for k in ("case", "kind", "outcome", "rates_in_text", "rates_extracted", "both_kept", "final_both_kept", "final_marked", "ask") if k in row}, flush=True)
    return rows


def main(argv: list[str]) -> None:
    rows = probe()
    d = Path(f"bench/results/multi-quote-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "probe.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    print("->", d / "probe.json")


if __name__ == "__main__":
    main(sys.argv[1:])
