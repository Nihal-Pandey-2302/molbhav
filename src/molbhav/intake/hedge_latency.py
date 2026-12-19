"""FS23: cascade reader latency with the hedge off (HEDGE_S huge) vs on (default), solo and 3 at once, with the real headless
frontier reader. Output bench/results/hedge-latency-<date>-<tag>/results.json. Dev texts only."""

from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path


def main(argv: list[str]) -> int:
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    from molbhav.contracts import InboundMessage
    from molbhav.eval import extraction as ex
    from molbhav.intake import cascade as C
    from molbhav.intake import extract_latency as E

    tag = argv[argv.index("--tag") + 1] if "--tag" in argv else "run"
    n = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else 24
    rows = E.dataset(n)
    msgs = [InboundMessage(f"hl{i}", "t", "S01", "2026-12-14T10:00:00+05:30", "text", raw_text=r["text"], text=r["text"]) for i, r in enumerate(rows)]
    res = {"n": len(msgs), "variants": {}}
    variants = [("hedge_%gs" % h, h) for h in map(float, argv[argv.index("--hedge") + 1].split(","))] if "--hedge" in argv else [("no_hedge", 1e9), ("hedge_6s", 6.0)]  # noqa: UP031 CI lint: behaviour-neutral, 2026-12-19
    for name, hedge in variants:
        C.HEDGE_S = hedge
        rd = C.make_cascade_reader(ex.cli_reader_factory("hedge-latency"))
        solo, by, toks = [], {"gemma": 0, "frontier": 0, "hedged": 0, "hedged_gemma_won": 0}, []

        def one(m, rd=rd, by=by):
            t = time.time()
            rd(m)
            by[rd.last["answered_by"]] += 1
            by["hedged"] += bool(rd.last.get("hedged"))
            by["hedged_gemma_won"] += bool(rd.last.get("hedged")) and rd.last["answered_by"] == "gemma"
            u = getattr(rd, "last_usage", None)
            if u and rd.last["answered_by"] == "frontier":
                toks.append(u)  # noqa: B023 CI lint: behaviour-neutral, 2026-12-19
            return time.time() - t

        for m in msgs:
            solo.append(one(m))
        three = []
        for k in range(0, len(msgs) - 2, 3):
            with ThreadPoolExecutor(3) as pool:
                three += list(pool.map(one, msgs[k : k + 3]))
        res["variants"][name] = {"solo_s": {"p50": E.pct(solo, 0.5), "p95": E.pct(solo, 0.95), "max": round(max(solo), 2)}, "three_at_once_s": {"p50": E.pct(three, 0.5), "p95": E.pct(three, 0.95), "max": round(max(three), 2)}, "answered": by, "frontier_usage_samples": toks[:3], "n_frontier_usage": len(toks)}
        print(name, json.dumps(res["variants"][name]), flush=True)
    d = Path(f"bench/results/hedge-latency-{date.today().isoformat()}-{tag}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
