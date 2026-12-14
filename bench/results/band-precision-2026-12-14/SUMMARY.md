# FS47: price_band precision scorer, run on dev (2026-12-14)

Scorer: `src/molbhav/match/band_precision.py` (`uv run python -m molbhav.match.band_precision [--world DIR]` -> results.json here). No SIE, no spend.

**For holdout2 (F3):** call `score_asks(rows)` with one row per band ask a run made, `{"kind": <anomaly kind>, "warranted": bool}`, where `warranted` is
eval's judgement against the labelled truth (the message really carried that misreading or slip). It returns warranted/asks per kind and overall with 95% Wilson
intervals (`eval.stats.wilson`). `labelled_lines(world)` also gives the band's false-alarm rate on a world's labelled lines; pass `--world` the holdout2 world dir (reading that is eval's call).

Dev results (every figure in results.json):
- labelled lines: 23 of the dev lines have a band (147 have too little history, 19 have no sku or rate); the band asked on 0 of 23: false-alarm rate 0.0, 95% CI 0.0-0.143.
  A labelled line is what the supplier meant, so any ask on one is a false alarm; the dev labels carry no anomaly truth, so precision proper cannot be computed from them.
- synthetic leave-one-out on world/wide: 27 clean history lines, 0 asks (false-alarm rate 0.0, CI 0.0-0.125); the perturbed copies (per-kg-as-tonne, 5/6 swap, x3) were asked on 57 of 57 candidates:
  precision 1.0 (CI 0.937-1.0), but those perturbations are the cases the rules were written for and are three per true line, so this is a sanity floor, not evidence of precision in traffic.
- The holdout-1 false alarms (digit swap 1 of 4 warranted: a normal price swapped into a wide band) are the case the FS24 rule tightening targeted; the clean-line pass above includes it (a clean line's own digits are swap-tested) and raised no ask.
- What the dev data cannot say: precision on real misreads. That needs eval's judged asks from holdout2 through `score_asks`.
