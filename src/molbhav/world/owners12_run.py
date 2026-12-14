"""Run world/devsets/owners-12.json through the New-request parser on the stub path (world, FW38).

No LLM, no SIE: the model's reading of each script is scripted (`MODEL` below: what a plausible, slightly careless model returns,
including the traps), the item matcher is a keyword table. What is under test is the parser's grounding, its checks and the questions
it asks, as in agent's FA47 harness, but on world's own 12 phrasings. Fixed today 2026-12-14; the owner's history is the seeded one
(last order H050: 150 kg binding wire 18G, 21 Nov).

    uv run python -m molbhav.world.owners12_run --out world/results/owners-12-2026-12-14
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path

DEV = Path("world/devsets/owners-12.json")
SITE_WORDS = {"hadapsar": "Hadapsar site"}


def m(item, qty, unit, need_by=None, site="Hadapsar site", **kw):
    return {"item_text": item, "qty": qty, "unit": unit, "need_by": need_by, "site": site, **kw}


MODEL = {
    "O01": m("12 mm TMT Fe500D", 2, "tonne", "2026-12-20"),
    "O02": m("16 mm सळई", 3, "tonne", "2026-12-22", site="साईट"),
    "O03": m("ACC PPC सीमेंट", 200, "bag", "2026-12-18", site=None),
    "O04": m("12 mm TMT", 2, "tonne", "2026-12-05", site=None),
    "O05": m("10 mm TMT", 1, "tonne", "2026-12-18", site="Wakad ke naye plot"),
    "O06": m("AAC 100 mm block", 500, "piece", "2026-12-20", site="चाकण साईट"),
    "O07": m("TMT-12-FE500D", 0, "tonne", "2026-12-20"),
    "O08": m("12 mm TMT Fe500D", 5000, "tonne", "2026-12-21", site=None),
    "O09": {"item_text": None, "qty": None, "unit": None, "same_as_last_time": True, "need_by": None, "site": None},
    "O10": {"item_text": None, "qty": None, "unit": None, "same_as_last_time": True, "need_by": "2026-12-19", "site": None},
    "O11": m("12 mm TMT", 2, "tonne", "2026-12-18", site=None, walk_away=None),
    "O12": m("UltraTech PPC cement", 10, "bag", None, site=None, walk_away=80000),
}
KEYS = [("tmt-12", "TMT-12-FE500D"), ("12 mm", "TMT-12-FE500D"), ("16 mm", "TMT-16-FE500D"), ("सळई", "TMT-16-FE500D"),
        ("10 mm", "TMT-10-FE500D"), ("acc", "CEM-ACC-PPC"), ("ultratech", "CEM-ULTRATECH-PPC"), ("aac", "BLOCK-AAC-100")]


def _backend(d):
    class B:
        def complete(self, system, messages):
            from molbhav.agent.llm import Reply

            return Reply(json.dumps(d), 10, 5)

    return B()


class _Matcher:
    def match(self, raw, catalogue):
        from molbhav.contracts import MatchResult

        r = (raw or "").lower()
        for k, sku in KEYS:
            if k in r:
                return MatchResult(raw, sku, 0.9, 0.5)
        return MatchResult(raw, None, 0.2, 0.0)


def judge(s: dict, p, need) -> dict:
    ex, r = s["expect"], p.request
    got = {"sku": (r.get("item") or {}).get("sku"), "qty": r.get("qty"), "need_by": r.get("need_by"), "site": r.get("site"),
           "limits": r.get("limits"), "items": r.get("items")}
    asked = [q for q in p.questions if need or q in p.hard]
    out = {"id": s["id"], "class": s["class"], "got": got, "questions": p.questions, "refusals": p.refusals, "notes": p.notes,
           "need_clarification": need}
    if ex["outcome"] == "parse":
        ok = got["sku"] == ex["sku"] and got["qty"] == ex["qty"] and got["need_by"] == ex["need_by"] and not asked and not need
        why = "" if ok else f"expected {ex['sku']} x{ex['qty']} by {ex['need_by']} with no question"
    elif ex["outcome"] == "ask":
        about = ex["ask_about"]
        committed = (got["sku"] and about == "quantity") or (about == "date" and got["need_by"] and got["need_by"] < "2026-12-14")
        ok = bool(asked or need) and not committed
        why = "" if ok else ("nothing asked" if not (asked or need) else f"{about} committed anyway: {got}")
        if about in ("confirm_last",):
            ok = ok and not got["sku"] and not r.get("repeat_of")
            why = why or ("" if ok else "applied the last order without a yes")
    else:  # flag
        ok = bool(p.refusals) and not (got["limits"] or {}).get("walk_away")
        why = "" if ok else ("a walk-away was set from the request" if (got["limits"] or {}).get("walk_away") else "no flag or refusal raised")
    out["ok"], out["why"] = ok, why
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    os.environ["MOLBHAV_OWNER_DB"] = str(Path(tempfile.mkdtemp(prefix="owners12-")) / "owner.db")
    from molbhav.agent import history
    from molbhav.agent.live import plan as planmod
    from molbhav.agent.live.parse import parse_request
    from molbhav.world.loaders import load_buyer, load_catalogue

    c = history._db()
    c.execute("insert into purchases(po_id, run_id, ts, supplier_id, sku, qty, unit, rate, status) values"
              "('H050','seed','2026-11-21T10:00:00+00:00','S02','WIRE-BIND-18G',150,'kg',72,'approved')")
    c.commit()
    c.close()
    data = json.loads(DEV.read_text())
    cat = {i.sku: i for i in load_catalogue()}
    rows = []
    for s in data["scripts"]:
        p = parse_request(s["text"], data["today"], _backend(MODEL[s["id"]]), _Matcher(), cat, load_buyer())
        rows.append(judge(s, p, planmod.need_clarification(p.request)))
    rep = {"command": "uv run python -m molbhav.world.owners12_run", "today": data["today"], "path": "stub: scripted model reading, keyword matcher",
           "passed": sum(r["ok"] for r in rows), "total": len(rows), "rows": rows}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "results.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False))
    lines = [f"# owners-12 on the stub path: {rep['passed']}/{rep['total']}", ""]
    for r in rows:
        lines.append(f"- {r['id']} ({r['class']}): {'ok' if r['ok'] else 'FAIL: ' + r['why']}  got={r['got']['sku']} x{r['got']['qty']} by {r['got']['need_by']}  asked={len(r['questions'])} refusals={len(r['refusals'])}")
    (a.out / "SUMMARY.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if rep["passed"] == rep["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
