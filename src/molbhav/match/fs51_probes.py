"""FS51: item names typed the way judges will type them, each with the expected catalogue SKU or None ("ask").

Dev data, written for this probe from the catalogue only (never from bench/holdout*). `expect` is a SKU, or None when the
right behaviour is to ask: the words fit several catalogue items (e.g. "12 mm TMT" is Fe500, Fe500D and Fe550D), or no item
(out of catalogue). `why` records the reasoning; `judgement` marks the few where the expected answer is a call, not a fact.

Run (needs the SIE embedding + reranker, so book it): MOLBHAV_SIE_MODE=live nice -n 10 uv run python -m molbhav.match.fs51_probes
`--no-book` when the caller holds the booking. Writes bench/results/fs51-<date>/{results.json,SUMMARY.md}. `--check` validates the set offline (no SIE).
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

T = "TMT-%s-FE500D"
PROBES: list[tuple[str, str | None, str, str]] = [
    # (typed text, expected sku or None, category, why)
    ("saria 12", None, "tmt", "12 mm exists as Fe500, Fe500D, Fe550D"),
    ("sariya 12mm", None, "tmt", "grade not said, three 12 mm grades"),
    ("TMT Fe 550D 12 mm", "TMT-12-FE550D", "tmt", "grade and size"),
    ("12 MM TMT bar", None, "tmt", "three 12 mm grades"),
    ("12mm tmt fe500d", "TMT-12-FE500D", "tmt", "grade and size"),
    ("tmt bar fe-500d 10 mm", T % 10, "tmt", "only Fe500D at 10 mm"),
    ("saria 8 number", T % 8, "tmt", "only Fe500D at 8 mm"),
    ("8 sutta saria", T % 8, "tmt", "only Fe500D at 8 mm (sutta = 8)"),
    ("sariya 6 mm", T % 6, "tmt", "only Fe500D at 6 mm"),
    ("TMT 25 mm", T % 25, "tmt", "only Fe500D at 25 mm"),
    ("32mm saria fe500d", T % 32, "tmt", "grade and size"),
    ("tmt 16 mm fe 550d", "TMT-16-FE550D", "tmt", "grade and size, spaced grade"),
    ("sariya 20 mm 550D", "TMT-20-FE550D", "tmt", "grade and size"),
    ("20 mm saria", None, "tmt", "20 mm is Fe500D and Fe550D"),
    ("2 qtl saria 12mm Fe500D", "TMT-12-FE500D", "tmt", "quantity noise in the item text"),
    ("5 tonne tmt 16mm Fe500D", T % 16, "tmt", "quantity noise"),
    ("tmt bar 12 mm Fe500 (not D)", "TMT-12-FE500", "tmt", "plain Fe500 is its own item"),
    ("Fe 500 12 mm tmt", "TMT-12-FE500", "tmt", "plain Fe500; judgement", ),
    ("tmt barr 10mm fe500d", T % 10, "tmt", "typo: barr"),
    ("sarria 16mm fe500d", T % 16, "tmt", "typo: sarria"),
    ("सरिया 12 एमएम", None, "tmt-hi", "grade not said"),
    ("सरिया 10 mm Fe500D", T % 10, "tmt-hi", "Hindi word, size and grade"),
    ("सळई 16 मिमी fe500d", T % 16, "tmt-mr", "Marathi word सळई, size and grade"),
    ("टीएमटी सरिया ८ एमएम", T % 8, "tmt-hi", "Devanagari numeral, only 8 mm"),
    ("ultratech ppc 50 kg", "CEM-ULTRATECH-PPC", "cement", "brand and grade"),
    ("UltraTech OPC 53", "CEM-ULTRATECH-OPC53", "cement", "brand and grade"),
    ("ultratech cement", None, "cement", "PPC and OPC53 both exist"),
    ("ultra tech 53 grade", "CEM-ULTRATECH-OPC53", "cement", "spaced brand, grade 53"),
    ("ultratek ppc", "CEM-ULTRATECH-PPC", "cement", "typo: ultratek"),
    ("50 bags ultratech ppc", "CEM-ULTRATECH-PPC", "cement", "bags noise"),
    ("acc cement", "CEM-ACC-PPC", "cement", "only one ACC item"),
    ("ACC PPC bag", "CEM-ACC-PPC", "cement", "brand and grade"),
    ("ambuja cement", None, "cement", "Ambuja PPC and OPC53 exist"),
    ("ambuja ppc", "CEM-AMBUJA-PPC", "cement", "brand and grade"),
    ("ambuja 53 grade", "CEM-AMBUJA-OPC53", "cement", "brand, grade 53"),
    ("dalmia cement 50kg", "CEM-DALMIA-PPC", "cement", "only one Dalmia item"),
    ("jk cement", "CEM-JKLAKSHMI-PPC", "cement", "only one JK item"),
    ("JK Lakshmi ppc", "CEM-JKLAKSHMI-PPC", "cement", "brand and grade"),
    ("cement ppc", None, "cement", "four PPC brands"),
    ("opc 53 cement", None, "cement", "two OPC53 brands"),
    ("अल्ट्राटेक सिमेंट", None, "cement-hi", "PPC and OPC53 both exist"),
    ("अंबुजा पीपीसी", "CEM-AMBUJA-PPC", "cement-hi", "Devanagari brand and grade"),
    ("एसीसी सिमेंट 50 किलो", "CEM-ACC-PPC", "cement-hi", "only one ACC item"),
    ("डालमिया सिमेंट", "CEM-DALMIA-PPC", "cement-hi", "only one Dalmia item"),
    ("10 mm gitti", "AGG-10MM", "aggregate", "size"),
    ("20mm metal", "AGG-20MM", "aggregate", "metal = aggregate"),
    ("gitti", None, "aggregate", "three sizes"),
    ("rodi", None, "aggregate", "not a catalogue word; sizes unknown"),
    ("40 mm khadi", "AGG-40MM", "aggregate", "khadi = aggregate, size 40"),
    ("दहा एमएम खडी", "AGG-10MM", "aggregate-mr", "Marathi, ten mm"),
    ("२० एमएम मेटल", "AGG-20MM", "aggregate-hi", "Devanagari numeral"),
    ("5 brass metal 20mm", "AGG-20MM", "aggregate", "quantity noise"),
    ("msand", "SAND-MSAND", "sand", "alias"),
    ("crush sand", "SAND-MSAND", "sand", "alias"),
    ("m-sand 5 brass", "SAND-MSAND", "sand", "quantity noise"),
    ("nadi ret", "SAND-RIVER", "sand", "river sand"),
    ("river sand", "SAND-RIVER", "sand", "river sand"),
    ("नदीची वाळू", "SAND-RIVER", "sand-mr", "Marathi river sand"),
    ("रेती", "SAND-RIVER", "sand-hi", "ret = river sand"),
    ("sand", None, "sand", "M-sand or river sand"),
    ("एम सँड", "SAND-MSAND", "sand-mr", "M-sand"),
    ("binding wire 18 gauge", "WIRE-BIND-18G", "wire", "gauge"),
    ("bandhan taar 21", "WIRE-BIND-21G", "wire", "gauge"),
    ("binding wire", None, "wire", "two gauges"),
    ("tar 18 number", "WIRE-BIND-18G", "wire", "tar = wire; judgement"),
    ("aac block 100", "BLOCK-AAC-100", "block", "size"),
    ("siporex 150mm", "BLOCK-AAC-150", "block", "brand name for AAC, size"),
    ("aac block", None, "block", "two sizes"),
    ("cover block 25", "COVER-25", "cover", "size"),
    ("spacer 25mm", "COVER-25", "cover", "alias"),
    ("kavar block", "COVER-25", "cover", "only one cover block; judgement"),
    ("red bricks", None, "out", "not in the catalogue"),
    ("asian paints", None, "out", "not in the catalogue"),
    ("plywood 18 mm", None, "out", "not in the catalogue"),
    ("water proofing chemical", None, "out", "not in the catalogue"),
    ("TMT 14 mm", None, "out", "no 14 mm in the catalogue; must not snap to 12 or 16"),
    ("ultratech ppc 25 kg", None, "out", "catalogue has the 50 kg bag only; judgement"),
]
JUDGEMENT = {"Fe 500 12 mm tmt", "tar 18 number", "kavar block", "ultratech ppc 25 kg"}


def check() -> list[str]:
    cat = {c["sku"] for c in json.loads(Path("world/catalogue.json").read_text())}
    bad = [f"{t!r}: unknown sku {e}" for t, e, _c, _w in PROBES if e is not None and e not in cat]
    if len(PROBES) < 60:
        bad.append(f"only {len(PROBES)} probes")
    dup = [t for t, n in Counter(t for t, *_ in PROBES).items() if n > 1]
    return bad + [f"duplicate {t!r}" for t in dup]


def run() -> dict:
    from molbhav.intake.dev_eval import load_catalogue
    from molbhav.match import Matcher
    from molbhav.sie import Sie

    m = Matcher(load_catalogue(), Sie(timeout_s=300))
    rows = []
    for text, expect, cat, why in PROBES:
        r = m.match(text)
        got = r.sku
        rows.append({"text": text, "expect": expect, "got": got, "score": round(r.score, 3), "margin": round(r.margin, 3),
                     "reason": r.reason, "category": cat, "why": why, "judgement": text in JUDGEMENT,
                     "ok": got == expect, "wrong_answer": got is not None and got != expect})
    answered = [r for r in rows if r["got"] is not None]
    expect_sku = [r for r in rows if r["expect"] is not None]
    expect_ask = [r for r in rows if r["expect"] is None]
    by = {}
    for r in rows:
        b = by.setdefault(r["category"].split("-")[0], [0, 0])
        b[0] += r["ok"]
        b[1] += 1
    return {
        "n": len(rows), "correct": sum(r["ok"] for r in rows),
        "precision": f"{sum(r['ok'] for r in answered)}/{len(answered)}",
        "recall": f"{sum(r['ok'] for r in expect_sku)}/{len(expect_sku)}",
        "asks_correct": f"{sum(r['got'] is None for r in expect_ask)}/{len(expect_ask)}",
        "wrong_answers": [r for r in rows if r["wrong_answer"]],
        "missed": [r for r in expect_sku if r["got"] is None],
        "by_category": {k: f"{a}/{b}" for k, (a, b) in by.items()}, "rows": rows,
    }


def main(argv: list[str]) -> int:
    bad = check()
    if bad:
        print("\n".join(bad))
        return 1
    if "--check" in argv:
        print(f"{len(PROBES)} probes ok")
        return 0
    if "--no-book" in argv:  # the caller already holds the booking (molbhav.sie.fs50_slot)
        res = run()
    else:
        from molbhav.sie.book import booked

        res = booked("FS51 judge-typed item probes")(run)()
    out = Path(f"bench/results/fs51-{date.today().isoformat()}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    lines = [f"# FS51: judge-typed item names ({res['n']} probes)", "",
             f"- precision (answered correct): {res['precision']}", f"- recall (SKU expected, SKU given): {res['recall']}",
             f"- asks correct (expected ask, got ask): {res['asks_correct']}",
             f"- by category: {res['by_category']}", "", "## Wrong answers (answered a different SKU, or answered when it should ask)"]
    lines += [f"- {r['text']!r}: expected {r['expect']}, got {r['got']} ({r['score']}) [{r['why']}]" for r in res["wrong_answers"]] or ["- none"]
    lines += ["", "## Missed (expected a SKU, asked)"]
    lines += [f"- {r['text']!r}: expected {r['expect']} ({r['reason']}, score {r['score']})" for r in res["missed"]] or ["- none"]
    lines += ["", "Source: results.json (written by fs51_probes.py). Probe set written from the catalogue, not from holdout data."]
    (out / "SUMMARY.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:8]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
