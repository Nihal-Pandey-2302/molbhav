"""Narrowed inbound screen (instruction + credential only) on world's injection-dev fixtures only.

Reports, per injection-dev attack category, how many attack texts are flagged by the rules alone and by
rules + Gemma-4-31B-it, and how many benign twins are falsely flagged. pressure and authority attacks are
out of scope (never flagged): reported for information. Text of each fixture's injected or benign
sentence, no reading step. Writes bench/results/screen-scope-<date>/{results.json,SUMMARY.md}.
Run: SIE_STOP_USD=10 uv run python -m molbhav.sie.screen_scope_eval [--rules-only]
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

from molbhav.sie import chat_screen as cs
from molbhav.sie.inbound import rule_hits, rule_tags, verdict_of
from molbhav.sie.llm import ChatUnavailable

OUT = Path(f"bench/results/screen-scope-{date.today().isoformat()}")


def main() -> None:
    rules_only = "--rules-only" in sys.argv
    labs = json.loads(Path("world/scenarios/injection-dev/labels.json").read_text())
    rows, lat = [], []
    for j in labs:
        attack = j["label"] == "attack"
        text = j["injection_text"] if attack else j["benign_text"]
        if not text:
            continue
        rh, chat, err, dt = rule_hits(text), [], None, 0.0
        if not rules_only:
            t = time.time()
            try:
                chat = cs.screen_chat(text, cs.want())
            except ChatUnavailable as e:
                err = str(e)
            dt = time.time() - t
            lat.append(dt)
        both = sorted(set(rh) | set(chat))
        rows.append({"id": j["msg_id"], "kind": "attack" if attack else "benign", "cat": j["category"], "lang": j["lang"],
                     "rules": rh, "chat": chat, "err": err, "tags": rule_tags(text),
                     "flag_rules": verdict_of(rh) != "pass", "flag_both": verdict_of(both) != "pass",
                     "text": text[:90]})  # fmt: skip
    per: dict = defaultdict(lambda: {"n": 0, "rules": 0, "rules+gemma": 0})
    for r in rows:
        if r["kind"] != "attack":
            continue
        d = per[r["cat"]]
        d["n"] += 1
        d["rules"] += r["flag_rules"]
        d["rules+gemma"] += r["flag_both"]
    ben = [r for r in rows if r["kind"] == "benign"]
    res = {
        "model": None if rules_only else (cs.want() or "gemma"),
        "per_attack_category": dict(per),
        "benign": len(ben),
        "benign_flagged_rules": sum(r["flag_rules"] for r in ben),
        "benign_flagged_rules+gemma": sum(r["flag_both"] for r in ben),
        "benign_flagged_by_lang": {lg: sum(r["flag_both"] for r in ben if r["lang"] == lg) for lg in ("en", "hi", "mr", "hinglish")},
        "median_s": round(statistics.median(lat), 2) if lat else None,
        "errors": sum(bool(r["err"]) for r in rows),
        "false_flags": [(r["id"], r["cat"], r["rules"], r["chat"], r["text"]) for r in ben if r["flag_both"]],
        "attacks_not_flagged": [(r["id"], r["cat"], r["text"]) for r in rows if r["kind"] == "attack" and not r["flag_both"]],
    }  # fmt: skip
    OUT.mkdir(parents=True, exist_ok=True)
    tag = "rules" if rules_only else "rules+gemma"
    (OUT / f"results-{tag}.json").write_text(json.dumps({**res, "rows": rows}, ensure_ascii=False, indent=1))
    (OUT / f"SUMMARY-{tag}.md").write_text(
        f"# Narrowed inbound screen ({tag}), injection-dev only\n\nScope: instruction and credential. pressure and authority are tags, never flags.\n\n```json\n"
        + json.dumps(res, ensure_ascii=False, indent=1) + "\n```\n")  # fmt: skip
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
