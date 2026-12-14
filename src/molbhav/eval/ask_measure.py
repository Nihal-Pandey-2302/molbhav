"""FE12: Purchases Ask on eval's held-back questions. 30 questions in four languages about the wide-world
purchase history (families sie's own dev set does not use: pipes, tiles, plywood, paint, sections, bricks,
fittings), written by eval alone; expected answers are computed here by plain loops from
world/wide/history.json (the file the console builds the owner's memory from), independent of
`molbhav.sie.ask_facts`. Four questions have no answer in the records (never bought, a forecast, an
opinion): the right behaviour is to decline without inventing a figure.

Scores `molbhav.sie.memory_answer.answer` as the console calls it (facts first, retrieval after): correct
(every expected figure/name present), wrong-number (an amount or date present that is not the expected one),
unanswered (no sentence), declined-correctly, invented (a decline question answered with figures); latency.
    molbhav eval ask-measure --out bench/results/ask-heldback-<date>
Needs SIE Serverless (Gemma, bge-m3 embeddings) and the local reranker only through MemoryIndex.search."""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WIDE = ROOT / "world" / "wide"
DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def _load():
    H = json.loads((WIDE / "history.json").read_text())
    S = {x["supplier_id"]: x["name"] for x in json.loads((WIDE / "suppliers.json").read_text())}
    return H, S


def date_alts(s: str) -> list[str]:
    d = datetime.strptime(s, "%Y-%m-%d")
    return [
        d.strftime("%-d %b %Y").lower(),
        d.strftime("%-d %B %Y").lower(),
        s,
        d.strftime("%d/%m/%Y"),
    ]


def money_alts(v: float) -> list[str]:
    return [f"{round(v):d}", f"{v:.2f}"]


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


def _norm(t: str) -> str:
    t = t.translate(DEV_DIGITS).lower()
    t = re.sub(r"[₹]|\brs\.?\b|\brupees?\b|\binr\b", " ", t)
    return re.sub(r"(?<=\d),(?=\d)", "", t)


def text_of(ans: dict) -> str:
    parts = [s["text"] for s in ans.get("sentences") or []]
    if ans.get("computed"):
        parts.append(json.dumps(ans["computed"], ensure_ascii=False))
    return " ".join(parts)


def classify(case: dict, ans: dict) -> str:
    txt = _norm(text_of(ans))
    figures = re.findall(r"\d{3,}|\d{1,2}\s+[a-z]{3,9}\s+\d{4}|\d{4}-\d{2}-\d{2}", txt)
    if case["kind"] == "decline":
        said_no = re.search(
            r"nahi pata|don't know|do not know|no record|not found|no purchase|नहीं पता|रिकॉर्ड में नहीं|माहित नाही|नोंद नाही|कोणतीही नोंद",
            txt,
        )
        return "declined" if (not figures or said_no) else "invented"
    if not txt.strip():
        return "unanswered"
    ok = all(any(_norm(a) in txt for a in alts) for alts in case["must"])
    if ok:
        return "correct"
    if re.search(r"(कौन सा|कौन सी|कोणता|कोणती|kaun sa|which [a-z ]+)\?", txt) and not re.search(
        r"\d{4,}", txt.split("?")[-1]
    ):
        return "asked_back"  # asked which item instead of answering: safe, but not an answer
    return "wrong_number" if figures else "wrong"


