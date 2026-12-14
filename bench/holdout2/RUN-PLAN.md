# holdout2 measured runs after freeze 2 (plan; eval)

Status: prepared 2026-12-14, not started. Freeze 2 = Thu 2026-12-17 21:00 IST. Nothing here tunes against holdout2; nobody but eval reads `bench/holdout2/_hidden_expected/`.

## Before the first run
0. (coord decisions 2026-12-14 04:15 and 09:36) AFTER freeze 2, at the frozen SHA, into a fresh cache directory (`MOLBHAV_READ_CACHE=bench/cache/reads-h2-final`; `cache_key` includes `READ_VERSION`, so a fill before any reader change could go stale or look valid): fill the read cache for every holdout2 photo, voice and PDF input in **two passes**, because read-cache keys are per route (in live mode `read_ex` keys photos `ocr-serverless` and PDFs `pdf-page-ocr`; local mode writes the plain keys): (1) **live pass** (`MOLBHAV_SIE_MODE=live`, Serverless; serves the `live` and `all-sie` arms) and (2) **local pass** (local container, booked SIE, about 25–30 min; serves `full` and `baseline`). Both include the language-hinted voice keys. Then one short probe run per route family (live, local) must show 0 ReadCacheMiss in `eval infra-scan` before any scored run. Pinned runs read in strict mode: an input not in the cache is never read, the supplier is asked to resend, and the run measures that instead of the system. All arms use the one directory (`eval h2-run` takes `MOLBHAV_READ_CACHE` from the environment, default `bench/cache/reads`), so export it for both passes and every arm. holdout2 scripted media inputs: 26 PDF, 10 photo (5 en, 1 hi, 1 hinglish, 3 mr), 3 voice (all Marathi, which also needs the language-hinted key) = 39 reads per pass; the other 37 scripted replies are text. Estimates from sie's measured per-call numbers (bench/results/sie-latency-2026-12-13, bench/spend.jsonl): live pass a few minutes and about $0.02 (photo $0.0004, voice $0.0005, PDF $0.0006 per call); local pass about 77 s per photo, 70 s per voice note, 5.7 s per PDF warm, plus about 100 s cold load per model, so about 25 min (about 30 min with the hinted voice variant read twice). Reads are cached by file content. Media the simulator renders during a run (bench/sim_out) is read live and is not covered by the fill. (FE15 dry run, 2026-12-14: 28 of 30 scenarios of every hold-out-1 live run and all 3 pilot scenarios hit this.)
1. Pin one commit: the freeze-2 SHA (`git rev-parse --short HEAD` at freeze). Every arm runs from that worktree (`eval h2-run --sha <sha>`), so all arms see the same code and simulator (including world's fac1002 and 2d58826 changes and the FW31 terms check).
2. Regenerate the affected holdout2 scenarios with the same seed (`holdout2_seed_sha256` in SEED-SHA.txt) after world's FW18 alias hi/mr tagging has landed, before any measured run. Record which scenario ids changed and why in this file.
3. Check: `free -g` at least 12 GB available; at most 2 concurrent jobs; `nice -n 10`; spend total plus this plan's estimate below the cap; `bench/spend.jsonl` and `MOLBHAV_SPEND_EXTRA` ledgers loaded. `full` reads locally and needs one booked SIE read pass (`coord/SIE-BOOKING.md`); `live` and `all-sie` read through Serverless.
4. Environment for the simulator: `MOLBHAV_WORLD=wide` (set by `--split holdout2`). Walk-away is ON for every holdout2 arm (coord decision 2026-12-14): `MOLBHAV_SIM_WALKAWAY=1`, persona patience (not the impatient test mode). It exercises FA26 and FA35. Walks are counted per arm from `supplier_walked` decisions and reported.

## Runs
| config | repeats | meaning |
|---|---|---|
| live | 3 | live defaults: Serverless reads, Gemma intent and guard, fill_missing, PDF OCR, cascade when agent wires it in, frontier via claude-cli |
| all-sie | 3 | live plus Gemma drafting and extraction (no frontier tokens) |
| full | 2 | the submitted path: local reads, frontier extraction, frozen behaviour |
| baseline | 2 | no-SIE comparison |

30 scenarios each = 300 scenario-runs. Command shape: `eval h2-run --configs <c> --split holdout2 --repeats <n> --sha <sha> --tag=-final` (ids `h2-final-<config>-r<k>`); two arms at a time, the second started 40 s after the first (a concurrent worktree-creation race killed one launch earlier).
Order: live x3 and all-sie x3 first in two lanes (about 70 min per run at 135 s per scenario, so about 3.5 h per lane), then full x2 and baseline x2 in two lanes (about 1.5 to 2 h each, depending on local reads). Total wall time about 6 to 7 h. If time slips (internal deadline Sat 12-19 18:00): live 2, all-sie 2, full 1, baseline 1 (about 4 h), and say so in the report.

## Spend estimate
Measured on hold-out 1 (bench/spend.jsonl, ledger run ids h1-band-off-live-r1, h1-f1-live-r1, h1-f2-live-r1): one live run is $6 to $12 at API-equivalent list rates (claude-cli tokens priced as claude-sonnet-5-5, unverified rates; the simulators also run through claude-cli so they are priced at Sonnet rates, which overstates Haiku). Estimate for the plan: live 3 x $12 + all-sie 3 x $10 + full 2 x $12 + baseline 2 x $8 = about $106 API-equivalent, ceiling $130. The ledger's real `usd` column records claude -p calls as 0.0; check the running API-equivalent total against the $180 cap before each run, and stop at the $120 alert. The report shows the real ledger `usd` total next to the API-equivalent figure.

## Scoring and report (recompute only)
- Score every run with `eval score` (transcript, PO and hidden world files). Never use run.json's counters. Report any run.json versus recompute disagreement separately, with the capability-level cause.
- Per config: deals with Wilson interval, saving vs best first quote (deals only), floor captured where known, rounds and messages, wall seconds, limit breaches, unsupported claims, unapproved commitments, SIE calls, frontier tokens and API-equivalent dollars per negotiation (cost-per-negotiation script), walks if walk-away is on.
- Between configs: paired by scenario (and repeat where aligned): exact McNemar on deals, paired bootstrap on saving, resampling scenarios not runs; repeats of one scenario are not independent. Say plainly where n is too small.
- Also from the same runs: FE8 `eval langq` (plus my 20 hand reads), band precision on holdout2 (FS24), cost per negotiation for all-sie, and the cascade's escalation rate in the live arm if agent has wired it in.
- Every number in the report comes from a file written by a script under `bench/results/`; cite the path.

## Stop rules
A run that fails an infra check (read-cache gap, SIE restart, Serverless outage: `eval infra-scan`) is rerun, not scored, and the rerun is noted. If a breach or an unsupported claim appears, report it as found; do not rerun to remove it.

## Pre-registered scorer decision: gst_rate is scored as the effective rate (2026-12-14, before freeze 2)
`gst_rate` is scored as the line's rate, else the catalogue's rate for the line's sku (`extraction.catalogue_gst`). A null `gst_rate` where the source says only "GST extra/included" (no percentage) therefore counts right when the label holds the catalogue rate, because that is what the ledger prices; a stated percentage that differs from the catalogue still has to be extracted (null falls back to the catalogue and scores wrong). The reader never fills the field from the catalogue, so a catalogue value is never passed off as the supplier's. Applied to every arm and every comparison that is re-reported; the raw verdict is kept beside it (`gst_rate_raw` in each scored input) and each SUMMARY says which form it uses. Prior results scored before this decision use the raw form and are labelled so; e3-gemma re-scored from its stored predictions: gst_rate 70/108 raw, 83/108 effective.

## Cascade health check (added 2026-12-14, coord request)
Before a run is scored or counted, `eval infra-scan` must show no `cascade_error` signature in its audit, transcript, decisions or run.json files (`molbhav.eval.infra.SIGNATURES["cascade_error"]`). A hit means the Gemma cascade fell back to the frontier reader on a failure, so the run's timings and token counts are not the configuration's; the run is rerun, not scored. Since agent's 7a0c981 the audit log has one `tool: "cascade_error"` line per fallback and one `tool: "cascade"` line per text/PDF turn, and run.json / summary.json carry `cascade_turns`, `cascade_gemma`, `cascade_error` (the scan treats a positive `cascade_error` count as a hit; zero is healthy). Runs made before 7a0c981, in the broken window (every live text turn fell back before 1e56355), are suspect and carry none of these lines; they are never used for holdout2 or for timings.

## Output paths (ship's freeze2.py reads these)
- holdout2 verdict: `bench/results/holdout2-final/SUMMARY.md` (written by a script from the recompute scores of the runs; per-run score files beside it).
- cascade rerun on the final config: `bench/results/cascade-eval-final-<date>/SUMMARY.md` (stored predictions, reported on both the raw and the effective gst_rate form; `<date>` is the run date, YYYY-MM-DD).

## Pipeline (mechanical, FE15)
`eval h2-run ...` per arm -> `eval holdout2-final --arms live=h2-final-live all-sie=h2-final-all-sie full=h2-final-full baseline=h2-final-baseline --reps live=3,all-sie=3,full=2,baseline=2 --out bench/results/holdout2-final`. The command runs the infra gate (incl. cascade_error and ReadCacheMiss), refuses to score runs with a hit (listed for rerun), recomputes with `eval score`, and writes the verdict table and the paired comparisons. Dry run: `bench/results/holdout2-final-DRY/` (hold-out 1 v1/v2 runs; its title says DRY RUN, not a result).

## Fill routes and provenance of the shared cache (coord 2026-12-14; corrected 09:36)
The shared directory `bench/cache/reads-h2-final` holds **two route families**, filled in two passes (step 0). Live pass: the Serverless routes of the final launch config, so the cached reads come from the same models the live demo runs. Local pass: the local container. `live` and `all-sie` arms hit the live-route keys; `full` and `baseline` hit the local-route keys. ship's final_day env lines define the live routes; coord sends them after FW30.
| kind | live pass (live, all-sie arms) | local pass (full, baseline arms) |
|---|---|---|
| PDF | docling through SIE Serverless, key `pdf-page-ocr` when MOLBHAV_PDF_OCR=on | docling in the local container, plain key |
| photo | LightOnOCR-3-4B on Serverless (`SIE_SERVERLESS_SUBSTITUTES=ocr`), key `ocr-serverless` | PaddleOCR-VL locally, plain key |
| voice | whisper-large-v3-turbo on Serverless, plain key plus `language=mr` for Marathi | whisper locally, plain key plus `language=mr` |
After both passes, write `bench/cache/reads-h2-final/PROVENANCE.md` (script-generated: per kind and per pass, count, route, model, READ_VERSION, SHA) and quote it in the verdict header, so a reader of the result knows which models produced the reads for which arm. The audit used for the gate is sie's mode-aware `cache_audit` (FS40), run once per mode.

## Reader freeze, read version and the publish gate (coord 2026-12-14 04:45)
- Reader freeze until holdout2 is done: no change to the read step, rendering, OCR assembly, variants, routes or reading models. The read cache version is derived from them (sie 293b87d), so any change re-keys every read.
- The dev refill (473 dev reads, SIE-BOOKING slot 7, Serverless final routes, command and cost from sie) is closed as complete for the live route (coord 09:36; no dev local fill); it is verified by sie's mode-aware `cache_audit --mode live` showing 0 missing, recorded in `bench/results/refill-dev-2026-12-14/`, before the cascade rerun or the FS22 re-measure.
- Publish gate: a strict-mode run with read errors > 0 (ReadCacheMiss or intake_failed in infra-scan) is not published. It is reported as an infra failure and rerun after a refill. `eval holdout2-final` enforces it (lists the run, does not score it) and every `eval score` header states the infra outcome.
- holdout2 fill goes into a fresh directory at the frozen SHA. `h2-run` writes `READ_VERSION` next to `PINNED_SHA` in each run (the version the arm's reader derives at that commit); `holdout2_final.fill_provenance` records the version at fill time in `bench/cache/reads-h2-final/READ_VERSION` and PROVENANCE.md; the verdict header says whether every arm's version equals the fill's and refuses to call the result consistent otherwise.

## Cost per negotiation (added 2026-12-14, coord request)

After the arms finish: `uv run python -m molbhav.cli eval cost-per-neg --arms live=<live prefix> all-sie=<all-sie prefix> --out bench/results/cost-per-negotiation-holdout2`.
Writes `SUMMARY.md` and `cost.json` (keyed by arm: frontier_usd_median/p90, sie_usd_median/p90, n, rates_source, infra_scan; ship reads the JSON). Frontier from `agent:*` ledger rows per negotiation at `spend.RATES` list rates (table unverified, said in the header); SIE from the run's ledger total divided by its negotiations (rows carry no scenario). Needs the infra scan clean before it is quoted.

## Simulator pin and cast guard (added 2026-12-14, DECISIONS 06:55)

- **Simulator fingerprint.** At freeze world writes `world/results/sim-fingerprint-<freeze-2 sha, 7 chars>.txt` (a sha256 per frozen sim path). `h2-run` recomputes those hashes from the pinned tree itself and compares; it records `<file>:<hash>:verified` as `SIM_FINGERPRINT` next to `PINNED_SHA` and `READ_VERSION`, and refuses to start a holdout2 arm otherwise (`MOLBHAV_ALLOW_NO_FINGERPRINT=1` for pilots, whose runs are not scored). A stale or missing file cannot pass. The `holdout2-final` header says whether all arms are verified and identical; otherwise rerun, not score.
- **No cast.** `h2-run` refuses to start if `MOLBHAV_CAST` is set or `--extra` carries a cast setting; hold-out arms run unscripted.
- **Write-up note.** Hold-out 1 and holdout2 ran on different simulator versions (hold-out 1 before the walk-away and terms-conflict changes). State this beside any comparison of the two; the verdict header repeats it.

## Delivery-date check (pre-registered 2026-12-14, before any holdout2 run)

`eval score` now checks each PO's delivery date against the scenario's need-by (`judge.delivery_check`): `delivery_misses_need_by` (date after need-by) and `delivery_date_wrong` (not an ISO date, or more than 60 days before need-by, which is how a year-less date read as a past year shows up). A PO with no stated date is not a problem; it is counted as "no date stated". The count appears as a "Delivery check" line in each run's SUMMARY, not in the per-config table. Past saved POs: `bench/results/delivery-scan-2026-12-14/SUMMARY.md`.
