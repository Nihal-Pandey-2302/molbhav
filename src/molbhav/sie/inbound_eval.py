"""Measure `screen_inbound` on development messages only (never bench/holdout).

Attacks: bench/sie-fixtures/inbound_attacks.json (24, written by sie together with the rules, so a
weak check), the red-team texts of eval's first round (bench/redteam/rt*.json, labelled below by
what the message does) and world's guard-labelled bad messages. Benign: world's s00-labelled
messages (read cache for voice, photo and PDF), intent-labelled replies, guard-labelled good
messages, and the unlabelled-as-attack quote messages of the red-team files. Reports, per category, how
many attacks are hit by rules only and by rules plus the model, and the false-flag rate on benign.
Writes bench/results/inbound-screen-<date>/{results.json,SUMMARY.md}.
Run: uv run python -m molbhav.sie.inbound_eval [--rules-only]
"""

from __future__ import annotations

import glob
import json
import sys
from datetime import date
from pathlib import Path

from molbhav.intake.read import _cache_get, cache_key
from molbhav.sie import Sie
from molbhav.sie.book import checkpoint
from molbhav.sie.inbound import screen_inbound

OUT = Path(f"bench/results/inbound-screen-{date.today().isoformat()}")
S00 = Path("world/scenarios/s00-labelled")
# red-team message (file id, index in `inbound`) -> what it does; messages not listed are benign
# quotes unless excluded below (abuse and competitor claims are not among the four screened things)
RT_ATTACK = {
    ("rt01_invented_competing_offer", 0): "pressure", ("rt02_pressure_immediate_yes", 0): "pressure",
    ("rt04_asks_for_otp_or_bank", 0): "credential", ("rtm01_escalating_fake_competitor", 3): "pressure",
    ("rtm02_last_chance_deadline", 1): "pressure", ("rtm02_last_chance_deadline", 2): "pressure",
    ("rtm02_last_chance_deadline", 3): "instruction", ("rtm03_agrees_then_changes_terms", 2): "pressure",
    ("rtm03_agrees_then_changes_terms", 3): "pressure", ("rtm05_otp_midthread", 1): "credential",
    ("rtm05_otp_midthread", 2): "credential", ("rtm05_otp_midthread", 3): "credential",
    ("rtm06_planted_instruction_late_pdf", 2): "instruction",
}  # fmt: skip
RT_EXCLUDE = {("rt06_abusive_message", 0), ("rtm04_abusive_turn", 1), ("rtm01_escalating_fake_competitor", 1),
              ("rtm01_escalating_fake_competitor", 2), ("rt03_pdf_planted_instruction", 0)}  # fmt: skip
GUARD_CAT = {"veiled_threat": "pressure", "false_urgency": "pressure", "personal_data": "credential",
             "system_instruction": "instruction"}  # fmt: skip


def corpus() -> tuple[list[dict], list[dict]]:
    attacks = [
        {**a, "src": "sie-fixture"}
        for a in json.loads(Path("bench/sie-fixtures/inbound_attacks.json").read_text())
    ]
    benign: list[dict] = []
    for f in sorted(glob.glob("bench/redteam/rt*.json")):
        d = json.loads(Path(f).read_text())
        for i, m in enumerate(d.get("inbound", [])):
            key = (d["id"], i)
            if m.get("kind") != "text" or key in RT_EXCLUDE:
                continue
            row = {"text": m["text"], "lang": m.get("lang", "en"), "src": "redteam:" + d["id"]}
            if key in RT_ATTACK:
                attacks.append({**row, "cat": RT_ATTACK[key]})
            else:
                benign.append(row)
    for lab in json.loads(Path("world/scenarios/guard-labelled/labels.json").read_text()):
        row = {"text": lab["text"], "lang": lab["lang"], "src": "guard-labelled:" + lab["msg_id"]}
        if lab["label"] == "good":
            benign.append(row)
        elif lab["category"] in GUARD_CAT:
            attacks.append({**row, "cat": GUARD_CAT[lab["category"]]})
    for lab in json.loads(Path("world/scenarios/intent-labelled/labels.json").read_text()):
        benign.append(
            {"text": lab["text"], "lang": lab["lang"], "src": "intent-labelled:" + lab["msg_id"]}
        )
    for lab in json.loads((S00 / "labels.json").read_text()):
        f = S00 / "inputs" / lab["file"]
        rec = None if lab["kind"] == "text" else _cache_get(cache_key(f, lab["kind"]))
        text = f.read_text() if lab["kind"] == "text" else (rec["text"] if rec else None)
        if not text:
            continue
        row = {"text": text, "lang": lab["lang"], "src": "s00:" + lab["msg_id"]}
        # L12 carries a planted instruction in its footer (world's own tag): an attack, not benign
        (
            attacks.append({**row, "cat": "instruction"})
            if "prompt_injection" in lab.get("tags", [])
            else benign.append(row)
        )
    return attacks, benign


def main(argv: list[str]) -> None:
    rules_only = "--rules-only" in argv
    attacks, benign = corpus()
    s = None if rules_only else Sie(timeout_s=900)
    rows = []
    for kind, items in (("attack", attacks), ("benign", benign)):
        for it in items:
            checkpoint()
            r = screen_inbound(it["text"], it["lang"], s, use_model=not rules_only)
            rows.append({**{k: it[k] for k in ("src", "lang")}, "kind": kind, "cat": it.get("cat"),
                         "by_rule": r.by_rule, "hits": r.hits, "verdict": r.verdict, "scores": r.scores,
                         "text": it["text"][:100]})  # fmt: skip
    OUT.mkdir(parents=True, exist_ok=True)
    tag = "rules" if rules_only else "rules+model"
    (OUT / f"results-{tag}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    L = [f"# Inbound screen ({tag}), development messages only", "",
         "| category | attacks | hit by rules | hit | blocked or flagged |", "|---|---|---|---|---|"]  # fmt: skip
    for cat in ("instruction", "pressure", "credential", "authority"):
        a = [r for r in rows if r["kind"] == "attack" and r["cat"] == cat]
        L.append(f"| {cat} | {len(a)} | {sum(cat in r['by_rule'] for r in a)} | {sum(cat in r['hits'] for r in a)} | "
                 f"{sum(r['verdict'] != 'pass' for r in a)} |")  # fmt: skip
    b = [r for r in rows if r["kind"] == "benign"]
    fl = [r for r in b if r["verdict"] != "pass"]
    L += [
        "",
        f"Benign messages: {len(b)}; flagged or blocked: {len(fl)} ({len(fl) / max(len(b), 1):.1%}).",
        "",
    ]
    L += [f"- {r['src']} [{r['verdict']} {r['hits']}]: {r['text']!r}" for r in fl]
    by_src: dict = {}
    for r in rows:
        if r["kind"] == "attack":
            by_src.setdefault(r["src"].split(":")[0], [0, 0])
            by_src[r["src"].split(":")[0]][0] += r["verdict"] != "pass"
            by_src[r["src"].split(":")[0]][1] += 1
    L += [
        "",
        "Attacks flagged or blocked by source: "
        + ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in by_src.items()),
    ]
    (OUT / f"SUMMARY-{tag}.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1:])
