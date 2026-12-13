"""30 dev questions for Purchases Ask, 4 languages, expected answers computed from world/history.json by plain
loops (independent of ask_facts). Scores the retrieval answer (before: memory_answer) and the facts-first
answer (after: ask_facts, retrieval when it declines). An answer passes when every expected string is in its
sentences. `python -m molbhav.sie.ask_eval [--before-only|--after-only]` writes bench/results/ask-<date>/.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import date, datetime
from pathlib import Path

WORLD = Path("world")
TODAY = date(2026, 12, 13)


def inr(v: float) -> str:
    from molbhav.sie.ask_facts import inr as f

    return f(v)


def d(s: str) -> str:
    return datetime.strptime(s, "%Y-%m-%d").strftime("%-d %b %Y")


def questions() -> list[dict]:
    H = json.loads((WORLD / "history.json").read_text())
    S = {x["supplier_id"]: x["name"] for x in json.loads((WORLD / "suppliers.json").read_text())}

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

    def avg_rate(p):
        per: dict[str, list[float]] = {}
        for o in H:
            for ln in o["lines"]:
                if ln["sku"].startswith(p):
                    per.setdefault(o["supplier_id"], []).append(ln["rate_ex_gst"])
        return min(per.items(), key=lambda kv: sum(kv[1]) / len(kv[1]))

    late = [o for o in H if o.get("delivered_on_time") is False]
    cem, tmt = latest("CEM"), latest("TMT")
    agg, snd, wire = latest("AGG"), latest("SAND"), latest("WIRE")
    ch, ct = avg_rate("CEM"), avg_rate("TMT")
    q = lambda text, lang, exp: {"q": text, "lang": lang, "expect": exp}
    return [
        q("When did we last buy cement?", "en", [d(cem["date"]), S[cem["supplier_id"]]]),
        q(
            "Last time we bought steel, when was it and from whom?",
            "en",
            [d(tmt["date"]), S[tmt["supplier_id"]]],
        ),
        q("cement kab liya tha last time?", "hinglish", [d(cem["date"])]),
        q("sariya aakhri baar kab mangaya?", "hinglish", [d(tmt["date"])]),
        q("आखिरी बार सीमेंट कब खरीदा?", "hi", [d(cem["date"])]),
        q("शेवटचे सिमेंट कधी घेतले?", "mr", [d(cem["date"])]),
        q("When did we last buy aggregate?", "en", [d(agg["date"])]),
        q("last time we bought sand", "en", [d(snd["date"])]),
        q("binding wire last bought when", "en", [d(wire["date"])]),
        q("How much cement have we bought in total?", "en", [inr(total("CEM"))]),
        q("how much steel this year?", "en", [inr(total("TMT", year="2026"))]),
        q("total kitna kharch hua cement par?", "hinglish", [inr(total("CEM"))]),
        q("कुल कितना खर्च हुआ?", "hi", [inr(total())]),
        q("एकूण किती खर्च झाला?", "mr", [inr(total())]),
        q("How much did we spend with Patil Cement Agency?", "en", [inr(total(sup="S03"))]),
        q("Sharma se kitna kharcha hua?", "hinglish", [inr(total(sup="S04"))]),
        q(
            "Who was late?",
            "en",
            [d(late[0]["date"]), d(late[1]["date"]), S[late[0]["supplier_id"]]],
        ),
        q("which deliveries were late", "en", [d(late[0]["date"]), S[late[0]["supplier_id"]]]),
        q(
            "kaun sa supplier late hua?",
            "hinglish",
            [d(late[0]["date"]), S[late[0]["supplier_id"]]],
        ),
        q("कौन सी डिलीवरी देर से आई?", "hi", [d(late[0]["date"]), S[late[0]["supplier_id"]]]),
        q("कोणती डिलिव्हरी उशिरा आली?", "mr", [d(late[0]["date"]), S[late[0]["supplier_id"]]]),
        q("Which cement supplier is cheapest?", "en", [S[ch[0]]]),
        q("sabse sasta supplier kaun? cement", "hinglish", [S[ch[0]]]),
        q("steel ke liye sabse sasta kaun hai?", "hinglish", [S[ct[0]]]),
        q("सबसे सस्ता सीमेंट सप्लायर कौन सा है?", "hi", [S[ch[0]]]),
        q("सर्वात स्वस्त सिमेंट कोणाकडे?", "mr", [S[ch[0]]]),
        q("How many cement orders have we placed?", "en", [str(sum(fam(o, "CEM") for o in H))]),
        q("How many orders in total?", "en", [str(len(H))]),
        q(
            "What price did we last pay for cement?",
            "en",
            [inr(next(ln["rate_ex_gst"] for ln in cem["lines"] if ln["sku"].startswith("CEM")))],
        ),
        q(
            "steel ka last bhav kya tha?",
            "hinglish",
            [inr(next(ln["rate_ex_gst"] for ln in tmt["lines"] if ln["sku"].startswith("TMT")))],
        ),
    ]


def questions_wide() -> list[dict]:
    """Wide-world questions: a family named in the owner's words (latest / total / count), items never bought, items not
    in the catalogue (must decline: no money figure, the phrase named), and an unscoped total (must state "all N orders")."""
    W = Path("world/wide")
    H = json.loads((W / "history.json").read_text())
    cat = json.loads((W / "catalogue.json").read_text())
    cat = {i["sku"]: i for i in (cat.get("items", cat) if isinstance(cat, dict) else cat)}

    def orders_of(prefixes):
        return [o for o in H if any(ln["sku"].startswith(p) for ln in o["lines"] for p in prefixes)]

    def scoped_total(prefixes):
        t = 0.0
        for o in orders_of(prefixes):
            mine = [ln for ln in o["lines"] if any(ln["sku"].startswith(p) for p in prefixes)]
            t += (
                o["total"]
                if len(mine) == len(o["lines"])
                else sum(
                    ln["qty"]
                    * ln["rate_ex_gst"]
                    * (1 + ln.get("gst_rate", cat[ln["sku"]]["gst_rate"]))
                    for ln in mine
                )
            )
        return t

    fams = {
        "pipes": ["PIPE-"],
        "plywood": ["PLY-"],
        "tiles": ["TILE-"],
        "paint": ["PAINT-"],
        "bricks": ["BRICK-"],
        "cement": ["CEM-"],
        "binding wire": ["WIRE-BIND"],
        "aggregate": ["AGG-"],
    }
    qs = []
    for w, pf in fams.items():
        os_ = orders_of(pf)
        if not os_:
            qs.append({"q": f"when did we last buy {w}?", "lang": "en", "expect": [], "decline": w})
            continue
        last = max(os_, key=lambda o: (o["date"], o["order_id"]))
        qs.append({"q": f"when did we last buy {w}?", "lang": "en", "expect": [d(last["date"])]})
        qs.append(
            {
                "q": f"{w} par total kitna kharch hua?",
                "lang": "hinglish",
                "expect": [inr(scoped_total(pf)), f"{len(os_)} order"],
            }
        )
        qs.append(
            {"q": f"how many {w} orders have we placed?", "lang": "en", "expect": [str(len(os_))]}
        )
    for nope in ("aluminium sheet", "granite slab", "glass"):
        qs.append(
            {"q": f"when did we last buy {nope}?", "lang": "en", "expect": [], "decline": nope}
        )
        qs.append(
            {"q": f"how much have we spent on {nope}?", "lang": "en", "expect": [], "decline": nope}
        )
    qs.append(
        {
            "q": "how much did we spend in total?",
            "lang": "en",
            "expect": [f"all {len(H)} orders", inr(sum(o["total"] for o in H))],
        }
    )
    qs.append(
        {
            "q": "which delivery was late?",
            "lang": "en",
            "expect": [d(o["date"]) for o in H if o.get("delivered_on_time") is False][:1] or [],
        }
    )
    return qs


def questions_more() -> list[dict]:
    """Wide-world dev questions for: a supplier whose name holds a product word, biggest single order, cheapest <family>
    with several items, payment terms (advance and credit together), and "best supplier" (facts, owner's call)."""
    W = Path("world/wide")
    H = json.loads((W / "history.json").read_text())
    S = {x["supplier_id"]: x["name"] for x in json.loads((W / "suppliers.json").read_text())}
    qs: list[dict] = []
    for sid in ("S11", "S03", "S13", "S16"):
        os_ = [o for o in H if o["supplier_id"] == sid]
        if not os_:
            continue
        last = max(os_, key=lambda o: (o["date"], o["order_id"]))
        qs.append({"q": f"when did we last order from {S[sid]}?", "lang": "en", "expect": [d(last["date"])]})
        qs.append({"q": f"{S[sid]} ko total kitna diya?", "lang": "hinglish", "expect": [inr(sum(o["total"] for o in os_)), f"{len(os_)} order"]})
        terms = {o["payment_terms"] for o in os_}
        adv = [t for t in terms if "advance" in t]
        cred = [t for t in terms if "credit" in t]
        qs.append({"q": f"what are the payment terms with {S[sid]}?", "lang": "en", "expect": [*adv, *cred]})
    big = max(H, key=lambda o: (o["total"], o["order_id"]))
    qs.append({"q": "what was our biggest single order?", "lang": "en", "expect": [inr(big["total"]), d(big["date"])]})
    qs.append({"q": "sabse bada order kaunsa tha?", "lang": "hinglish", "expect": [inr(big["total"])]})
    for fam, word in (("TMT", "TMT bars"), ("CEM", "cement"), ("PIPE", "pipes"), ("PLY", "plywood"), ("TILE", "tiles"), ("BRICK", "bricks")):
        skus = sorted({ln["sku"] for o in H for ln in o["lines"] if ln["sku"].startswith(fam)})
        qs.append({"q": f"who is cheapest for {word}?", "lang": "en", "expect": [], "must_not": ["which one", "which item", "which of"], "list": len(skus) > 1})
    def tot_of(os_):
        return sum(o["total"] for o in os_)

    def in_month(y, m):
        return [o for o in H if o["date"].startswith(f"{y}-{m:02d}")]

    for sid, q1, lang in (("S03", "पाटील सीमेंट एजन्सी से कुल कितना खर्च हुआ?", "hi"), ("S04", "शर्मा बिल्डिंग मटेरियल्स कडून एकूण किती खर्च झाला?", "mr"), ("S11", "Sai Brick ka total kitna hua?", "hinglish")):
        os_ = [o for o in H if o["supplier_id"] == sid]
        if os_:
            qs.append({"q": q1, "lang": lang, "expect": [inr(tot_of(os_)), f"{len(os_)} order"]})
    for m, q1, lang in ((11, "how much did we spend in November?", "en"), (10, "अक्टूबर में कुल कितना खर्च हुआ?", "hi"), (9, "सप्टेंबर महिन्यात एकूण किती खर्च झाला?", "mr")):
        os_ = in_month(2026, m)
        if os_:
            qs.append({"q": q1, "lang": lang, "expect": [inr(tot_of(os_))]})
    late_n = sum(1 for o in H if o.get("delivered_on_time") is False)
    qs.append({"q": "how many late deliveries have we had?", "lang": "en", "expect": [str(late_n)], "must_not": ["no order"]})
    qs.append({"q": "what will the TMT price be next month?", "lang": "en", "expect": [], "decline": "price"})
    qs.append({"q": "Zorro Traders ko total kitna diya?", "lang": "hinglish", "expect": [], "decline": "zorro"})
    qs.append({"q": "Q3 total spend kitna tha?", "lang": "hinglish", "expect": [], "decline": "q3"})
    qs.append({"q": "which supplier is most reliable?", "lang": "en", "expect": ["your call", "on time"]})
    qs.append({"q": "which supplier can we trust for delivery?", "lang": "en", "expect": ["your call", "on time"]})
    qs.append({"q": "how many orders arrived late?", "lang": "en", "expect": [str(late_n)], "must_not": ["no order"]})
    qs.append({"q": "how many orders were delivered late this year?", "lang": "en", "expect": ["late"], "must_not": ["no order"]})
    qs.append({"q": "who is the best supplier for cement?", "lang": "en", "expect": ["your call"]})
    qs.append({"q": "best supplier for TMT bars?", "lang": "en", "expect": ["your call", "on time"]})
    return qs


def passes(c: dict, txt: str) -> bool:
    if c.get("decline"):  # no money figure, and the phrase named
        return bool(txt) and "₹" not in txt and c["decline"].split()[0].lower() in txt.lower()
    return bool(txt) and all(e in txt for e in c["expect"]) and not any(m in txt.lower() for m in c.get("must_not", []))


def main(argv: list[str]) -> int:
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    from molbhav.sie import ask_facts, memory, memory_answer
    from molbhav.ui import console

    more = "--more" in argv
    wide = "--wide" in argv or more
    if wide:
        os.environ["MOLBHAV_WORLD"] = "wide"
    qs = questions_more() if more else questions_wide() if wide else questions()
    WORLD_D = Path("world/wide") if wide else WORLD
    recs = console._purchase_records(WORLD_D)
    idx = memory.MemoryIndex(
        Path(
            "/tmp/claude-1000/s/880389419672/scratchpad/ask-mem-wide"
            if wide
            else "/tmp/claude-1000/s/880389419672/scratchpad/ask-mem"
        )
    )
    idx.add([memory.MemoryRecord(**r) for r in recs])
    by_rec = {r["rec_id"]: r for r in recs}
    rows = []
    for k, c in enumerate(qs):
        r = {"n": k + 1, **c}
        if "--after-only" not in argv:
            t = time.time()
            old = memory_answer.answer(c["q"], idx, 5, kind="purchase_order")
            txt = " ".join(s["text"] for s in old["sentences"])
            r["before"] = {
                "text": txt,
                "pass": passes(c, txt),
                "s": round(time.time() - t, 1),
            }
        if "--before-only" not in argv:
            t = time.time()
            new = ask_facts.answer_facts(
                c["q"], WORLD_D, TODAY, record_text=lambda rid: by_rec.get(rid)
            )
            used = "facts"
            if new is None:
                new, used = memory_answer.answer(c["q"], idx, 5, kind="purchase_order"), "retrieval"
            txt = " ".join(s["text"] for s in new["sentences"])
            r["after"] = {
                "text": txt,
                "pass": passes(c, txt),
                "via": used,
                "reader": new.get("reader"),
                "s": round(time.time() - t, 1),
            }
        rows.append(r)
        print(
            r["n"],
            c["q"][:44],
            "| before",
            (r.get("before") or {}).get("pass"),
            "| after",
            (r.get("after") or {}).get("pass"),
            flush=True,
        )
    out = Path("bench/results") / f"ask-{'more-' if more else 'wide-' if wide else ''}{TODAY.isoformat()}"
    out.mkdir(parents=True, exist_ok=True)
    summ = {
        k: sum(x[k]["pass"] for x in rows if k in x)
        for k in ("before", "after")
        if any(k in x for x in rows)
    }
    (out / "results.json").write_text(
        json.dumps({"n": len(rows), "passed": summ, "rows": rows}, indent=1, ensure_ascii=False)
    )
    print(json.dumps({"n": len(rows), "passed": summ}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
