"""One booking for the FS50 slot: FS51 judge-typed item probes first (warm container), then the FS50 pre-warm measurement
(which restarts the container for its cold arm). Run only in the booked slot, after eval's ping:

  MOLBHAV_SIE_MODE=live nice -n 10 uv run python -m molbhav.sie.fs50_slot [--rounds 3] [--idle 300]
"""

from __future__ import annotations

import sys

from molbhav.sie.book import booked


@booked("FS50 pre-warm measurement + FS51 judge-typed item probes")
def main(argv: list[str]) -> int:
    import json
    from pathlib import Path

    from molbhav.match import fs51_probes
    from molbhav.sie import cost, prewarm_measure

    usage = Path("bench/sie_usage.jsonl")
    n0 = len(usage.read_text().splitlines()) if usage.exists() else 0
    rc = fs51_probes.main(["--no-book"])
    rc2 = prewarm_measure.main.__wrapped__(argv)  # the undecorated body: this function already holds the booking
    rows = usage.read_text().splitlines()[n0:] if usage.exists() else []
    out = prewarm_measure.OUT
    out.mkdir(parents=True, exist_ok=True)
    mine = out / "slot_usage.jsonl"
    mine.write_text("\n".join(rows) + "\n")
    summary = cost.summarize(mine)  # credits and dollars of this slot's calls only, from bench/sie_usage.jsonl rows
    (out / "slot_cost.json").write_text(json.dumps({"rows": len(rows), "cost": summary}, indent=1, default=str))
    print("slot SIE calls:", len(rows), "cost:", json.dumps(summary, default=str)[:400])
    return rc or rc2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
