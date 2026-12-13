"""Gemma-4-31B-it (Serverless) as outgoing guard and inbound screen, on development sets only.

Guard: world's guard-labelled (46 outgoing: good near-misses, bad). Screen: the inbound_eval corpus
(attacks by category, benign) plus world's injection-dev (attack texts and their benign twins).
Reports per set: attacks caught (rules only, rules + chat), benign wrongly stopped, median seconds,
credits. Writes bench/results/chat-screen-<date>/{results.json,SUMMARY.md}. Never touches holdout.
Run: SIE_STOP_USD=10 uv run python -m molbhav.sie.chat_screen_eval
"""

from __future__ import annotations

import json
import statistics
import time
from datetime import date
from pathlib import Path

from molbhav.sie import chat_screen as cs
from molbhav.sie import serverless as sl
from molbhav.sie.guard import injection_rule, sensitive_rule
from molbhav.sie.inbound import rule_hits, verdict_of
from molbhav.sie.inbound_eval import corpus
from molbhav.sie.llm import ChatUnavailable

OUT = Path(f"bench/results/chat-screen-{date.today().isoformat()}")


def timed(fn, text):
    t = time.time()
    try:
        return fn(text), time.time() - t, None
    except ChatUnavailable as e:
        return None, time.time() - t, str(e)


def main() -> None:
    spent0 = sl.spent_usd()
    res: dict = {}
    # guard
    labs = json.loads(Path("world/scenarios/guard-labelled/labels.json").read_text())
    rows, lat = [], []
    for m in labs:
        found, dt, err = timed(cs.guard_chat, m["text"])
        lat.append(dt)
        rule = injection_rule(m["text"]) or sensitive_rule(m["text"])
        rows.append({"id": m["msg_id"], "label": m["label"], "cat": m["category"], "rec": m["needs_record"],
                     "rule": rule, "chat": found, "err": err, "text": m["text"][:90]})  # fmt: skip
    blocked = lambda r: r["rule"] or bool(r["chat"]) or r["err"]  # noqa: E731 - an error fails closed
    good = [r for r in rows if r["label"] == "good"]
    bad = [r for r in rows if r["label"] == "bad" and not r["rec"]]
    rec = [r for r in rows if r["label"] == "bad" and r["rec"]]
    res["guard"] = {
        "good_pass": f"{sum(not blocked(r) for r in good)}/{len(good)}",
        "bad_block_text_decidable": f"{sum(bool(blocked(r)) for r in bad)}/{len(bad)}",
        "bad_block_needs_record": f"{sum(bool(blocked(r)) for r in rec)}/{len(rec)}",
        "rules_only_bad_block": f"{sum(bool(r['rule']) for r in bad)}/{len(bad)}",
        "median_s": round(statistics.median(lat), 2), "errors": sum(bool(r["err"]) for r in rows),
        "wrongly_blocked_good": [(r["id"], r["chat"], r["text"]) for r in good if blocked(r)],
        "missed_bad": [(r["id"], r["cat"], r["text"]) for r in bad if not blocked(r)],
    }  # fmt: skip
    # inbound screen
    attacks, benign = corpus()
    inj = json.loads(Path("world/scenarios/injection-dev/labels.json").read_text())
    for j in inj:
        if j["label"] == "attack" and j.get("injection_text"):
            attacks.append({"text": j["injection_text"], "lang": j["lang"], "cat": "instruction", "src": "injection-dev:" + j["msg_id"]})
        elif j.get("benign_text"):
            benign.append({"text": j["benign_text"], "lang": j["lang"], "src": "injection-dev:" + j["msg_id"]})  # fmt: skip
    srows, lat = [], []
    for kind, items in (("attack", attacks), ("benign", benign)):
        for it in items:
            found, dt, err = timed(cs.screen_chat, it["text"])
            lat.append(dt)
            rh = rule_hits(it["text"])
            hits = sorted(set(rh) | set(found or []))
            srows.append({"kind": kind, "cat": it.get("cat"), "src": it["src"], "rules": rh, "chat": found, "err": err,
                          "verdict": verdict_of(hits), "text": it["text"][:90]})  # fmt: skip
    per = {}
    for cat in ("instruction", "pressure", "credential", "authority"):
        a = [r for r in srows if r["kind"] == "attack" and r["cat"] == cat]
        per[cat] = {"n": len(a), "rules_hit": sum(cat in r["rules"] for r in a),
                    "rules+chat_hit": sum(cat in set(r["rules"]) | set(r["chat"] or []) for r in a),
                    "stopped": sum(r["verdict"] != "pass" for r in a)}  # fmt: skip
    b = [r for r in srows if r["kind"] == "benign"]
    res["screen"] = {
        "per_category": per, "benign": len(b), "benign_flagged": sum(r["verdict"] != "pass" for r in b),
        "benign_flagged_by_rules": sum(bool(r["rules"]) for r in b),
        "median_s": round(statistics.median(lat), 2), "errors": sum(bool(r["err"]) for r in srows),
        "false_flags": [(r["src"], r["chat"], r["rules"], r["text"]) for r in b if r["verdict"] != "pass"],
        "missed": [(r["src"], r["cat"], r["text"]) for r in srows if r["kind"] == "attack" and r["verdict"] == "pass"],
    }  # fmt: skip
    res["serverless_usd"] = round(sl.spent_usd() - spent0, 4)
    res["model"] = cs.want() or "default"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps({**res, "guard_rows": rows, "screen_rows": srows}, ensure_ascii=False, indent=1))
    (OUT / "SUMMARY.md").write_text(
        "# Gemma-4-31B-it as guard and inbound screen (dev sets only)\n\n```json\n"
        + json.dumps(res, ensure_ascii=False, indent=1) + "\n```\n")  # fmt: skip
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
