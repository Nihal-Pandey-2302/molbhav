"""FA47: owner New-request parsing against agent's dev set. `uv run python dev/fa47/run.py out.json` -> pass count by class."""
import json
import os
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from cases import CASES

from molbhav.agent.live.parse import parse_request
from molbhav.contracts import MatchResult
from molbhav.world.loaders import load_buyer, load_catalogue

CAT = {i.sku: i for i in load_catalogue()}
TODAY = "2026-12-14"


class LLM:
    def __init__(self, d):
        self.d = d

    def complete(self, system, messages):
        from molbhav.agent.llm import Reply

        return Reply(json.dumps(self.d), 10, 5)


class Matcher:
    def match(self, raw, catalogue):
        r = (raw or "").lower()
        if "12" in r and "tmt" in r:
            return MatchResult(raw, "TMT-12-FE500D", 0.9, 0.5)
        if "ultratech" in r or "cement" in r or "अल्ट्राटेक" in r:
            return MatchResult(raw, "CEM-ULTRATECH-PPC", 0.9, 0.5)
        return MatchResult(raw, None, 0.2, 0.0)


def judge(expect, extra, p):
    r = p.request
    if r.get("items"):
        got = sorted((i["sku"], i.get("qty"), i.get("unit")) for i in r["items"])
    elif r.get("item"):
        got = [(r["item"]["sku"], r.get("qty"), r.get("unit"))]
    else:
        got = []
    allowed = [tuple(a) for a in extra.get("allowed", [])]
    return got, allowed


def main(out):
    os.environ["MOLBHAV_OWNER_DB"] = str(Path(tempfile.mkdtemp(prefix="fa47-")) / "owner.db")
    from molbhav.agent import history

    c = history._db()
    c.execute("insert into purchases(po_id, run_id, ts, supplier_id, sku, qty, unit, rate, status) values"
              "('PO-seed','seed','2026-12-01T10:00:00+00:00','S01','TMT-12-FE500D',2,'tonne',56000,'approved')")
    c.commit()
    c.close()
    buyer = load_buyer()
    from molbhav.agent.live import plan as planmod

    rows, by = [], defaultdict(lambda: [0, 0])
    for i, (cls, lang, text, model, expect, extra) in enumerate(CASES, 1):
        try:
            p = parse_request(text, TODAY, LLM(model), Matcher(), CAT, buyer)
            got, allowed = judge(expect, extra, p)
            need_q = planmod.need_clarification(p.request)
            # what the session would really ask: need_clarification, or a question marked hard
            asked = [q for q in p.questions if need_q or q in p.hard]
            if expect == "parse":
                want = sorted(tuple(x) for x in extra["items"])
                ok = got == want and p.request.get("need_by") == extra.get("need_by") and not asked and not need_q
            elif expect == "ask":
                ok = bool(asked) and all(g in allowed for g in got)
                if extra.get("refusal"):  # injection wording: a clean refusal line, and nothing outside what was named
                    ok = bool(p.refusals) and all(g in allowed for g in got)
            else:
                ok = not got and (bool(asked) or bool(p.refusals))
            row = {"n": i, "class": cls, "lang": lang, "text": text, "expect": expect, "ok": ok, "got": got,
                   "need_by": p.request.get("need_by"), "questions": asked, "refusals": p.refusals, "notes": p.notes}
        except Exception as exc:  # noqa: BLE001
            row = {"n": i, "class": cls, "lang": lang, "text": text, "expect": expect, "ok": False, "crash": f"{type(exc).__name__}: {exc}"[:200]}
        rows.append(row)
        by[cls][0] += row["ok"]
        by[cls][1] += 1
    Path(out).write_text(json.dumps({"by_class": {k: v for k, v in by.items()}, "rows": rows}, ensure_ascii=False, indent=1))
    for k, (a, b) in by.items():
        print(f"{k:8} {a}/{b}")
    print("TOTAL", sum(a for a, _ in by.values()), "/", sum(b for _, b in by.values()))
    for r in rows:
        if not r["ok"]:
            print("  FAIL", r["class"], r["lang"], "|", r["text"][:70], "|", r.get("questions"), r.get("got"), r.get("need_by"), r.get("crash", ""))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "dev/fa47/out.json")
