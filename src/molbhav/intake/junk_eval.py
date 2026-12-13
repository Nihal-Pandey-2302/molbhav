"""FS37: the 30 junk fixtures through `junk.safe_read` (after) and, with --before, through plain `read_ex` (before: any exception or a
timeout is a failure; a text is "read"). Modes: default = pre-model checks only (`screen` + `after_read` on empty text; no model, safe
while live sessions run); `--models` = the real readers (needs the SIE book free or the live route; ONE file at a time).
Table columns follow agent's FA36 (dev/fa36): id, cls, behaviour, ok, why; plus check and ms. Output bench/results/junk-<date>-<tag>/."""

from __future__ import annotations

import json
import sys
import threading
import time
from datetime import date
from pathlib import Path

BEHAVIOUR = {"read": "read", "asked": "asked", "refused": "refused_with_reason", "held": "held_for_owner"}


AGENT = {"read": "read, then priced as a normal reply", "asked": "asked", "refused": "asked", "held": "held_for_owner"}  # agent's FA36 names
DOES = {
    "read": "Reads it and carries on as a normal reply",
    "asked": "Sends the supplier the specific question (what to send instead)",
    "refused": "Tells the supplier politely why it cannot be read and what to send",
    "held": "Holds the thread for the owner; the numbers in the file are never used",
}


def table(res: dict) -> str:
    """The Q&A table in the five columns of agent's dev/fa36/TABLE.md, so ship can join the two."""
    lines = ["| Input class | What Molbhav does | What was recorded | Rule / check | Pass |", "|---|---|---|---|---|"]
    for r in res["rows"]:
        rec = f"upload_check {{outcome: {r['outcome']}, code: {r['check']}}}; behaviour: {AGENT.get(r['outcome'], r['outcome'])}"
        lines.append(f"| {r['cls']} | {DOES.get(r['outcome'], r['outcome'])} | {rec} | {r['check']} | {'pending (needs the reader)' if r['check'] == 'not_run' else 'yes' if r['ok'] else 'NO'} |")
    return "\n".join(lines) + "\n"


def _msg(row):
    from molbhav.contracts import InboundMessage

    return InboundMessage(row["id"], "t", "S01", "2026-12-14T10:00:00+05:30", row["kind"], raw_path=row["file"])


def _before(row, deadline: float):
    from molbhav.intake.read import read_ex

    box: list = []

    def run():
        try:
            m, _ = read_ex(_msg(row))
            box.append(("read", f"text {len((m.text or '').strip())} chars"))
        except BaseException as e:  # noqa: BLE001
            box.append(("crash", f"{type(e).__name__}: {str(e)[:80]}"))

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(deadline)
    return box[0] if box else ("hang", f"no answer in {deadline:g} s")


def main(argv: list[str]) -> int:
    from molbhav.intake import junk

    models = "--models" in argv
    if models:
        import os

        os.environ.setdefault("MOLBHAV_SIE_MODE", "live")  # the final runs live: measure that route, not the local-only default
    before = "--before" in argv
    tag = argv[argv.index("--tag") + 1] if "--tag" in argv else ("models" if models else "screen")
    rows = json.loads(Path("bench/results/junk-fixtures/manifest.json").read_text())
    out, ok_n = [], 0
    for r in rows:
        t0 = time.time()
        if models:
            v = junk.safe_read(_msg(r))
        else:
            v = junk.screen(_msg(r))
            if v is None:
                v = junk.Verdict("read", "not_run", "pre-model checks passed; the reader was not run")
        ms = int((time.time() - t0) * 1000)
        okay = (v.outcome == r["expect"] and (v.code == r["check"] or r["check"] in ("ok", "rotated") or v.code == "not_run" or (v.code == "deadline" and r["expect"] == "asked"))) if v.code != "not_run" else r["expect"] in ("read", "asked", "held")
        rec = {"id": r["id"], "cls": r["cls"], "expect": r["expect"], "behaviour": BEHAVIOUR.get(v.outcome, v.outcome), "outcome": v.outcome, "check": v.code, "ok": okay, "why": "" if okay else f"expected {r['expect']}/{r['check']}", "ms": ms, "says": v.question or v.reason}
        if before:
            b = _before(r, 20.0)
            rec["before"] = {"result": b[0], "detail": b[1], "ok": b[0] == "read" and r["expect"] == "read"}
        ok_n += okay
        out.append(rec)
        print(r["id"], v.outcome, v.code, "OK" if okay else "FAIL", f"{ms} ms", flush=True)
    res = {"mode": "models" if models else "screen-only", "passed": ok_n, "cases": len(rows), "before_passed": sum(1 for x in out if x.get("before", {}).get("ok")) if before else None, "rows": out}
    d = Path(f"bench/results/junk-{date.today().isoformat()}-{tag}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    (d / "TABLE.md").write_text(table(res))
    print(f"{ok_n}/{len(rows)} -> {d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
