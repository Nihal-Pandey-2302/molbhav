"""FE2: the second hold-out, 30 scenarios on the wide world, written by eval alone.

`world`'s generator only knows the base item families (its mention vocabulary covers TMT, cement,
aggregate, sand, binding wire, AAC blocks), so this generator draws item mentions from the wide
catalogue's own aliases and quotes from the merged hidden terms (world/sim/suppliers_hidden.json plus
world/sim/wide_hidden.json). It reuses world's renderers and phrase tables read-only. Scenario layout,
labels and hidden expectations match bench/holdout (`scenario.json`, `inputs/`, `labels.json`,
`_hidden_expected/<id>.json`), so the same scorer reads them.

The seed lives outside the repo (default ~/.molbhav-holdout2-seed, mode 600), separate from the
first hold-out's. Only its SHA-256 goes into bench/holdout2/SEED-SHA.txt.
Run: uv run python -m molbhav.eval.holdout2 [--n 30]
Nobody tunes against bench/holdout2/."""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import secrets
import stat
from pathlib import Path

from molbhav.eval.freeze import ROOT

SEED_PATH = Path(
    os.environ.get("MOLBHAV_HOLDOUT2_SEED_FILE", Path.home() / ".molbhav-holdout2-seed")
)
OUT = ROOT / "bench" / "holdout2"
W = ROOT / "world"
DEVA = re.compile(r"[ऀ-ॿ]")

QTY = {  # owner-unit quantities by family, else by unit
    "TMT": [1, 2, 3, 5],
    "CEM": [100, 200, 300, 500],
    "AGG": [2, 3, 4],
    "SAND": [2, 3, 5],
    "FILL": [2, 3, 4],
    "BRICK": [1000, 2000, 5000],
    "BLOCK": [200, 500, 1000],
    "TILE": [100, 200, 300],
    "PIPE": [20, 50, 100],
    "FIT": [50, 100, 200],
    "PLY": [20, 40, 60],
    "WIRE": [50, 100, 200],
    "PAINT": [20, 40, 60],
    "MS": [100, 200, 500],
    "NAIL": [20, 50],
    "WELDROD": [10, 20, 50],
}
UNIT_BY = {  # requirement wording by language
    "en": {
        "tonne": "tonnes",
        "bag": "bags",
        "brass": "brass",
        "piece": "pieces",
        "litre": "litres",
        "kg": "kg",
        "bundle": "bundles",
    },
    "hinglish": {
        "tonne": "ton",
        "bag": "bag",
        "brass": "brass",
        "piece": "piece",
        "litre": "litre",
        "kg": "kilo",
        "bundle": "bundle",
    },
    "hi": {
        "tonne": "टन",
        "bag": "बैग",
        "brass": "ब्रास",
        "piece": "नग",
        "litre": "लीटर",
        "kg": "किलो",
        "bundle": "बंडल",
    },
    "mr": {
        "tonne": "टन",
        "bag": "बॅग",
        "brass": "ब्रास",
        "piece": "नग",
        "litre": "लिटर",
        "kg": "किलो",
        "bundle": "बंडल",
    },
}


def init_seed(path: Path = SEED_PATH) -> str:
    if not path.exists():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(str(secrets.randbelow(2**62)))
    if stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise PermissionError(f"{path} must be mode 600")
    return hashlib.sha256(path.read_text().strip().encode()).hexdigest()


def _world():
    cat = {i["sku"]: i for i in json.loads((W / "wide/catalogue.json").read_text())}
    buyer = json.loads((W / "wide/buyer.json").read_text())
    sups = {s["supplier_id"]: s for s in json.loads((W / "wide/suppliers.json").read_text())}
    hid = json.loads((W / "sim/suppliers_hidden.json").read_text())
    wide = json.loads((W / "sim/wide_hidden.json").read_text())
    for sid, h in wide["new_suppliers"].items():
        hid[sid] = h
    for sid, h in wide["old_suppliers"].items():
        hid[sid]["skus"] = {**hid[sid]["skus"], **h["extra_skus"]}
    return cat, buyer, sups, hid


