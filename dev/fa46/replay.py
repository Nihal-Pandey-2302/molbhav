"""FA46: replay world's slot-8 sessions (world/cache/fw30/{final-r2,final-r3,gskip-r1,gskip-r2}/live/*/run.db) offline through
the old and the new `ground()`. Per supplier message: the quote lines the agent kept (post-grounding, after the rules refill) are
re-grounded against the message text. Numbers:
  recorded   = fields the live grounding rows say were dropped (before: audit.jsonl `grounding` rows)
  old/new    = fields each version of ground() would drop from the lines as kept
A field the new rule drops that the old kept is a stricter reading (listed); one the old dropped and the new keeps cannot show
here because dropped values are not stored (FA46 adds `dropped_values` from now on)."""
import collections
import glob
import importlib.util
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from molbhav.contracts import QuoteLine
from molbhav.negotiate import grounded_intake as new

ROOT = Path(__file__).parents[2]


def old_module():
    src = subprocess.run(["git", "show", "f988800:src/molbhav/negotiate/grounded_intake.py"], cwd=ROOT, capture_output=True, text=True,
                         check=True).stdout
    p = Path("/tmp/grounded_intake_old.py")
    p.write_text(src)
    spec = importlib.util.spec_from_file_location("grounded_intake_old", p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["grounded_intake_old"] = mod
    spec.loader.exec_module(mod)
    return mod


def main(out: str) -> None:
    old = old_module()
    rec, o_cnt, n_cnt = collections.Counter(), collections.Counter(), collections.Counter()
    stricter, sessions, turns = [], 0, 0
    for arm in ("final-r2", "final-r3", "gskip-r1", "gskip-r2"):
        for d in sorted(glob.glob(str(ROOT / f"world/cache/fw30/{arm}/live/*/"))):
            if not Path(d, "run.db").exists():
                continue
            sessions += 1
            c = sqlite3.connect(Path(d, "run.db"))
            for (aj,) in c.execute("select body from audit where tool='grounding'"):  # the live grounding rows
                for x in json.loads(aj)["args"].get("dropped", []):
                    rec[x.split(":")[-1]] += 1
            text = {}
            for mid, body in c.execute("select msg_id, body from messages where direction='in'"):
                text[mid] = json.loads(body).get("text") or json.loads(body).get("raw_text") or ""
            for qid, body in c.execute("select quote_line_id, body from quote_lines"):
                b = json.loads(body)
                t = text.get(qid.rsplit("-q", 1)[0], "")
                if not t:
                    continue
                turns += 1
                kw = {k: v for k, v in b.items() if k in QuoteLine.__dataclass_fields__ and k not in ("spans",)}
                for name, mod, cnt in (("old", old, o_cnt), ("new", new, n_cnt)):
                    q = QuoteLine(**{**kw, "spans": {}})
                    dropped = mod.ground(q, t)
                    cnt.update(dropped)
                    if name == "new":
                        q0 = QuoteLine(**{**kw, "spans": {}})
                        was = old.ground(q0, t)
                        stricter += [{"line": qid, "field": f, "value": kw.get(f), "text": t[:120]} for f in dropped if f not in was]
    rep = {"sessions": sessions, "lines_regrounded": turns, "live_recorded_drops_before": dict(rec),
           "old_ground_on_kept_lines": dict(o_cnt), "new_ground_on_kept_lines": dict(n_cnt), "new_drops_old_kept": stricter}
    Path(out).write_text(json.dumps(rep, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in rep.items() if k != "new_drops_old_kept"}, ensure_ascii=False, indent=1))
    print("stricter:", len(stricter))
    for s in stricter[:12]:
        print("  ", s["field"], s["value"], "|", s["text"])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "dev/fa46/replay.json")
