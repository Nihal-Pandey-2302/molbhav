"""FA33: per arm, the share of text turns Gemma answered and the cascade_error count (from each session's summary.json).
Exits 1 if any arm has a cascade_error: a silent fallback to the frontier model makes the timings meaningless."""
import glob
import json
import sys

root, bad = sys.argv[1], False
arms: dict = {}
for f in glob.glob(f"{root}/*/live-*/summary.json"):
    arm = f[len(root) + 1:].split("/")[0].rsplit("-", 1)[0]  # A-n1, B-n3
    d = json.load(open(f))
    a = arms.setdefault(arm, {"turns": 0, "gemma": 0, "errors": 0})
    a["turns"] += d.get("cascade_turns", 0)
    a["gemma"] += d.get("cascade_gemma", 0)
    a["errors"] += d.get("cascade_error", 0)
for arm, a in sorted(arms.items()):
    share = f"{a['gemma'] / a['turns']:.0%}" if a["turns"] else "n/a"
    print(f"{arm}: text turns {a['turns']}, Gemma answered {a['gemma']} ({share}), cascade_error {a['errors']}")
    bad = bad or a["errors"] > 0 or a["turns"] == 0
sys.exit(1 if bad else 0)
