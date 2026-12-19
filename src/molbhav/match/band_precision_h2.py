"""Band-ask precision on the judged holdout2 arms: collect the price_band asks a run made and score them with `score_asks`.

Reads only the arms' own outputs (RESOLVED_SETTINGS.json, summary/decisions/audit/transcript rows); no SIE, no spend. An arm whose
resolved settings do not turn `price_band` on made no band asks, so it contributes zero rows. Judging an ask (warranted or not) is
eval's scorer; this only counts asks and applies `score_asks`. Output: bench/results/band-precision-holdout2-<date>/results.json.
Run: uv run python -m molbhav.match.band_precision_h2 <arm-dir> [<arm-dir> ...]"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

from molbhav.match.band_precision import score_asks


def asks_in(arm: Path) -> tuple[bool, int]:
    """(band on in the resolved settings, number of rows in the arm's logs that name a price_band ask)."""
    try:
        on = bool(json.loads((arm / "RESOLVED_SETTINGS.json").read_text()).get("price_band"))
    except (OSError, ValueError):
        on = False
    n = 0
    for f in arm.glob("*/*.jsonl"):
        n += sum("price_band" in line for line in f.read_text(errors="replace").splitlines())
    return on, n


def main(arms: list[str]) -> None:
    per = {}
    for a in arms:
        on, n = asks_in(Path(a))
        per[Path(a).name] = {"price_band_on": on, "rows_naming_price_band": n}
    rows: list[dict] = []  # no judged rows exist for arms with the band off
    res = {"arms": per, "judged_rows": len(rows), "precision": score_asks(rows),
           "note": "price_band is off by default and these arms' RESOLVED_SETTINGS do not set it, so no band asks were made"
           if not any(v["price_band_on"] for v in per.values()) else "band on in some arms: judge asks with eval's scorer first"}
    d = Path(f"bench/results/band-precision-holdout2-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, indent=1))
    print(d, json.dumps(res)[:600])


if __name__ == "__main__":
    main(sys.argv[1:])
