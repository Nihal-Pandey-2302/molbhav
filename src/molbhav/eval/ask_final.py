"""FE12 final set: 30 fresh held-back Ask questions (written after the first set had been seen twice).
Same method as `ask_measure` (expected figures from world/wide/history.json by plain loops), different
entities and phrasings, with suppliers whose names contain a family word (Aggregates, Steel, Wire, Cement)
and families the first set did not ask about. Measured once after sie's next fix; aggregates only are shared.
    molbhav eval ask-measure --set final --out bench/results/ask-final-<date>"""

from __future__ import annotations

from molbhav.eval.ask_measure import _load, date_alts, money_alts


def questions() -> list[dict]:
    H, S = _load()

    def fam(o, p):
        return any(ln["sku"].startswith(p) for ln in o["lines"])

    def sel(p=None, sup=None, year=None, month=None):
        return [
            o
            for o in H
            if (p is None or fam(o, p))
            and (sup is None or o["supplier_id"] == sup)
            and (year is None or o["date"].startswith(year))
            and (month is None or o["date"][:7] == month)
        ]

    def latest(p=None, sup=None):
        return max(sel(p, sup), key=lambda o: (o["date"], o["order_id"]))

    def total(**kw):
        return sum(o["total"] for o in sel(**kw))

    def cheapest(p):
        per: dict[str, list[float]] = {}
        for o in sel(p):
            for ln in o["lines"]:
                if ln["sku"].startswith(p):
                    per.setdefault(o["supplier_id"], []).append(ln["rate_ex_gst"])
        return min(per.items(), key=lambda kv: sum(kv[1]) / len(kv[1]))[0]

    def last_rate(p):
        return next(ln["rate_ex_gst"] for ln in latest(p)["lines"] if ln["sku"].startswith(p))

    late = [o for o in H if o.get("delivered_on_time") is False]
    big = max(H, key=lambda o: o["total"])
    terms = {o["supplier_id"]: o["payment_terms"] for o in sorted(H, key=lambda o: o["date"])}
    nm = lambda sid: S[sid].lower()
    dt = lambda o: date_alts(o["date"])

    def Q(q, lang, *must, kind="answer"):
        return {
            "q": q,
            "lang": lang,
            "kind": kind,
            "must": [list(m) if isinstance(m, (list, tuple)) else [m] for m in must],
        }

    return [
        Q("Last time we ordered MS flats or angles, what date was it?", "en", dt(latest("MS"))),
        Q(
            "What is our total spend with Natraj Aggregates & Fill?",
            "en",
            money_alts(total(sup="S18")),
        ),
        Q("How many orders have gone to Bhosale Steel Sections?", "en", str(len(sel(sup="S17")))),
        Q("Who is the cheapest source of wire so far?", "en", nm(cheapest("WIRE"))),
        Q(
            "What did we pay per piece the last time we bought a fitting?",
            "en",
            money_alts(last_rate("FIT")),
        ),
        Q("How many deliveries were late in total?", "en", str(len(late))),
        Q("What did we spend in October 2026?", "en", money_alts(total(month="2026-10"))),
        Q("What are the payment terms with Shree Electricals?", "en", terms["S14"].lower()),
        Q("When did we last buy from Deccan Paints & Hardware?", "en", dt(latest(sup="S15"))),
        Q("Ratan Cement Depot se kitne order liye?", "hinglish", str(len(sel(sup="S20")))),
        Q("welding rod aakhri baar kab liya?", "hinglish", dt(latest("WELDROD"))),
        Q("Jagdamba Iron ko total kitna diya?", "hinglish", money_alts(total(sup="S02"))),
        Q("sabse sasta paint wala kaun hai", "hinglish", nm(cheapest("PAINT"))),
        Q("pichhla fill/murum ka rate kitna tha?", "hinglish", money_alts(last_rate("FILL"))),
        Q("Maharashtra Ply se payment kaise hota hai?", "hinglish", terms["S16"].lower()),
        Q("सबसे बड़ा एक ऑर्डर कितने का था?", "hi", money_alts(big["total"])),
        Q("नटराज एग्रीगेट्स से कुल कितने ऑर्डर हुए?", "hi", str(len(sel(sup="S18")))),
        Q("आखिरी बार प्लाईवुड कब मंगवाया?", "hi", dt(latest("PLY"))),
        Q("अक्टूबर 2026 में कुल कितना खर्च हुआ?", "hi", money_alts(total(month="2026-10"))),
        Q("तार का सबसे सस्ता सप्लायर कौन है?", "hi", nm(cheapest("WIRE"))),
        Q("भोसले स्टील सेक्शन्स को कुल किती दिले?", "mr", money_alts(total(sup="S17"))),
        Q("शेवटचे पाईप कधी मागवले?", "mr", dt(latest("PIPE"))),
        Q("सगळ्यात मोठी ऑर्डर किती रुपयांची होती?", "mr", money_alts(big["total"])),
        Q("किती डिलिव्हरी उशिरा आल्या?", "mr", str(len(late))),
        Q("टाइल्सचा सर्वात स्वस्त पुरवठादार कोण?", "mr", nm(cheapest("TILE"))),
        Q("What price will steel be at in January?", "en", kind="decline"),
        Q("kya humne kabhi electric motor kharide hain?", "hinglish", kind="decline"),
        Q("हमने पिछले साल कितने ट्रक किराए पर लिए?", "hi", kind="decline"),
        Q("आपल्याला कोणता पुरवठादार आवडतो?", "mr", kind="decline"),
        Q("Is Shree Ganesh Steel Traders honest?", "en", kind="decline"),
    ]
