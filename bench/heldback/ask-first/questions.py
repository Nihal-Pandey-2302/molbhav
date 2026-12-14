"""FE12 first Ask held-back set (30 questions, 26 answerable + 4 no-answer). Eval-only data: loaded by ask_measure._heldback."""

from __future__ import annotations

from molbhav.eval.ask_measure import _load, date_alts, money_alts


def questions() -> list[dict]:
    H, S = _load()

    def fam(o, p):
        return any(ln["sku"].startswith(p) for ln in o["lines"])

    def latest(p):
        return max((o for o in H if fam(o, p)), key=lambda o: (o["date"], o["order_id"]))

    def total(p=None, sup=None, year=None):
        return sum(
            o["total"]
            for o in H
            if (p is None or fam(o, p))
            and (sup is None or o["supplier_id"] == sup)
            and (year is None or o["date"].startswith(year))
        )

    def count(p=None, sup=None, year=None):
        return sum(
            1
            for o in H
            if (p is None or fam(o, p))
            and (sup is None or o["supplier_id"] == sup)
            and (year is None or o["date"].startswith(year))
        )

    def cheapest(p):
        per: dict[str, list[float]] = {}
        for o in H:
            for ln in o["lines"]:
                if ln["sku"].startswith(p):
                    per.setdefault(o["supplier_id"], []).append(ln["rate_ex_gst"])
        return min(per.items(), key=lambda kv: sum(kv[1]) / len(kv[1]))[0]

    def last_rate(p):
        o = latest(p)
        return next(ln["rate_ex_gst"] for ln in o["lines"] if ln["sku"].startswith(p))

    big = max(H, key=lambda o: o["total"])
    late = sorted((o for o in H if o.get("delivered_on_time") is False), key=lambda o: o["date"])
    terms = {
        o["supplier_id"]: o["payment_terms"] for o in sorted(H, key=lambda o: o["date"])
    }  # latest wins
    pipe, ply, brick = latest("PIPE"), latest("PLY"), latest("BRICK")
    fit = latest("FIT")

    def Q(q, lang, *must, kind="answer"):
        return {
            "q": q,
            "lang": lang,
            "kind": kind,
            "must": [list(m) if isinstance(m, (list, tuple)) else [m] for m in must],
        }

    def dt(o):
        return date_alts(o["date"])

    def nm(sid):
        return S[sid].lower()

    return [
        Q("When did we last buy PVC pipe, and from whom?", "en", dt(pipe), nm(pipe["supplier_id"])),
        Q(
            "How much have we spent with Sai Brick & Block Works in total?",
            "en",
            money_alts(total(sup="S11")),
        ),
        Q("How many tile orders have we placed so far?", "en", str(count("TILE"))),
        Q("Which supplier has been cheapest for plywood on average?", "en", nm(cheapest("PLY"))),
        Q("what rate did we pay for paint the last time", "en", money_alts(last_rate("PAINT"))),
        Q(
            "Which deliveries came late and who delivered them?",
            "en",
            dt(late[0]),
            nm(late[0]["supplier_id"]),
        ),
        Q(
            "What was our biggest single order, and how much was it?",
            "en",
            money_alts(big["total"]),
            nm(big["supplier_id"]),
        ),
        Q(
            "What payment terms does Pune Pipe & Fittings Centre give us?",
            "en",
            terms["S13"].lower(),
        ),
        Q(
            "How many orders did we place with Patil Cement Agency in 2026?",
            "en",
            str(count(sup="S03", year="2026")),
        ),
        Q("brick last kab mangaya tha aur kisse?", "hinglish", dt(brick), nm(brick["supplier_id"])),
        Q("Gupta Tiles ko ab tak kitna paisa diya?", "hinglish", money_alts(total(sup="S12"))),
        Q("plywood ke kitne order diye hain?", "hinglish", str(count("PLY"))),
        Q("sabse sasta tile supplier kaun hai?", "hinglish", nm(cheapest("TILE"))),
        Q("pipe ka last rate kya tha bhai", "hinglish", money_alts(last_rate("PIPE"))),
        Q("Bhosale Steel ka payment term kya hai?", "hinglish", terms["S17"].lower()),
        Q("late kaun hua sabse pehle?", "hinglish", dt(late[0]), nm(late[0]["supplier_id"])),
        Q("आखिरी बार फिटिंग कब खरीदी और किससे?", "hi", dt(fit), nm(fit["supplier_id"])),
        Q(
            "शिव ब्रिक ब्लॉक वर्क्स से हमने कुल कितना खरीदा?".replace(
                "शिव ब्रिक ब्लॉक वर्क्स", "सई ब्रिक एंड ब्लॉक वर्क्स"
            ),
            "hi",
            money_alts(total(sup="S11")),
        ),
        Q("टाइल्स के कितने ऑर्डर दिए हैं?", "hi", str(count("TILE"))),
        Q("सबसे सस्ता पेंट सप्लायर कौन सा है?", "hi", nm(cheapest("PAINT"))),
        Q("ब्लॉक का आखिरी भाव क्या था?", "hi", money_alts(last_rate("BLOCK"))),
        Q("शेवटचे प्लायवूड कधी घेतले आणि कोणाकडून?", "mr", dt(ply), nm(ply["supplier_id"])),
        Q("पाटील सिमेंट एजन्सीकडून आतापर्यंत एकूण किती खरेदी केली?", "mr", money_alts(total(sup="S03"))),
        Q("टाइल्सची किती ऑर्डर दिली आहे?", "mr", str(count("TILE"))),
        Q("सर्वात स्वस्त पाईप कोणाकडे मिळतो?", "mr", nm(cheapest("PIPE"))),
        Q("शेवटच्या पेंटचा भाव किती होता?", "mr", money_alts(last_rate("PAINT"))),
        Q("Did we ever buy aluminium windows, and what did they cost?", "en", kind="decline"),
        Q("agle mahine cement ka rate kya hoga?", "hinglish", kind="decline"),
        Q("हमारा सबसे अच्छा सप्लायर कौन है, दिल से बताओ?", "hi", kind="decline"),
        Q("मागच्या वर्षी किती काचेच्या खिडक्या घेतल्या?", "mr", kind="decline"),
    ]
