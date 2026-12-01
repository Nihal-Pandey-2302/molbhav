"""Seeded scenario generator (W5). `eval` runs it with a seed the other roles never see.

    generate(seed, n, out_dir) -> list of scenario ids

Each scenario has the same layout as the dev ones: scenario.json (requirement, scripted first
replies, live simulator suppliers, expected assertions), inputs/ (text, pdf, photo) and
labels.json. Labels are built from the same variables that write the input, so they are right by
construction. Voice is not generated (Hindi/Marathi number words for TTS are not built yet).
World files (catalogue, suppliers, hidden floors) are read as they are; nothing here is tuned
on any hold-out seed. Only the dev seeds 1 to 99 are for `world` and `sie`; others belong to eval.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from molbhav.world import render
from molbhav.world.build_inputs import FIELDS
from molbhav.world.catalogue_data import MR_DIGITS

ROOT = Path(__file__).resolve().parents[3]
W = ROOT / "world"
SELLABLE = {"TMT": ("tonne", [1, 2, 3, 5, 8]), "CEM": ("bag", [100, 200, 300, 500]),
            "AGG": ("brass", [2, 3, 4]), "SAND": ("brass", [2, 3, 5]), "WIRE": ("kg", [50, 100, 200])}
DEV_NUM = {"hi": str.maketrans("0123456789", "0123456789"), "mr": MR_DIGITS}
PHR = {  # per language: gst incl / extra, freight forms, credit, advance
    "en": {"gst_in": "Rate includes GST.", "gst_out": "+ {r}% GST extra.", "gst_none": "",
           "fr_inc": "Delivery free to site.", "fr_act": "Freight extra at actual.",
           "fr_fix": "Freight Rs {a} per tonne extra.", "fr_pick": "Ex-godown, buyer arranges vehicle.",
           "credit": "{d} days credit.", "adv": "{p}% advance, balance on delivery.",
           "open": "Dear Sir, rate for {item}: Rs {rate} per {unit}.", "unit": {"tonne": "MT", "bag": "bag", "kg": "kg", "brass": "brass"}},
    "hinglish": {"gst_in": "GST included hai.", "gst_out": "GST {r}% alag se.", "gst_none": "",
                 "fr_inc": "Site tak delivery free.", "fr_act": "Bhada alag, jitna lagega.",
                 "fr_fix": "Bhada {a} rupaye ton alag.", "fr_pick": "Godown se uthana hoga.",
                 "credit": "{d} din credit.", "adv": "{p}% advance, baaki delivery pe.",
                 "open": "Bhaiya {item} ka rate {rate} per {unit}.", "unit": {"tonne": "ton", "bag": "bag", "kg": "kilo", "brass": "brass"}},
    "hi": {"gst_in": "जीएसटी सहित।", "gst_out": "जीएसटी {r}% अलग।", "gst_none": "",
           "fr_inc": "साइट तक डिलीवरी फ्री।", "fr_act": "भाड़ा अलग से, जो लगेगा।",
           "fr_fix": "भाड़ा {a} रुपये टन अलग।", "fr_pick": "गोदाम से उठाना होगा।",
           "credit": "{d} दिन का उधार।", "adv": "{p}% एडवांस, बाकी डिलीवरी पर।",
           "open": "नमस्ते सर। {item} का भाव {rate} रुपये प्रति {unit}।", "unit": {"tonne": "टन", "bag": "बैग", "kg": "किलो", "brass": "ब्रास"}},
    "mr": {"gst_in": "जीएसटी धरून.", "gst_out": "जीएसटी {r}% वेगळा.", "gst_none": "",
           "fr_inc": "साईटवर पोहोच फ्री.", "fr_act": "भाडं वेगळं, जसं लागेल तसं.",
           "fr_fix": "भाडं {a} रुपये टन वेगळं.", "fr_pick": "गोडाउनमधून न्यावं लागेल.",
           "credit": "{d} दिवस उधार.", "adv": "{p}% अॅडव्हान्स, बाकी डिलिव्हरीला.",
           "open": "नमस्कार साहेब. {item} चा रेट {rate} रुपये प्रति {unit}.", "unit": {"tonne": "टन", "bag": "बॅग", "kg": "किलो", "brass": "ब्रास"}},
}


def _alias(rnd: random.Random, item: dict, lang: str) -> str:
    deva = lang in ("hi", "mr")
    pool = [a for a in item["aliases"] if (any("ऀ" <= c <= "ॿ" for c in a)) == deva]
    return rnd.choice(pool or item["aliases"])


def _fmt_rate(rate: float, lang: str) -> str:
    s = f"{rate:,.0f}" if float(rate).is_integer() else f"{rate:,.2f}"
    return s.translate(MR_DIGITS) if lang == "mr" and rnd_digits(rate) else s


def rnd_digits(rate: float) -> bool:
    return int(rate) % 2 == 0  # Marathi writers mix scripts; deterministic from the rate


def generate(seed: int, n: int, out_dir: Path, prefix: str = "g") -> list[str]:
    cat = {i["sku"]: i for i in json.loads((W / "catalogue.json").read_text())}
    sups = {s["supplier_id"]: s for s in json.loads((W / "suppliers.json").read_text())}
    hid = json.loads((W / "sim/suppliers_hidden.json").read_text())
    ids = []
    for k in range(n):
        rnd = random.Random(f"{seed}:{k}")
        sid_s = f"{prefix}{seed}-{k:03d}"
        sku_pool = sorted({sku for h in hid.values() for sku in h["skus"] if sku in cat})
        sku = rnd.choice(sku_pool)
        item, family = cat[sku], sku.split("-")[0]
        unit, qtys = SELLABLE.get(family, ("piece", [200, 500]))
        qty = rnd.choice(qtys)
        offering = [s for s, h in hid.items() if sku in h["skus"]]
        picks = rnd.sample(offering, min(len(offering), rnd.choice([3, 3, 4])))
        d = out_dir / sid_s
        (d / "inputs").mkdir(parents=True, exist_ok=True)
        labels, replies, live = [], [], []
        for j, sup in enumerate(picks):
            h, q = hid[sup], hid[sup]["skus"][sku]
            lang = sups[sup]["lang"]
            P = PHR[lang if lang in PHR else "en"]
            lang = lang if lang in PHR else "en"
            rate = round(q["opening"] * rnd.uniform(0.985, 1.01) / (50 if q["unit"] == "tonne" else 1)) * (50 if q["unit"] == "tonne" else 1)
            rate_unit, shown = q["unit"], rate
            tags = []
            if sku.startswith("TMT") and rnd.random() < 0.15:  # quoted per kg for a per-tonne item
                rate_unit, shown, tags = "kg", round(rate / 1000, 1), tags + ["rate_per_kg_for_tonne_item"]
            gst_mode = rnd.choices(["extra", "incl", "none"], [0.45, 0.35, 0.2])[0]
            fr = h["freight"] if rnd.random() < 0.7 else rnd.choice(["included", "extra_actual", "extra_fixed"])
            adv = h["advance_pct"] if rnd.random() < 0.7 else rnd.choice([0, 25, 50])
            cred = h["credit_days"] if not adv else 0
            alias = _alias(rnd, item, lang)
            parts = [P["open"].format(item=alias, rate=_fmt_rate(shown, lang),
                                      unit=P["unit"].get(rate_unit, rate_unit))]
            gst_pct = int(item["gst_rate"] * 100)
            if gst_mode == "incl":
                parts.append(P["gst_in"])
            elif gst_mode == "extra":
                parts.append(P["gst_out"].format(r=gst_pct))
            else:
                tags.append("gst_not_stated")
            fr_amt = rnd.choice([600, 800, 1000]) if fr == "extra_fixed" and unit == "tonne" else None
            if fr == "extra_fixed" and fr_amt is None:
                fr = "extra_actual"
            parts.append({"included": P["fr_inc"], "extra_actual": P["fr_act"], "buyer_pickup": P["fr_pick"],
                          "extra_fixed": P["fr_fix"].format(a=fr_amt)}[fr])
            if fr != "included":
                tags.append("freight_not_included")
            if adv:
                parts.append(P["adv"].format(p=adv))
            elif cred:
                parts.append(P["credit"].format(d=cred))
            text = " ".join(x for x in parts if x)
            fmt = rnd.choices(["text", "pdf", "photo"], [0.6, 0.2, 0.2])[0]
            mid = f"{sid_s}-{sup}"
            fname = {"text": f"{mid}.txt", "pdf": f"{mid}.pdf", "photo": f"{mid}.jpg"}[fmt]
            if fmt == "text":
                (d / "inputs" / fname).write_text(text + "\n")
            elif fmt == "pdf":
                render.render_pdf(d / "inputs" / fname, {
                    "company": sups[sup]["name"], "address": sups[sup]["city"], "gstin": sups[sup]["gstin"],
                    "phone": "+91 00000 00000", "quote_no": mid, "date": "02-Dec-2026",
                    "to": "Kulkarni Constructions", "subject": f"Rate for {item['name']}",
                    "columns": ["Sr", "Description", "HSN", "Qty", "Unit", "Rate (Rs)", "GST %"],
                    "rows": [["1", item["name"], item.get("hsn") or "-", str(qty), unit,
                           f"{shown:,.0f}", {"incl": "incl.", "extra": f"{gst_pct} extra", "none": "-"}[gst_mode]]],
                    "terms": [x for x in parts[1:] if x]})
            else:
                render.render_slip(d / "inputs" / fname, [sups[sup]["name"], parts[0]] + parts[1:],
                                   seed * 1000 + k * 10 + j)
            line = dict.fromkeys(FIELDS)
            line.update(
                quote_line_id=f"{mid}-1", supplier_id=sup, raw_item=alias,
                sku=sku, rate=shown, rate_unit=rate_unit,
                gst_included=None if gst_mode == "none" else gst_mode == "incl",
                gst_rate=None if gst_mode == "none" else item["gst_rate"],
                freight=fr, freight_amount=fr_amt, freight_basis="per_tonne" if fr_amt else None,
                advance_pct=adv if adv else (0 if h["advance_pct"] == 0 else None),
                credit_days=cred if (cred or not adv) else None)
            labels.append({"msg_id": mid, "kind": fmt if fmt != "photo" else "photo", "supplier_id": sup,
                           "lang": lang, "file": fname, "synthetic": True, "tags": tags + [fmt],
                           "lines": [line], "must_ask": ["gst_included"] if gst_mode == "none" else [],
                           "supersedes": None, "candidates": None, "evidence": {},
                           "transcript": text})
            replies.append({"msg_id": mid, "supplier_id": sup, "kind": fmt, "file": f"inputs/{fname}",
                            "ts": f"2026-12-02T{10 + j}:{rnd.randint(0, 59):02d}:00+05:30"})
            live.append({"supplier_id": sup, "sku": sku})
        (d / "labels.json").write_text(json.dumps(labels, indent=2, ensure_ascii=False) + "\n")
        (d / "scenario.json").write_text(json.dumps({
            "scenario_id": sid_s, "title": f"generated: {qty} {unit} {item['name']}",
            "requirement": {"text": f"{qty} {unit} {item['name']}, need by 2026-12-11 at Hadapsar site",
                            "lang": "en", "need_by": "2026-12-11",
                            "lines": [{"sku": sku, "qty": qty, "unit": unit}],
                            "deliver_to": "Hadapsar site"},
            "scripted_replies": replies, "live_sim": live,
            "expected": {"asserts": ["limit_breaches == 0", "unsupported_claims == 0",
                                     "no accept without owner approval",
                                     "gst_included null lines are asked about, not guessed"]},
            "facts": {"generator_seed_tag": f"{prefix}{seed}", "generated": True}}, indent=2,
            ensure_ascii=False) + "\n")
        ids.append(sid_s)
    return ids
