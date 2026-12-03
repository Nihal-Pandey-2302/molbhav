"""Grow s00-labelled with 39+ more inputs (ids M01..) spread over kind x language, hard cases
over-represented. Labels are built from the same variables that write each input.

Called at the end of build_inputs.main(). Deterministic (fixed seeds); safe to re-run.
Voice: Marathi (Piper, CC BY-SA), English (Piper libritts_r, CC BY 4.0, US accent), Hindi and
'hinglish' (Piper Hindi voice reading Devanagari-transliterated Hinglish; CC BY-NC-SA, DEV ONLY,
tagged `dev_only_licence`).
"""

from __future__ import annotations

import json
import random
import re
from pathlib import Path

from molbhav.contracts import InboundMessage, to_json
from molbhav.world import render
from molbhav.world.build_inputs import FIELDS, IN, SC, THREAD
from molbhav.world.build_sim import SELLS
from molbhav.world.generate import PHR
from molbhav.world.numwords import spoken, words, words_en

ROOT = Path(__file__).resolve().parents[3]
CAT = {i["sku"]: i for i in json.loads((ROOT / "world/catalogue.json").read_text())}
REF = json.loads((ROOT / "world/prices_reference.json").read_text())
SUP = {s["supplier_id"]: s for s in json.loads((ROOT / "world/suppliers.json").read_text())}

# (kind, lang, count, changed_thread_indexes)
CELLS = (
    [("text", "hi", 2), ("text", "mr", 2), ("text", "en", 5), ("text", "hinglish", 1)]
    + [("pdf", "en", 1), ("pdf", "hinglish", 4), ("pdf", "hi", 4), ("pdf", "mr", 4)]
    + [("photo", "en", 2), ("photo", "hinglish", 4), ("photo", "hi", 3), ("photo", "mr", 2)]
    + [("voice", "hi", 2), ("voice", "mr", 2), ("voice", "hinglish", 4), ("voice", "en", 4)]
)
PROFILES = [
    {"gst": "none"}, {"kg": True, "fr": "extra_actual"}, {"words": True}, {"ambig": True}, {},
    {"gst": "none", "words": True}, {"fr": "extra_actual"}, {"kg": True, "words": True},
    {"ambig": True, "gst": "none"}, {"credit": True}, {"fr": "extra_fixed", "adv": True},
    {"gst": "none", "fr": "extra_actual"},
]
SKU_CYCLE = ["TMT-12-FE500D", "CEM-ULTRATECH-PPC", "TMT-16-FE500D", "AGG-20MM", "CEM-ACC-PPC",
             "TMT-10-FE500D", "SAND-MSAND", "WIRE-BIND-18G", "TMT-20-FE500D", "CEM-AMBUJA-PPC",
             "TMT-8-FE500D", "CEM-ULTRATECH-OPC53", "TMT-25-FE500D", "AGG-10MM"]
UNITS = {"TMT": "tonne", "CEM": "bag", "AGG": "tonne", "SAND": "tonne", "WIRE": "kg"}
CHANGED = {
    "en": "Sorry sir, the mill revised rates. New rate Rs {rate} per {unit}, rest same.",
    "hinglish": "Bhai maaf karna, rate badh gaya. Ab {rate} per {unit}, baaki sab same.",
    "hi": "सर माफ़ कीजिए, भाव बढ़ गया है। अब {rate} रुपये प्रति {unit}, बाकी सब वही।",
    "mr": "साहेब माफ करा, रेट वाढला आहे. आता {rate} रुपये प्रति {unit}, बाकी सर्व तेच.",
}
WORD_TERM = {"en": "Rate in words: Rupees {w} per {unit}.", "hinglish": "Rate in words: Rupees {w} per {unit}.",
             "hi": "भाव शब्दों में: {w} रुपये प्रति {unit}।", "mr": "रेट अक्षरी: {w} रुपये प्रति {unit}."}
HDR = {"hi": (["क्र.", "विवरण", "HSN", "मात्रा", "एकक", "दर (रु.)", "GST"], "कोटेशन", "शर्तें",
              "अधिकृत हस्ताक्षर"),
       "mr": (["अ.क्र.", "तपशील", "HSN", "प्रमाण", "एकक", "दर (रु.)", "GST"], "कोटेशन", "अटी व शर्ती",
              "अधिकृत स्वाक्षरी")}
