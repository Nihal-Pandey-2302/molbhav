"""Re-judge each measured run from scratch in a copy (current judge, current scorer) and compare
its judged rows with the committed summary.json, ignoring only the sie_calls fields.
Usage: uv run python bench/results/sie-usage/rejudge_check.py <empty scratch dir>"""

import json
import shutil
import sys
from pathlib import Path

from molbhav.eval import score
from molbhav.eval import sie_usage as su

S = Path(sys.argv[1])
for rid in su.MEASURED:
    src = su.RESULTS / rid
    if not (src / "summary.json").exists():
        continue
    dst = S / rid
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("run.db"))
    score.score_dir(dst)
    new = json.loads((dst / "summary.json").read_text())
    old = json.loads((src / "summary.json").read_text())
    same = su._strip(old) == su._strip(new)
    md_probs = su.compare(
        old, new, (src / "SUMMARY.md").read_text(), (dst / "SUMMARY.md").read_text()
    )
    keys = sorted(k for k in old if su._strip(old.get(k)) != su._strip(new.get(k)))
    print(rid, "judged rows identical" if same else f"DIFFERS in {keys}", md_probs[:3])
