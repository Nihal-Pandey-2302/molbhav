"""Latency of simulated suppliers on the Anthropic API (claude-haiku-5-5), per reply.

    uv run molbhav world simlatency [--n 12] [--out world/cache/sim_latency.json]

Drives a few live suppliers (Hinglish, Marathi, Hindi, English) through an enquiry and counters
and records, per reply, the seconds the model call took and whether the model's wording was used
or the template answered (model error, timeout, or the floor check refusing the wording). Spend is
metered through eval's ledger (label sim:<id>). Needs ANTHROPIC_API_KEY (environment or .env).
"""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path

CASES = [("S01", "TMT-12-FE500D"), ("S02", "TMT-12-FE500D"), ("S04", "TMT-12-FE500D"),
         ("S06", "TMT-12-FE500D"), ("S13", "PIPE-PVC-25"), ("S11", "BRICK-RED-9X4X3")]
OFFERS = ["Please quote for 2 units, delivery by Friday.", "Our offer is Rs {x}. Can you do this?",
          "Our offer is Rs {y}. Can you do this?"]


def run(n: int, out: Path, run_id: str = "simlatency") -> dict:
    from molbhav.sim import Supplier
    from molbhav.sim.supplier import numbers_in

    rows = []
    for sid, sku in CASES:
        if len(rows) >= n:
            break
        s = Supplier.from_world(sid, sku, backend="anthropic", run_id=run_id)
        s.fmt = "text"
        thread: list = []
        price = None
        for i, msg in enumerate(OFFERS):
            if len(rows) >= n:
                break
            x = round((price or s.opening) * 0.96, 2) if price else 0
            y = round((price or s.opening) * 0.93, 2) if price else 0
            thread.append({"role": "buyer", "text": msg.format(x=x, y=y)})
            s.last_latency_s = 0.0
            t0 = time.monotonic()
            s.reply(thread)
            wall = time.monotonic() - t0
            thread.append({"role": "supplier", "text": s.last_text})
            nums = [v for v in numbers_in(s.last_text) if v > 0]
            price = nums[0] if nums else price
            rows.append({"supplier": sid, "lang": s.lang, "sku": sku, "turn": i + 1,
                         "wall_s": round(wall, 2), "model_call_s": round(s.last_latency_s, 2),
                         "worded_by": s.last_source})
    rich = _rich_timing()
    walls = [r["wall_s"] for r in rows]
    res = {"model": "claude-haiku-5-5", "n": len(rows), "median_wall_s": round(statistics.median(walls), 2),
           "max_wall_s": max(walls), "worded_by": {k: [r["worded_by"] for r in rows].count(k) for k in
                                                   ("model", "template", "bare")},
           "rich_reply_render_s": rich, "rows": rows}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n")
    return res


def _rich_timing(n: int = 4) -> dict:
    """Seconds for a whole reply of each kind, model call included (haiku): wall time per kind and
    language. Voice needs piper-tts; a kind that cannot be made here is left out."""
    import tempfile

    from molbhav.sim import Supplier

    plan = [("voice", "S02", "mr"), ("voice", "S06", "en"), ("voice", "S04", "hi"), ("photo", "S02", "mr"),
            ("photo", "S01", "hinglish"), ("pdf", "S06", "en"), ("pdf", "S04", "hi")]
    out: dict = {}
    for kind, sid, lang in plan:
        s = Supplier.from_world(sid, "TMT-12-FE500D", backend="anthropic", mix=1.0, seed=3,
                                hi_voice=True, out_dir=Path(tempfile.mkdtemp()), run_id="simlatency")
        s._rich_pick = lambda n_prior, k=kind: k if n_prior else "text"
        thread: list = []
        times = []
        for i in range(n + 1):
            thread.append({"role": "buyer", "text": f"Our offer is Rs {54000 - i}. Can you do this?"})
            t0 = time.monotonic()
            try:
                r = s.reply(thread)
            except RuntimeError:  # piper-tts not installed
                break
            dt = time.monotonic() - t0
            thread.append({"role": "supplier", "text": s.last_text})
            if r.kind == kind:
                times.append(round(dt, 2))
        if times:
            out[f"{kind}_{lang}"] = {"n": len(times), "median_s": round(statistics.median(times), 2),
                                     "max_s": max(times)}
    return out


def main(argv: list[str] | None = None) -> int:
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--n", type=int, default=12)
    p.add_argument("--out", default="world/cache/sim_latency.json")
    a = p.parse_args(argv)
    r = run(a.n, Path(a.out))
    print(f"n={r['n']} median {r['median_wall_s']} s, max {r['max_wall_s']} s -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
