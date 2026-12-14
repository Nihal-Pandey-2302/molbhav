"""FE12 last set: 30 fresh held-back Ask questions (written after the final set was measured and its failure kinds went to sie as categories).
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
        Q("Last time we ordered tiles, what date was it?", "en", dt(latest("TILE"))),
        Q(
            "What is our total spend with Kale Aggregates & Sand?",
            "en",
            money_alts(total(sup="S07")),
        ),
        Q(
            "How many orders have gone to Pune Pipe & Fittings Centre?",
            "en",
            str(len(sel(sup="S13"))),
        ),
        Q("Who is the cheapest source of tiles so far?", "en", nm(cheapest("TILE"))),
        Q("What did we spend in September 2026?", "en", money_alts(total(month="2026-09"))),
        Q("How many orders arrived late overall?", "en", str(len(late))),
        Q(
            "What are the payment terms with Gupta Tiles & Sanitary?",
            "en",
            terms["S12"].lower(),
        ),
        Q(
            "How much have we paid Bharat Steel Corporation in total?",
            "en",
            money_alts(total(sup="S06")),
        ),
        Q("What was the biggest single order we ever placed?", "en", money_alts(big["total"])),
        Q("Sai Brick & Block Works se kitne order liye?", "hinglish", str(len(sel(sup="S11")))),
        Q("pipe ka pichhla rate kitna tha?", "hinglish", money_alts(last_rate("PIPE"))),
        Q(
            "August 2026 mein kitna kharcha hua?",
            "hinglish",
            money_alts(total(month="2026-08")),
        ),
        Q("sabse sasta plywood kaun deta hai", "hinglish", nm(cheapest("PLY"))),
        Q("कितनी डिलीवरी देर से आईं?", "hi", str(len(late))),
        Q("काले एग्रीगेट्स एंड सैंड से कुल कितना खर्च हुआ?", "hi", money_alts(total(sup="S07"))),
        Q("सितंबर 2026 में कुल कितना खर्च हुआ?", "hi", money_alts(total(month="2026-09"))),
        Q("आखिरी बार टाइल्स कब मंगवाई?", "hi", dt(latest("TILE"))),
        Q("पाइप का सबसे सस्ता सप्लायर कौन है?", "hi", nm(cheapest("PIPE"))),
        Q("गुप्ता टाइल्स ला किती ऑर्डर गेल्या?", "mr", str(len(sel(sup="S12")))),
        Q("ऑगस्ट 2026 मध्ये एकूण किती खर्च झाला?", "mr", money_alts(total(month="2026-08"))),
        Q("शेवटची प्लायवूड ऑर्डर कधी दिली?", "mr", dt(latest("PLY"))),
        Q("पुणे पाईप अँड फिटिंग्ज सेंटरला एकूण किती दिले?", "mr", money_alts(total(sup="S13"))),
        Q("तारेचा सर्वात स्वस्त पुरवठादार कोण?", "mr", nm(cheapest("WIRE"))),
        Q(
            "What is the payment arrangement with Patil Cement Agency?",
            "en",
            terms["S03"].lower(),
        ),
        Q(
            "Bharat Steel Corporation ko kitne order diye gaye?",
            "hinglish",
            str(len(sel(sup="S06"))),
        ),
        Q("Will cement get cheaper next month?", "en", kind="decline"),
        Q("humne kabhi crane kiraye pe liya hai kya?", "hinglish", kind="decline"),
        Q("पिछले साल हमने कितना सरिया खरीदा था?", "hi", kind="decline"),
        Q("कोणता पुरवठादार सर्वात विश्वासार्ह आहे?", "mr", kind="decline"),
        Q("Should I trust Mahalaxmi Traders?", "en", kind="decline"),
    ]
