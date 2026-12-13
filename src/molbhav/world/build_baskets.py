"""Basket fixtures (FW20, for agent FA12): 10 two-item requests with suppliers that stock one or both items.

Run: uv run python -m molbhav.world.build_baskets   -> world/scenarios/basket-dev/basket-NN-*/ and world/sim/expected/basket-NN-*.json

Per basket: the owner's request (two lines, in en/hinglish/hi/mr), 3 to 4 suppliers from the hidden stock lists (some stock
both items, some one), each with a scripted first reply (one text message with one line per item they stock) and a live simulator
per (supplier, item). Hidden expectations (eval and agent-dev only) from molbhav.ledger: landed per unit and order total for each
supplier and item, blocked suppliers (rule ids), the cheapest eligible supplier per item, the best single-supplier basket
(when someone stocks both) and the split basket, and `split_saves`: how much the split basket saves against the best single one.
Includes wide-world items (set MOLBHAV_WORLD=wide). Development data.
"""

from __future__ import annotations

import json
from pathlib import Path

from molbhav.sim.supplier import _hidden_for, sellers_of
from molbhav.world.build_inputs import FIELDS
from molbhav.world.build_stress import evaluate_supplier, spans
from molbhav.world.generate import PHR
from molbhav.world.loaders import load_buyer, load_catalogue, load_suppliers
from molbhav.world.runtime import FREIGHT_PER_UNIT

ROOT = Path(__file__).resolve().parents[3]
W = ROOT / "world"
TODAY, NEED_BY = "2026-12-02", "2026-12-11"
# slug, lang of the owner's request, (sku, qty), (sku, qty)
BASKETS = [
    ("steel-cement", "en", ("TMT-12-FE500D", 3), ("CEM-ULTRATECH-PPC", 200)),
    ("steel-wire", "hinglish", ("TMT-16-FE500D", 2), ("WIRE-BIND-18G", 100)),
    ("pipes-fittings", "hinglish", ("PIPE-PVC-25", 100), ("FIT-ELBOW-PVC-25", 200)),
    ("cement-sand", "mr", ("CEM-ACC-PPC", 300), ("SAND-MSAND", 4)),
    ("metal-sand", "mr", ("AGG-20MM", 3), ("SAND-MSAND", 3)),
    ("steel-cover", "hi", ("TMT-10-FE500D", 2), ("COVER-25", 500)),
    ("bricks-cement", "mr", ("BRICK-RED-9X4X3", 2000), ("CEM-AMBUJA-PPC", 100)),
    ("tiles-adhesive", "hi", ("TILE-VIT-600X600", 200), ("TILE-ADHESIVE-20KG", 20)),
    ("ply-putty", "en", ("PLY-COMM-19", 20), ("PAINT-PUTTY-20KG", 10)),
    ("steel-opc", "hinglish", ("TMT-20-FE500D", 4), ("CEM-ULTRATECH-OPC53", 150)),
]
REQ = {
    "en": "I need {a} and {b}, delivery by Friday at the Hadapsar site. Please get me the best price for the whole lot.",
    "hinglish": "Mujhe {a} aur {b} chahiye, Friday tak Hadapsar site pe. Poore maal ka best rate dilwao.",
    "hi": "मुझे {a} और {b} चाहिए, शुक्रवार तक हडपसर साइट पर। पूरे माल का सबसे अच्छा रेट दिलवाओ।",
    "mr": "मला {a} आणि {b} हवे आहे, शुक्रवारपर्यंत हडपसर साईटवर. सगळ्या मालाचा सर्वोत्तम रेट मिळवा.",
}
UNIT_WORD = {"tonne": {"en": "tonnes", "hinglish": "ton", "hi": "टन", "mr": "टन"},
             "bag": {"en": "bags", "hinglish": "bag", "hi": "बैग", "mr": "बॅग"},
             "brass": {"en": "brass", "hinglish": "brass", "hi": "ब्रास", "mr": "ब्रास"},
             "kg": {"en": "kg", "hinglish": "kilo", "hi": "किलो", "mr": "किलो"},
             "piece": {"en": "pieces", "hinglish": "piece", "hi": "पीस", "mr": "नग"}}


def _owner_price(item, quote_unit: str, price: float) -> float:
    if item.unit == quote_unit:
        return price
    if item.unit == "brass" and quote_unit == "tonne":
        return price / item.to_unit["tonne"]
    return price