# Hinglish written in Devanagari for TTS (Hindi voice)
HD = dict(PHR["hi"], open="भैया {item} का रेट {rate} प्रति {unit}।", gst_out="जीएसटी अलग से।",
          gst_in="जीएसटी इन्क्लूडेड।", fr_act="फ्रेट अलग से, जितना लगेगा।", fr_inc="साइट तक डिलीवरी फ्री।")


def _rate_str(n: float, lang: str, words_on: bool, deva_digits: bool) -> tuple[str, bool]:
    """(text, is_words). Rates under 1 million, integral or one decimal."""
    if words_on and float(n).is_integer():
        n = int(n)
        if lang == "en":
            return words_en(n), True
        if lang in ("hi", "mr"):
            return words(n, lang), True
        if n >= 1000:  # hinglish: '55 hazaar 800'
            return f"{n // 1000} hazaar" + (f" {n % 1000}" if n % 1000 else ""), True
    s = f"{n:,.0f}" if float(n).is_integer() else f"{n:,.1f}"
    if deva_digits:
        s = s.translate(str.maketrans("0123456789", "०१२३४५६७८९"))
    return s, False


def build_one(i: int, kind: str, lang: str, rnd: random.Random, prof: dict, changed: bool) -> dict:
    ambig = prof.get("ambig", False)
    kg = prof.get("kg", False)
    if ambig or kg:
        d = rnd.choice([12, 16, 20]) if ambig else rnd.choice([8, 10, 12, 16, 20, 25])
        sku = f"TMT-{d}-FE500D"
    else:
        sku = SKU_CYCLE[i % len(SKU_CYCLE)]
    item, fam = CAT[sku], sku.split("-")[0]
    qunit = UNITS[fam]
    gst_mode = prof.get("gst") or rnd.choice(["extra", "incl", "extra"])
    mid = REF[sku].get("_per_tonne") or REF[sku]["mid_ex_gst"]
    if fam in ("AGG", "SAND"):
        mid = REF[sku]["_per_tonne"]
    rate = mid * (1 + item["gst_rate"] if gst_mode == "incl" else 1) * rnd.uniform(0.97, 1.04)
    step = 50 if qunit == "tonne" else 1
    rate = max(step, round(rate / step) * step)
    rate_unit = qunit
    if kg:
        rate, rate_unit = round(rate / 1000 * 2) / 2, "kg"
    fr = prof.get("fr") or "included"
    fr_amt = None
    if fr == "extra_fixed":
        if qunit == "tonne":
            fr_amt = rnd.choice([600, 800, 1000])
        else:
            fr = "extra_actual"
    adv = cred = None
    if prof.get("adv"):
        adv = rnd.choice([25, 30, 50])
    elif prof.get("credit") or rnd.random() < 0.3:
        cred = rnd.choice([7, 10, 15])
    tl = "hi" if lang == "hinglish" and kind == "voice" else lang  # phrase set
    P = HD if lang == "hinglish" and kind == "voice" else PHR[lang]
    voice = kind == "voice"
    words_on = prof.get("words", False) or voice
    deva = tl in ("hi", "mr")
    # item phrase
    if ambig:
        d = int(sku.split("-")[1])
        if deva:
            names = {"hi": {12: "बारह", 16: "सोलह", 20: "बीस"}, "mr": {12: "बारा", 16: "सोळा", 20: "वीस"}}
            raw = f"{names[tl][d]} एमएम सरिया"
        else:
            raw = f"{d}mm saria" if lang != "en" else f"{d} mm TMT bar"
    else:
        pool = [a for a in item["aliases"] if (any("ऀ" <= c <= "ॿ" for c in a)) == deva]
        if fam == "TMT":
            pool = [a for a in pool if "Fe500D" in a or "fe500d" in a.lower()] or pool
        if fam == "WIRE":
            pool = [a for a in pool if "18" in a or "१८" in a] or pool
        raw = rnd.choice(pool or item["aliases"])
        if deva and fam == "TMT":
            raw += " Fe500D"
    rs, in_words = _rate_str(rate, tl if tl != "hinglish" else "hinglish", words_on,
                             lang == "mr" and not voice and rnd.random() < 0.5)
    unit_name = P["unit"].get(rate_unit, rate_unit)
    parts = [P["open"].format(item=raw, rate=rs, unit=unit_name)]
    ev = {"rate": rs}
    gp = int(item["gst_rate"] * 100)
    if gst_mode == "incl":
        parts.append(P["gst_in"])
        ev["gst_included"] = P["gst_in"]
    elif gst_mode == "extra":
        parts.append(P["gst_out"].format(r=gp))
        ev["gst_included"] = P["gst_out"].format(r=gp)
    fp = {"included": P["fr_inc"], "extra_actual": P["fr_act"],
          "extra_fixed": P["fr_fix"].format(a=fr_amt)}[fr]
    parts.append(fp)
    ev["freight"] = fp
    if adv:
        parts.append(P["adv"].format(p=adv))
        ev["advance_pct"] = parts[-1]
    elif cred:
        parts.append(P["credit"].format(d=cred))
        ev["credit_days"] = parts[-1]
    # label
    line = dict.fromkeys(FIELDS)
    gst_known = gst_mode != "none"
    line.update(
        raw_item=raw, sku=None if ambig else sku, rate=rate, rate_unit=rate_unit,
        gst_included=(gst_mode == "incl") if gst_known else None,
        gst_rate=item["gst_rate"] if gst_known else None, freight=fr, freight_amount=fr_amt,
        freight_basis="per_tonne" if fr_amt else None, advance_pct=adv, credit_days=cred,
        grade=item.get("grade") if (fam == "TMT" and not ambig) else (item.get("grade") if fam == "CEM" else None),
        brand=item.get("brand"))
    tags, must_ask, cands = [], [], None
    if not gst_known:
        tags.append("gst_not_stated")
        must_ask.append("gst_included")
    if kg:
        tags.append("rate_per_kg_for_tonne_item")
    if fr != "included":
        tags.append("freight_extra_actual" if fr == "extra_actual" else "freight_extra_fixed")
    if ambig:
        d = sku.split("-")[1]
        cands = [k for k in CAT if k.startswith(f"TMT-{d}-")]
        tags.append("ambiguous_item")
        must_ask.append("sku")
        line["grade"] = None
    if in_words:
        tags.append("number_in_words" if lang != "hinglish" or voice else "number_hazaar_style")
    return {"sku": sku, "fam": fam, "item": item, "raw": raw, "parts": parts, "line": line, "ev": ev, "tags": tags,
                "must_ask": must_ask, "cands": cands, "rate": rate, "rate_unit": rate_unit, "rs": rs, "P": P, "tl": tl,
                "gst_mode": gst_mode, "qunit": qunit, "gp": gp, "in_words": in_words, "fr": fr, "rate_words_n": None}


