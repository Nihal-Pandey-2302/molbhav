"""FA46 follow-up: freight dropped by grounding and refilled by the rules reader as "included" while the supplier's text says the
freight is extra. Counts, over world's slot-8 sessions, how many refills reach the saved quote line (so the landed cost)."""
import glob
import json
import sqlite3
import sys

from molbhav.negotiate.grounded_intake import FREIGHT_IN, FREIGHT_OUT, FREIGHT_WORD


def says_extra(t: str) -> bool:
    """The freight word is followed (25 chars) by an 'extra' cue and not by an 'included' cue: GST's 'alag' two words earlier is not it."""
    for m in FREIGHT_WORD.finditer(t):
        w = t[m.end(): m.end() + 25]
        if FREIGHT_OUT.search(w) and not FREIGHT_IN.search(w):
            return True
    return False


rows = []
for arm in ("final-r2", "final-r3", "gskip-r1", "gskip-r2"):
    for d in sorted(glob.glob(f"world/cache/fw30/{arm}/live/*/")):
        c = sqlite3.connect(d + "run.db")
        text = {m: (json.loads(b).get("text") or "") for m, b in c.execute("select msg_id, body from messages where direction='in'")}
        saved = {q.rsplit("-q", 1)[0]: json.loads(b) for q, b in c.execute("select quote_line_id, body from quote_lines")}
        for (b,) in c.execute("select body from audit where tool='grounding'"):
            a = json.loads(b)["args"]
            fr = [x for x in a.get("filled_by_rules", []) if x.get("field") == "freight"]
            dropped = any(x.endswith(":freight") for x in a.get("dropped", []))
            if not (fr and dropped):
                continue
            t = text.get(a["msg_id"], "")
            says_extra_ = says_extra(t)
            rows.append({"arm": arm, "session": d.split("/")[-2], "msg": a["msg_id"], "refilled_as": fr[0]["value"],
                         "text_says_extra": says_extra_, "saved_freight": (saved.get(a["msg_id"]) or {}).get("freight"), "text": t[:160]})
bad = [r for r in rows if r["refilled_as"] == "included" and r["text_says_extra"]]
reach = [r for r in bad if r["saved_freight"] == "included"]
rep = {"freight_refills": len(rows), "refilled_included": sum(r["refilled_as"] == "included" for r in rows),
       "included_but_text_says_extra": len(bad), "reached_saved_line_as_included": len(reach), "rows": bad}
from pathlib import Path

Path(sys.argv[1] if len(sys.argv) > 1 else "dev/fa46/freight_refill.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1))
print({k: v for k, v in rep.items() if k != "rows"})
for r in bad[:8]:
    print(r["msg"], r["saved_freight"], "|", r["text"])