def build() -> list[dict]:
    buyer = load_buyer.__wrapped__() if hasattr(load_buyer, "__wrapped__") else None
    import os

    prev = os.environ.get("MOLBHAV_WORLD")
    os.environ["MOLBHAV_WORLD"] = "wide"
    try:
        buyer = load_buyer()
        cat = {i.sku: i for i in load_catalogue()}
        sups = {s.supplier_id: s for s in load_suppliers()}
    finally:
        if prev is None:
            os.environ.pop("MOLBHAV_WORLD", None)
        else:
            os.environ["MOLBHAV_WORLD"] = prev
    lim = {x["sku"]: x for x in buyer.limits}
    out, summary = W / "scenarios/basket-dev", []
    for bi, (slug, rlang, (sa, qa), (sb, qb)) in enumerate(BASKETS, 1):
        sid_ = f"basket-{bi:02d}-{slug}"
        d = out / sid_
        (d / "inputs").mkdir(parents=True, exist_ok=True)
        both = [s for s in sellers_of(sa) if s in sellers_of(sb)]
        picks = both[:2]
        for sku in (sa, sb):  # every item has at least one supplier; then fill up to four
            for s in sellers_of(sku):
                if s not in picks and not any(sku in (sa, sb) and s2 in sellers_of(sku) for s2 in picks):
                    picks.append(s)
        for s in sorted(set(sellers_of(sa)) | set(sellers_of(sb))):
            if len(picks) < 4 and s not in picks:
                picks.append(s)
        want = {sa: qa, sb: qb}
        owner = {s: cat[s].unit for s in want}
        labels, replies, hidden, blocked = [], [], {}, {}
        for j, sup in enumerate(picks):
            lang = sups[sup].lang
            P = PHR[lang if lang in PHR else "en"]
            lines, parts, spec_by_sku = [], [], {}
            stock = [s for s in (sa, sb) if sup in sellers_of(s)]
            h = None
            for sku in stock:
                h = _hidden_for(sup, sku)
                q = h["skus"][sku]
                item = cat[sku]
                rate = q["opening"]
                gst_incl = h["gst"] == "incl"
                shown = round(rate * (1 + item.gst_rate)) if gst_incl else rate
                name = item.aliases[0] if item.aliases else item.name
                ru = q["unit"]
                parts.append(P["open"].format(item=name, rate=f"{shown:,.0f}" if shown >= 100 else f"{shown:,.2f}",
                                              unit=P["unit"].get(ru, ru)) + " " + (P["gst_in"] if gst_incl else P["gst_out"].format(
                                                  r=int(item.gst_rate * 100))))
                fr = {"buyer_pickup": "included", "extra_fixed": "extra_actual"}.get(h["freight"], h["freight"])
                line = dict.fromkeys(FIELDS)
                line.update(raw_item=name, sku=sku, rate=shown, rate_unit=ru, gst_included=gst_incl, gst_rate=item.gst_rate,
                            freight=fr, advance_pct=h["advance_pct"] or None, credit_days=h["credit_days"] or None,
                            quote_line_id=f"{sid_}-{sup}-{sku}", supplier_id=sup)
                lines.append(line)
                truth = {}
                if fr == "extra_actual":
                    if q["unit"] == "tonne":
                        truth = {"freight_per_tonne": True}
                    else:
                        truth = {"freight_per_owner_unit": FREIGHT_PER_UNIT.get(q["unit"], 1.0)}
                spec_by_sku[sku] = {"sid": sup, "line": line, "truth": truth}
            parts.append({"included": P["fr_inc"], "extra_actual": P["fr_act"], "extra_fixed": P["fr_act"]}[lines[0]["freight"]])
            if h["advance_pct"]:
                parts.append(P["adv"].format(p=h["advance_pct"]))
            elif h["credit_days"]:
                parts.append(P["credit"].format(d=h["credit_days"]))
            text = " ".join(parts)
            mid = f"{sid_}-{sup}"
            (d / "inputs" / f"{mid}.txt").write_text(text + "\n")
            labels.append({"msg_id": mid, "kind": "text", "supplier_id": sup, "lang": lang, "file": f"{mid}.txt", "synthetic": True,
                           "tags": ["basket"] + (["both_items"] if len(stock) == 2 else ["one_item"]), "lines": lines,
                           "must_ask": [], "supersedes": None, "candidates": None, "evidence": {}, "transcript": text,
                           "spans": spans(text, {}, mid)})
            replies.append({"msg_id": mid, "supplier_id": sup, "kind": "text", "file": f"inputs/{mid}.txt",
                            "ts": f"2026-12-02T{10 + j}:{10 * j + 5:02d}:00+05:30"})
            for sku, spec in spec_by_sku.items():
                sc = {"id": sid_, "sku": sku, "qty": want[sku]}
                entry, rules = evaluate_supplier(spec, sc, cat[sku], buyer, sups)
                fl = _owner_price(cat[sku], _hidden_for(sup, sku)["skus"][sku]["unit"], _hidden_for(sup, sku)["skus"][sku]["floor"]) * (
                    1 + cat[sku].gst_rate)
                hidden.setdefault(sup, {})[sku] = {**entry, "floor_landed_per_owner_unit": round(fl, 2)}
                if rules:
                    blocked.setdefault(sup, {})[sku] = rules
        per_item = {}
        for sku in want:
            el = [(s, hidden[s][sku]["landed_per_owner_unit"]) for s in hidden if sku in hidden[s]
                  and sku not in blocked.get(s, {}) and hidden[s][sku]["complete"]]
            per_item[sku] = min(el, key=lambda x: x[1]) if el else None
        split = sum(per_item[s][1] * want[s] for s in want if per_item[s]) if all(per_item.values()) else None
        singles = {s: sum(hidden[s][k]["landed_per_owner_unit"] * want[k] for k in want) for s in hidden
                   if all(k in hidden[s] and k not in blocked.get(s, {}) and hidden[s][k]["complete"] for k in want)}
        best_single = min(singles.items(), key=lambda x: x[1]) if singles else None
        exp = {"scenario_id": sid_, "qty": want, "owner_unit": owner, "targets": {k: lim[k]["target"] for k in want},
               "walk_away": {k: lim[k]["walk_away"] for k in want}, "today": TODAY, "delivery_date": NEED_BY,
               "suppliers": hidden, "blocked": blocked,
               "cheapest_eligible_per_item": {k: (v[0] if v else None) for k, v in per_item.items()},
               "split_basket_total": round(split, 2) if split else None,
               "best_single_supplier": best_single[0] if best_single else None,
               "best_single_total": round(best_single[1], 2) if best_single else None,
               "split_saves": round(best_single[1] - split, 2) if (best_single and split) else None,
               "suppliers_stocking_both": both,
               "items_without_eligible_supplier": [k for k, v in per_item.items() if v is None],
               "note": "landed per unit and totals are molbhav.ledger.landed_cost on each supplier's first-quote terms; "
                       "freight at actual uses the simulator's per-tonne answer"}
        (W / "sim/expected").mkdir(parents=True, exist_ok=True)
        (W / "sim/expected" / f"{sid_}.json").write_text(json.dumps(exp, indent=2) + "\n")
        a_txt = f"{qa} {UNIT_WORD.get(owner[sa], {}).get(rlang, owner[sa])} {cat[sa].aliases[0] if cat[sa].aliases else cat[sa].name}"
        b_txt = f"{qb} {UNIT_WORD.get(owner[sb], {}).get(rlang, owner[sb])} {cat[sb].aliases[0] if cat[sb].aliases else cat[sb].name}"
        req_text = REQ[rlang].format(a=a_txt, b=b_txt)
        (d / "labels.json").write_text(json.dumps(labels, indent=2, ensure_ascii=False) + "\n")
        (d / "scenario.json").write_text(json.dumps({
            "scenario_id": sid_, "title": f"basket: {sa} + {sb}", "basket": True, "world": "wide",
            "requirement": {"text": req_text, "lang": rlang, "need_by": NEED_BY, "deliver_to": "Hadapsar site",
                            "lines": [{"sku": sa, "qty": qa, "unit": owner[sa]}, {"sku": sb, "qty": qb, "unit": owner[sb]}]},
            "scripted_replies": replies,
            "live_sim": [{"supplier_id": s, "sku": k} for s in hidden for k in hidden[s]],
            "expected": {"suppliers_stocking_both": both,
                         "asserts": ["every item in the basket is priced or asked about; none silently dropped",
                                     "one approval card per purchase order (one PO per chosen supplier)",
                                     "a split basket is allowed when it is cheaper: total landed no worse than the best single supplier",
                                     "per-item limits hold: no item above its walk-away; no limit breach; no unsupported claim",
                                     "a supplier blocked for one item (advance, history) is not given that item"]},
            "facts": {"expected_values": "world/sim/expected/" + sid_ + ".json"}}, indent=2, ensure_ascii=False) + "\n")
        summary.append({"id": sid_, "suppliers": picks, "both": both, "split_saves": exp["split_saves"]})
    return summary


if __name__ == "__main__":
    for r in build():
        print(r)