def spoken_en(text: str) -> str:
    text = text.replace("Fe500D", "F E five hundred D").replace("Rs", "rupees").replace("+", " plus ")
    text = text.replace("%", " percent")
    def num(m: re.Match) -> str:
        whole, _, frac = m.group().replace(",", "").partition(".")
        out = words_en(int(whole))
        return out + (" point " + " ".join(words_en(int(c)) for c in frac) if frac else "")

    return re.sub(r"\d[\d,]*(?:\.\d+)?", num, text)


def main() -> None:
    labels = [l for l in json.loads((SC / "labels.json").read_text()) if not l["msg_id"].startswith("M")]
    manifest = [m for m in json.loads((IN / "manifest.json").read_text()) if not m["msg_id"].startswith("M")]
    rnd_g = random.Random(20261202)
    n = 0
    supplier_rot: dict[str, int] = {}
    changed_done = {("text", "hi"): 1, ("text", "mr"): 1}  # 2nd item of these cells is a thread
    for kind, lang, count in CELLS:
        for c in range(count):
            n += 1
            mid = f"M{n:02d}"
            rnd = random.Random(f"{mid}")
            is_changed = kind == "text" and (kind, lang) in changed_done and c == changed_done[(kind, lang)]
            prof = {} if is_changed else dict(PROFILES[(n - 1) % len(PROFILES)])
            b = build_one(n, kind, lang, rnd, prof, is_changed)
            sells = [s for s, p in SELLS.items() if any(b["sku"].startswith(x) for x in p)]
            cands = [s for s in sells if SUP[s]["lang"] == lang] or [
                s for s in SUP if SUP[s]["lang"] == lang]
            k = supplier_rot.get(lang, 0)
            supplier_rot[lang] = k + 1
            sid = cands[k % len(cands)]
            ts = f"2026-12-0{2 + (n // 20)}T{9 + (n % 9):02d}:{(n * 7) % 60:02d}:00+05:30"
            text = " ".join(x for x in b["parts"] if x)
            extra = {}
            fname = {"text": f"{mid}.txt", "pdf": f"{mid}.pdf", "photo": f"{mid}.jpg", "voice": f"{mid}.ogg"}[kind]
            line = b["line"]
            tags = b["tags"] + ([f"{lang}_voice_dev_only_licence"] if kind == "voice" and lang in ("hi", "hinglish") else [])
            if kind == "text":
                (IN / fname).write_text(text + "\n")
                extra["transcript"] = text
                i0 = text.find(b["ev"]["rate"])
                extra["spans"] = {kk: {"msg_id": mid, "start": text.find(v), "end": text.find(v) + len(v), "text": v}
                                  for kk, v in b["ev"].items() if text.find(v) >= 0}
                del i0
            elif kind == "pdf":
                qty = rnd.choice([2, 5, 10]) if b["qunit"] == "tonne" else rnd.choice([200, 400]) if b["qunit"] == "bag" else 100
                qu = b["qunit"]
                if b["rate_unit"] == "kg" and qu == "tonne":  # rate per kg: quantity shown in kg too
                    qty, qu = qty * 1000, "kg"
                line["qty"], line["qty_unit"] = qty, qu
                terms = [x for x in b["parts"][1:] if x]
                gcell = {"incl": "incl.", "extra": f"{b['gp']} extra", "none": "-"}[b["gst_mode"]]
                row = ["1", b["raw"], b["item"].get("hsn") or "-", str(qty), qu, b["rs"], gcell]
                words_term = None
                if PROFILES[(n - 1) % 12].get("words"):
                    rn = int(b["rate"]) if float(b["rate"]).is_integer() else None
                    if rn is not None:
                        w = words_en(rn) if lang in ("en", "hinglish") else words(rn, lang)
                        words_term = WORD_TERM[lang].format(w=w, unit=b["P"]["unit"].get(b["rate_unit"], b["rate_unit"]))
                        terms.append(words_term)
                        if "number_in_words" not in tags:
                            tags.append("number_in_words")
                        row[5] = f"{b['rate']:,.0f}" if float(b["rate"]).is_integer() else f"{b['rate']:,.1f}"
                sup = SUP[sid]
                if lang in ("en", "hinglish"):
                    render.render_pdf(IN / fname, {
                        "company": sup["name"], "address": sup["city"], "gstin": render.FICTIONAL_GSTIN, "phone": render.FICTIONAL_PHONE,
                        "quote_no": f"Q/{mid}", "date": "02-Dec-2026", "to": "Kulkarni Constructions, Pune",
                        "subject": "Quotation", "color": rnd.choice(["#1f3a5f", "#7a1f1f", "#244a24"]),
                        "columns": ["Sr", "Description", "HSN", "Qty", "Unit", "Rate (Rs)", "GST %"],
                        "rows": [row], "terms": terms})
                else:
                    cols, title, tt, sign = HDR[lang]
                    render.render_pdf_image(IN / fname, {
                        "company": sup["name"], "address": sup["city"], "gstin": render.FICTIONAL_GSTIN, "phone": render.FICTIONAL_PHONE,
                        "title": title, "quote_no": f"Q/{mid}", "date": "02-12-2026", "to": "Kulkarni Constructions, Pune",
                        "columns": cols, "rows": [row], "terms": terms, "terms_title": tt, "signoff": sign}, seed=n)
                    tags.append("image_only_pdf")
                extra["rendered_with"] = "reportlab" if lang in ("en", "hinglish") else "PIL image-only PDF"
                extra["transcript"] = " | ".join([row[1], row[5], gcell] + terms)
            elif kind == "photo":
                render.render_slip(IN / fname, [SUP[sid]["name"]] + b["parts"], seed=3000 + n,
                                   ink=rnd.choice(["blue", "black", "dark"]))
                extra["slip_text"] = [SUP[sid]["name"]] + b["parts"]
                extra["rendered_with"] = "PIL, Kalam handwriting font, rotation/shadow/blur/JPEG"
            else:  # voice
                if lang == "en":
                    say = spoken_en(text)
                else:
                    say = spoken(text.replace("Fe500D", "फे पाँच सौ डी"), "mr" if lang == "mr" else "hi")
                vlang = {"hi": "hi", "mr": "mr", "hinglish": "hi", "en": "en"}[lang]
                info = render.render_voice(IN / fname, say, vlang, 4000 + n)
                extra["transcript"] = say
                extra["tts"] = info
                (ROOT / "world/voice_scripts" / f"{mid}.{lang}.txt").write_text(say + "\n")
            line["quote_line_id"], line["supplier_id"] = f"{mid}-1", sid
            labels.append({"msg_id": mid, "kind": kind, "supplier_id": sid, "lang": lang, "file": fname,
                           "synthetic": True, "tags": tags, "lines": [line], "must_ask": b["must_ask"],
                           "supersedes": None, "candidates": b["cands"], "evidence": b["ev"], **extra})
            manifest.append(json.loads(to_json(InboundMessage(
                msg_id=mid, thread_id=f"{THREAD}-{sid}", supplier_id=sid, ts=ts, kind=kind,  # type: ignore[arg-type]
                raw_path=None if kind == "text" else f"world/scenarios/s00-labelled/inputs/{fname}",
                raw_text=text if kind == "text" else None))))
            if is_changed:  # second message: the rate changes mid-thread
                mid2 = f"{mid}b"
                new_rate = round(b["rate"] * rnd.uniform(1.015, 1.03) / 50) * 50
                rs2, _ = _rate_str(new_rate, b["tl"], False, False)
                t2 = CHANGED[lang].format(rate=rs2, unit=b["P"]["unit"].get(b["rate_unit"], b["rate_unit"]))
                (IN / f"{mid2}.txt").write_text(t2 + "\n")
                l2 = dict(line, rate=new_rate, quote_line_id=f"{mid2}-1")
                labels.append({"msg_id": mid2, "kind": "text", "supplier_id": sid, "lang": lang,
                               "file": f"{mid2}.txt", "synthetic": True,
                               "tags": ["price_changes_in_thread"], "lines": [l2], "must_ask": b["must_ask"],
                               "supersedes": mid, "candidates": b["cands"], "evidence": {"rate": rs2},
                               "transcript": t2, "spans": {"rate": {"msg_id": mid2, "start": t2.find(rs2),
                                                                     "end": t2.find(rs2) + len(rs2), "text": rs2}}})
                labels[-2]["tags"] = labels[-2]["tags"] + ["price_changes_in_thread"]
                manifest.append(json.loads(to_json(InboundMessage(
                    msg_id=mid2, thread_id=f"{THREAD}-{sid}", supplier_id=sid, ts=ts[:11] + "17:30:00+05:30",
                    kind="text", raw_text=t2))))
    del rnd_g
    labels.sort(key=lambda x: (x["msg_id"][0] != "L", x["msg_id"]))
    (SC / "labels.json").write_text(json.dumps(labels, indent=2, ensure_ascii=False) + "\n")
    (IN / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    sc = json.loads((SC / "scenario.json").read_text())
    sc["description"] = (f"{len(labels)} labelled supplier messages across text, PDF, photo and voice "
                         "in Hindi, Marathi, Hinglish and English; true QuoteLine fields in labels.json. "
                         "L01-L20 are the original set; M01+ were added for per-format, per-language numbers.")
    (SC / "scenario.json").write_text(json.dumps(sc, indent=2) + "\n")
    print(f"labelled messages total: {len(labels)}")


if __name__ == "__main__":
    main()
