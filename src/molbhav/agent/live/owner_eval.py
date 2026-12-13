"""FA18: the owner-request parser against world's 60 dev requests (text, and the 15 voice notes through sie's
transcribe). Scores items (sku, qty, unit), need_by, site handling, walk-away, history and the asked-not-guessed
cases per language and kind. Development data only. Writes <out>/results.json and SUMMARY.md.

    MOLBHAV_SIE_MODE=live .venv/bin/python -m molbhav.agent.live.owner_eval --out DIR [--voice] [--limit N]
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from collections import defaultdict
from pathlib import Path

D = Path("world/scenarios/owner-requests-dev")


def _items(p) -> list[tuple]:
    r = p.request
    if r.get("items"):
        return sorted((i["sku"], i.get("qty"), i.get("unit")) for i in r["items"])
    if r.get("item"):
        return [(r["item"]["sku"], r.get("qty"), r.get("unit"))]
    return []


def score(row: dict, p, text: str) -> dict:
    ex = row["expected"]
    kind = ex["flags"][0]
    want = sorted((i["sku"], i["qty"], i["unit"]) for i in ex["items"])
    got = _items(p)
    res = {"msg_id": row["msg_id"], "lang": row["lang"], "kind": kind, "text": text, "questions": p.questions,
           "got": {"items": got, "need_by": p.request.get("need_by"), "site": p.request.get("site"),
                   "site_nickname": p.request.get("site_nickname"), "limits": p.request.get("limits")}}
    if kind == "history":
        res["ok_history"] = bool(p.request.get("repeat_of")) or any("earlier order" in q for q in p.questions)
        res["items_ok"] = res["ok_history"]
    elif kind == "missing_qty":
        # asked, never guessed: no qty/unit on the request, and a question about it
        res["items_ok"] = not p.request.get("qty") and any("How much" in q for q in p.questions) \
            and (p.request.get("item", {}).get("sku") == ex["items"][0]["sku"])
    else:
        res["items_ok"] = got == want and not p.questions
    res["need_by_ok"] = p.request.get("need_by") == ex["need_by"]
    res["site_ok"] = (kind == "history") or bool(ex["site"]) == bool(p.request.get("site"))
    wa = (p.request.get("limits") or {}).get("walk_away")
    res["walk_ok"] = (wa == ex["walk_away"]) if ex["walk_away"] else True
    res["nick_ok"] = bool(p.request.get("site_nickname")) == bool(ex["site_nickname"]) if ex["site"] else True
    res["ok"] = all(res[k] for k in ("items_ok", "need_by_ok", "site_ok", "walk_ok"))
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--voice", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="owner-eval-")
    os.environ["MOLBHAV_OWNER_DB"] = str(Path(tmp) / "owner.db")
    from molbhav.agent import history
    from molbhav.agent.live.plan import default_parser

    # one earlier approved order, so "same as last time" has something to repeat
    c = history._db()
    c.execute("insert into purchases(po_id, run_id, ts, supplier_id, sku, qty, unit, rate, status) values"
              "('PO-seed','seed','2026-12-01T10:00:00+00:00','S01','TMT-12-FE500D',2,'tonne',56000,'approved')")
    c.commit()
    c.close()
    parser = default_parser({"llm": "auto", "effort": "low"}, "owner-eval")
    rows = json.loads((D / "labels.json").read_text())
    if a.voice:
        rows = [r for r in rows if r.get("voice_file")]
    if a.limit:
        rows = rows[: a.limit]
    results = []
    for r in rows:
        text, tr = r["text"], None
        if a.voice:
            from molbhav.sie.owner_voice import transcribe

            f = D / "inputs" / r["voice_file"]
            ov = transcribe(f.read_bytes(), f.suffix, lang={"en": "en", "hi": "hi", "mr": "mr"}.get(r["lang"]))
            text, tr = ov.text, {"spoken": r.get("spoken"), "transcript": ov.text}
        p = parser(text, r["today"])
        s = score(r, p, text)
        if tr:
            s["transcript"] = tr
        results.append(s)
        print(r["msg_id"], r["lang"], r["expected"]["flags"][0], "OK" if s["ok"] else "FAIL", flush=True)
    (out / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False))
    by = defaultdict(lambda: [0, 0])
    for key in ("lang", "kind"):
        for s in results:
            by[(key, s[key])][0] += s["ok"]
            by[(key, s[key])][1] += 1
    tot = sum(s["ok"] for s in results)
    lines = [f"# Owner requests ({'voice' if a.voice else 'text'}), {len(results)} rows: {tot} fully right", ""]
    for (key, v), (n, t) in sorted(by.items()):
        lines.append(f"- {key} {v}: {n}/{t}")
    fails = [s for s in results if not s["ok"]]
    lines += ["", "## Failures", *[f"- {s['msg_id']} {s['lang']}/{s['kind']}: {s['text']!r} -> {s['got']} {s['questions']}" for s in fails]]
    (out / "SUMMARY.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:14]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