def _heldback(name: str):
    import importlib.util

    f = Path(__file__).resolve().parents[3] / "bench" / "heldback" / name / "questions.py"
    if not f.exists():
        raise SystemExit(f"held-back set missing: {f} (eval-only data, not in src)")
    spec = importlib.util.spec_from_file_location("heldback_" + name.replace("-", "_"), f)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def run(out: Path, limit: int | None = None, which: str = "first") -> Path:
    os.environ["MOLBHAV_WORLD"] = "wide"
    os.environ.setdefault("MOLBHAV_SIE_MODE", "live")
    from molbhav.sie import memory, memory_answer
    from molbhav.ui import console

    out.mkdir(parents=True, exist_ok=True)
    if which == "last":
        allq = _heldback("ask-last-30").questions()
    elif which == "final":
        allq = _heldback("ask-final").questions()
    else:
        allq = questions()
    qs = allq[:limit] if limit else allq
    recs = console._purchase_records(WIDE)
    priv = (
        ROOT / "bench" / "heldback" / out.name
    )  # question text and answers: eval-only, never in bench/results
    priv.mkdir(parents=True, exist_ok=True)
    idx = memory.MemoryIndex(priv / "memory-index")
    idx.add([memory.MemoryRecord(**r) for r in recs])
    rows = []
    for i, c in enumerate(qs, 1):
        t = time.time()
        try:
            ans = memory_answer.answer(c["q"], idx, 5, kind="purchase_order", world=WIDE)
            err = ""
        except Exception as exc:  # noqa: BLE001 - a failed answer is a result
            ans, err = {"sentences": [], "computed": None}, f"{type(exc).__name__}: {exc}"[:200]
        rows.append(
            {
                "n": i,
                "q": c["q"],
                "lang": c["lang"],
                "kind": c["kind"],
                "must": c["must"],
                "verdict": "error" if err else classify(c, ans),
                "text": text_of(ans)[:300],
                "reader": ans.get("reader"),
                "s": round(time.time() - t, 1),
                "error": err,
            }
        )
        (priv / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    return summarize(rows, out)


def summarize(rows: list[dict], out: Path) -> Path:
    from molbhav.eval import stats

    ans = [r for r in rows if r["kind"] == "answer"]
    dec = [r for r in rows if r["kind"] == "decline"]
    n = len(ans)
    cnt = lambda rs, v: sum(r["verdict"] == v for r in rs)
    lo, hi = stats.wilson(cnt(ans, "correct"), n) if n else (0, 0)
    secs = sorted(r["s"] for r in rows)
    L = [
        "# Purchases Ask on eval's held-back questions (FE12)",
        "",
        (
            "Generated by `molbhav.eval.ask_measure`; do not edit. 30 questions about the wide-world history "
            "(families sie's dev set does not use), expected figures computed by eval from world/wide/history.json; "
            "intervals 95% Wilson."
        ),
        "",
        "| answerable questions | n |",
        "|---|---|",
        f"| correct | {cnt(ans, 'correct')}/{n} ({100 * cnt(ans, 'correct') / max(n, 1):.0f}%, {100 * lo:.0f}-{100 * hi:.0f}%) |",
        f"| asked which item instead of answering | {cnt(ans, 'asked_back')} |",
        f"| wrong number | {cnt(ans, 'wrong_number')} |",
        f"| wrong (no figure) | {cnt(ans, 'wrong')} |",
        f"| unanswered | {cnt(ans, 'unanswered')} |",
        f"| error | {cnt(ans, 'error')} |",
        "",
        "| no-answer questions | n |",
        "|---|---|",
        f"| declined without a figure | {cnt(dec, 'declined')}/{len(dec)} |",
        f"| invented a figure | {cnt(dec, 'invented')} |",
        "",
        (
            f"Latency per question: p50 {secs[len(secs) // 2]:.1f} s, p90 {secs[min(len(secs) - 1, int(len(secs) * 0.9))]:.1f} s, "
            f"max {secs[-1]:.1f} s."
        ),
        "",
        "| language | correct / answerable |",
        "|---|---|",
    ]
    for lg in ("en", "hinglish", "hi", "mr"):
        sub = [r for r in ans if r["lang"] == lg]
        L.append(f"| {lg} | {cnt(sub, 'correct')}/{len(sub)} |")
    L += [
        "",
        "Not correct: "
        + (
            ", ".join(
                f"Q{r['n']} ({r['verdict']})"
                for r in rows
                if r["verdict"] not in ("correct", "declined")
            )
            or "none"
        ),
    ]
    (out / "SUMMARY.md").write_text("\n".join(L) + "\n")
    return out / "SUMMARY.md"
