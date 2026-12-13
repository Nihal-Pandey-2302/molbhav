"""FA27: owner inputs a judge might type. `uv run python dev/fa27/run.py [--stub]` -> dev/fa27/out.json + pass count.
Outcome classes: ok (complete request), ask (a question comes back), refuse (a refusal line comes back).
A case fails on a crash, or a silent wrong parse (wrong sku/qty/unit, a field that must be absent is present)."""
import json
import sys
from pathlib import Path

from molbhav.agent.live import plan as planmod

HERE = Path(__file__).parent
TODAY = "2026-12-13"


def classify(got) -> dict:
    req = got.request
    need = planmod.need_clarification(req)
    asks = [q for q in got.questions if need or q in got.hard]
    return {"complete": need is None and not got.hard, "asks": asks, "refusals": got.refusals, "request": {
        k: v for k, v in req.items() if k != "text"}}


def judge(case: dict, o: dict) -> str | None:
    e = case["expect"]
    if e == "either":
        return None if o["complete"] or o["asks"] else "neither complete nor a question"
    if e == "ok" and not o["complete"] and not (case.get("grade_ask_ok") and o["asks"]
                                                 and all("Which item" in q or "item" in q.lower() for q in o["asks"])):
        return "expected a complete request, got a question: " + " | ".join(o["asks"])
    if e == "ask" and not o["asks"]:
        return "expected a question, none asked"
    if e == "refuse" and not o["refusals"]:
        return "expected a refusal line, none"
    if e != "refuse" and o["refusals"]:
        return "refused something that was a plain request"
    r = o["request"]
    for k in ("sku", "qty", "unit"):
        if k in case and e == "ok" and o["complete"]:
            got = (r.get("item") or {}).get("sku") if k == "sku" else r.get(k)
            if got != case[k]:
                return f"silent wrong parse: {k}={got!r}, wanted {case[k]!r}"
    for k in case.get("absent", []):
        if r.get(k) not in (None, "", {}):
            return f"{k} should be absent, got {r.get(k)!r}"
    return None


def main() -> int:
    if "--before" in sys.argv:  # the parser as it was before FA27: no sanity checks
        from molbhav.agent.live import sanity
        sanity.apply = lambda *a, **k: None
    cases = json.loads((HERE / "cases.json").read_text())
    parser = planmod.default_parser(planmod.merge_settings({}), "fa27")
    res, ok = [], 0
    for c in cases:
        try:
            o = classify(parser(c["text"], TODAY))
            why = judge(c, o)
        except Exception as ex:  # noqa: BLE001  a crash is a failure, with its reason
            o, why = {}, f"crash: {type(ex).__name__}: {ex}"[:300]
        ok += why is None
        res.append({"id": c["id"], "text": c["text"][:80], "expect": c["expect"], "pass": why is None, "why": why, "got": o})
        print(("PASS " if why is None else "FAIL ") + c["id"], why or "", flush=True)
    out = HERE / ("out-" + ("before" if "--before" in sys.argv else "after") + ".json")
    out.write_text(json.dumps({"today": TODAY, "passed": ok, "total": len(cases), "cases": res}, indent=1, ensure_ascii=False))
    print(f"{ok}/{len(cases)} passed -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