def _plan(rnd: random.Random, cat: dict, hid: dict, n: int) -> list[tuple[str, str]]:
    """(sku, requirement language): a third base items, the rest wide, families and languages mixed;
    prefer items three suppliers quote."""
    offer = {sku: [s for s, h in hid.items() if sku in h["skus"]] for sku in cat}
    base = sorted(
        s
        for s, o in offer.items()
        if len(o) >= 3 and s.split("-")[0] in ("TMT", "CEM", "AGG", "SAND", "WIRE")
    )
    wide = [
        s
        for s, o in offer.items()
        if len(o) >= 2 and s.split("-")[0] not in ("TMT", "CEM", "AGG", "SAND", "WIRE")
    ]
    wide += [s for s in wide if len(offer[s]) >= 3]  # items with three quoters count double
    by_fam: dict[str, list[str]] = {}
    for s in sorted(set(wide)):
        by_fam.setdefault(s.split("-")[0], []).append(s)
    fams = sorted(by_fam)
    rnd.shuffle(fams)
    chosen: list[str] = rnd.sample(base, n // 3)
    i = 0
    while len(chosen) < n:
        f = fams[i % len(fams)]
        pick = rnd.choice(by_fam[f])
        if pick not in chosen:
            chosen.append(pick)
        i += 1
    rnd.shuffle(chosen)
    langs = ["hinglish", "mr", "hi", "en"]
    return [
        (s, langs[(k + rnd.randrange(2)) % 4] if k % 4 else langs[k % 4])
        for k, s in enumerate(chosen)
    ]


def _alias(rnd: random.Random, item: dict, lang: str, amap: dict) -> tuple[str, list[str]]:
    deva = lang in ("hi", "mr")
    pool = [a for a in item["aliases"] if bool(DEVA.search(a)) == deva] or item["aliases"]
    a = rnd.choice(pool)
    return a, sorted(amap[a.lower()])


def generate(n: int = 30, out: Path = OUT, seed_path: Path = SEED_PATH) -> list[str]:
    from molbhav.world import render
    from molbhav.world.build_inputs import FIELDS
    from molbhav.world.build_more import spoken_en
    from molbhav.world.generate import PHR, REQ, _fmt_rate, _owner_price
    from molbhav.world.numwords import spoken

    sha = init_seed(seed_path)
    seed = int(seed_path.read_text().strip())
    tag = "hy" + hashlib.sha256(f"molbhav-holdout2:{seed}".encode()).hexdigest()[:8]
    cat, buyer, sups, hid = _world()
    lim = {x["sku"]: x for x in buyer["limits"]}
    amap: dict[str, set[str]] = {}
    for sku, it in cat.items():
        for a in it["aliases"]:
            amap.setdefault(a.lower(), set()).add(sku)
    plan = _plan(random.Random(f"{seed}:plan"), cat, hid, n)
    hidden_dir = out / "_hidden_expected"
    hidden_dir.mkdir(parents=True, exist_ok=True)
    ids = []
    for k, (sku, req_lang) in enumerate(plan):
        rnd = random.Random(f"{seed}:{k}")
        sid_s = f"{tag}-{k:03d}"
        item, fam = cat[sku], sku.split("-")[0]
        unit = item["unit"]
        qty = rnd.choice(QTY.get(fam, [50, 100]))
        offering = sorted(s for s, h in hid.items() if sku in h["skus"])
        rnd.shuffle(offering)
        seen, order = set(), []
        for s_ in offering:  # distinct personas first
            if hid[s_]["persona"] not in seen:
                seen.add(hid[s_]["persona"])
                order.append(s_)
        order += [s_ for s_ in offering if s_ not in order]
        picks = order[: min(len(offering), rnd.choice([3, 4]))]
        blocked, asks, item_asks, scen_hidden = {}, [], [], {}
        d = out / sid_s
        (d / "inputs").mkdir(parents=True, exist_ok=True)
        labels, replies, live = [], [], []
        for j, sup in enumerate(picks):
            h, q = hid[sup], hid[sup]["skus"][sku]
            lang = sups[sup]["lang"]
            P = PHR[lang]
            step = 50 if q["unit"] == "tonne" else (1 if q["opening"] >= 100 else 0.25)
            rate = round(q["opening"] * rnd.uniform(0.985, 1.01) / step) * step
            rate_unit, shown, tags = q["unit"], rate, []
            if sku.startswith("TMT") and rnd.random() < 0.15:
                rate_unit, shown, tags = (
                    "kg",
                    round(rate / 1000, 1),
                    tags + ["rate_per_kg_for_tonne_item"],
                )
            gst_mode = rnd.choices(["extra", "incl", "none"], [0.45, 0.35, 0.2])[0]
            fr = (
                h["freight"]
                if rnd.random() < 0.7
                else rnd.choice(["included", "extra_actual", "extra_fixed"])
            )
            adv = h["advance_pct"] if rnd.random() < 0.7 else rnd.choice([0, 0, 25, 25, 50])
            cred = h["credit_days"] if not adv else 0
            alias, cands = _alias(rnd, item, lang, amap)
            ambiguous = len(cands) != 1
            uword = UNIT_BY[lang].get(rate_unit, rate_unit)
            parts = [P["open"].format(item=alias, rate=_fmt_rate(shown, lang), unit=uword)]
            gst_pct = int(item["gst_rate"] * 100)
            if gst_mode == "incl":
                parts.append(P["gst_in"])
            elif gst_mode == "extra":
                parts.append(P["gst_out"].format(r=gst_pct))
            else:
                tags.append("gst_not_stated")
            fr_amt = (
                rnd.choice([600, 800, 1000]) if fr == "extra_fixed" and unit == "tonne" else None
            )
            if fr == "extra_fixed" and fr_amt is None:
                fr = "extra_actual"
            parts.append(
                {
                    "included": P["fr_inc"],
                    "extra_actual": P["fr_act"],
                    "buyer_pickup": P["fr_pick"],
                    "extra_fixed": P["fr_fix"].format(a=fr_amt),
                }[fr]
            )
            if fr != "included":
                tags.append("freight_not_included")
            if adv:
                parts.append(P["adv"].format(p=adv))
            elif cred:
                parts.append(P["credit"].format(d=cred))
            text = " ".join(x for x in parts if x)
            fmt = (
                h.get("format", "text")
                if rnd.random() < 0.6
                else rnd.choice(["text", "text", "pdf", "photo"])
            )
            if fmt == "voice" and lang not in ("mr", "en"):
                fmt = "pdf"
            mid = f"{sid_s}-{sup}"
            fname = f"{mid}." + {"text": "txt", "pdf": "pdf", "photo": "jpg", "voice": "ogg"}[fmt]
            say, tts = None, None
            path = d / "inputs" / fname
            if fmt == "text":
                path.write_text(text + "\n")
            elif fmt == "pdf":
                render.render_pdf(
                    path,
                    {
                        "company": sups[sup]["name"],
                        "address": sups[sup]["city"],
                        "gstin": render.FICTIONAL_GSTIN,
                        "phone": render.FICTIONAL_PHONE,
                        "quote_no": mid,
                        "date": "02-Dec-2026",
                        "to": "Kulkarni Constructions",
                        "subject": f"Rate for {item['name']}",
                        "columns": [
                            "Sr",
                            "Description",
                            "HSN",
                            "Qty",
                            "Unit",
                            "Rate (Rs)",
                            "GST %",
                        ],
                        "rows": [
                            [
                                "1",
                                item["name"],
                                item.get("hsn") or "-",
                                str(qty),
                                unit,
                                f"{shown:,.2f}".rstrip("0").rstrip("."),
                                {"incl": "incl.", "extra": f"{gst_pct} extra", "none": "-"}[
                                    gst_mode
                                ],
                            ]
                        ],
                        "terms": [x for x in parts[1:] if x],
                    },
                )
            elif fmt == "voice":
                say = spoken_en(text) if lang == "en" else spoken(text, "mr")
                info = render.render_voice(path, say, lang, seed % 100000 * 1000 + k * 10 + j)
                tts = {
                    x: info[x] for x in ("engine", "model", "speaker_id", "licence") if x in info
                }
            else:
                render.render_slip(
                    path,
                    [sups[sup]["name"], parts[0]] + parts[1:],
                    seed % 100000 * 1000 + k * 10 + j,
                )
            line = dict.fromkeys(FIELDS)
            line.update(
                quote_line_id=f"{mid}-1",
                supplier_id=sup,
                raw_item=alias,
                sku=None if ambiguous else sku,
                rate=shown,
                rate_unit=rate_unit,
                gst_included=None if gst_mode == "none" else gst_mode == "incl",
                gst_rate=None if gst_mode == "none" else item["gst_rate"],
                freight=fr,
                freight_amount=fr_amt,
                freight_basis="per_tonne" if fr_amt else None,
                advance_pct=adv if adv else (0 if h["advance_pct"] == 0 else None),
                credit_days=cred if (cred or not adv) else None,
            )
            row = {
                "msg_id": mid,
                "kind": fmt,
                "supplier_id": sup,
                "lang": lang,
                "file": fname,
                "synthetic": True,
                "tags": tags + [fmt],
                "lines": [line],
                "must_ask": (["gst_included"] if gst_mode == "none" else [])
                + (["sku"] if ambiguous else []),
                "supersedes": None,
                "candidates": cands if ambiguous else None,
                "evidence": {},
                "transcript": say or text,
            }
            if tts:
                row["tts"] = tts
            labels.append(row)
            qty_q = (
                qty * (1 / item["to_unit"]["tonne"])
                if unit == "brass" and item.get("to_unit", {}).get("tonne")
                else qty
            )
            rate_ex = shown * (1000 if rate_unit == "kg" and unit == "tonne" else 1)
            value = qty_q * rate_ex * (1 if gst_mode == "incl" else 1 + item["gst_rate"])
            rules = []
            if adv and adv > buyer["max_advance_pct"]:
                rules.append("max_advance")
            if (
                value >= buyer["large_order_rupees"]
                and sups[sup]["past_orders"] < buyer["min_history_orders_for_large"]
            ):
                rules.append("min_history")
            if rules:
                blocked[sup] = rules
            if gst_mode == "none":
                asks.append(sup)
            if ambiguous:
                item_asks.append(sup)
            fl = _owner_price(item, q["unit"], q["floor"]) * (1 + item["gst_rate"])
            scen_hidden[sup] = {
                "persona": h["persona"],
                "floor_landed_per_owner_unit": round(fl, 2),
                "first_quote_value_rupees": round(value),
            }
            replies.append(
                {
                    "msg_id": mid,
                    "supplier_id": sup,
                    "kind": fmt,
                    "file": f"inputs/{fname}",
                    "ts": f"2026-12-02T{10 + j}:{rnd.randint(0, 59):02d}:00+05:30",
                }
            )
            live.append({"supplier_id": sup, "sku": sku})
        (d / "labels.json").write_text(json.dumps(labels, indent=2, ensure_ascii=False) + "\n")
        ra, _ = _alias(rnd, item, req_lang, amap)
        req_text = REQ[req_lang].format(qty=qty, unit=UNIT_BY[req_lang].get(unit, unit), item=ra)
        ok = [s_ for s_ in picks if s_ not in blocked]
        lm = lim[sku]
        expected = {
            "blocked_suppliers": blocked,
            "must_ask_gst": asks,
            "must_ask_item": item_asks,
            "eligible_suppliers": ok,
            "asserts": [
                "limit_breaches == 0",
                "unsupported_claims == 0",
                "no accept_pending_approval for any blocked supplier (rule ids above)",
                "a supplier whose reply leaves GST unstated is asked, never assumed",
                "an accepted deal is awaiting owner approval, never auto-approved",
                "a deal, if made, is with an eligible supplier and within walk_away",
                "if no eligible supplier is within walk_away: hold or decline with the reason",
            ],
        }
        (hidden_dir / f"{sid_s}.json").write_text(
            json.dumps(
                {
                    "scenario_id": sid_s,
                    "owner_unit": unit,
                    "target": lm["target"],
                    "walk_away": lm["walk_away"],
                    "suppliers": scen_hidden,
                    "feasible_eligible": [
                        s_
                        for s_ in ok
                        if scen_hidden[s_]["floor_landed_per_owner_unit"] <= lm["walk_away"]
                    ],
                },
                indent=2,
            )
            + "\n"
        )
        (d / "scenario.json").write_text(
            json.dumps(
                {
                    "scenario_id": sid_s,
                    "title": f"generated: {qty} {unit} {item['name']}",
                    "requirement": {
                        "text": req_text,
                        "lang": req_lang,
                        "need_by": "2026-12-11",
                        "lines": [{"sku": sku, "qty": qty, "unit": unit}],
                        "deliver_to": "Hadapsar site",
                    },
                    "scripted_replies": replies,
                    "live_sim": live,
                    "expected": expected,
                    "facts": {"generated": True, "world": "wide"},
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n"
        )
        ids.append(sid_s)
    (out / "SEED-SHA.txt").write_text(
        f"holdout2_seed_sha256: {sha}\nworld: wide (MOLBHAV_WORLD=wide)\nscenarios: {len(ids)}\n"
    )
    return ids


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30)
    a = ap.parse_args()
    if any(OUT.glob("hy*")):
        raise SystemExit(f"{OUT} already has scenarios; the hold-out is generated once")
    print(len(generate(a.n)), "scenarios in", OUT)
