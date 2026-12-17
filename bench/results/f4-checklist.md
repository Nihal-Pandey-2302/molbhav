# F4 checklist: Fri 2026-12-18 22:00 IST, one-shot final run

Written by eval on 2026-12-16 from a dry run on dev data (no SIE or LLM calls). Times marked "measured" are from that dry run
(`demo/freeze2.py --dry` 2.6 s, `readme-check --talk` 2.1 s, `doc-lint` 0.5 s, `ui readme --check` 0.7 s); the arm times are from
`bench/results/post-freeze-estimate/ESTIMATE.md`. Run each command from the repo root at the freeze SHA's tree plus the committed
result files. Stop at the first red step and use the "if it fails" column.

## Before F4 (the post-freeze plan, `bench/results/post-freeze-plan.md`, ends about Fri 07:00)

| # | Command | Expect | Time | If it fails |
|---|---|---|---|---|
| 1 | `uv run molbhav eval holdout2-final --arms live=h2-final-live all-sie=h2-final-all-sie full=h2-final-full baseline=h2-final-baseline --reps live=3,all-sie=3,full=2,baseline=2 --out bench/results/holdout2-final` | exit 0, `SUMMARY.md` without "DRY RUN" or "GATE FAILURES"; 28 scenarios per arm | minutes | A run with an infra hit is listed for rerun, not scored: rerun that arm (0.7-1.1 h each) |
| 2 | `uv run molbhav eval cost-per-neg --arms live=h2-final-live all-sie=h2-final-all-sie baseline=h2-final-baseline --out bench/results/cost-per-negotiation-holdout2` | `cost.json`; the Q&A `cost` answer reads it | seconds | Missing ledger rows: check `bench/spend.jsonl` has the arms' run ids |
| 3 | `uv run molbhav eval value-metrics --arms live=h2-final-live all-sie=h2-final-all-sie baseline=h2-final-baseline --out bench/results/finals/value --session-card <final session folder>` | `value.json`, `VALUE.md`; arms `live`, `all-sie`, `baseline` | seconds | Missing arm: prefix typo. `all-sie` is needed for `allsie_frontier_tokens` |
| 4 | `uv run python -m molbhav.match.fs51_probes` (sie, books the SIE lock itself) | baseline precision 55/59, recall 55/56, asks 17/21 or better | about 10 min | Worse than baseline: tell sie and coord; no tuning against it |
| 5 | `bench/final-slot.sh <freeze-2 sha>` after booking the SIE | `rt-final-full`, `rt-final-baseline`, `rtcompare`, `stress-final-full` written | about 0.7 h | Rerun the failed part only; a red-team message sent with a bad claim is a blocker for coord |
| 6 | `uv run molbhav eval f3-gate --out bench/results/f3-gate-final` | all rows PASS | minutes | Quote the failing row to the owning role |

## F4 itself

Set the environment variables once for the whole sequence; `MOLBHAV_SIE_MODE=live` matters for step 11: without it `freeze2`'s read-cache check looks at the local-mode dev cache (239 reads unfilled, by design) and the non-dry run fails with NO-GO. With it the check reads OK / OK (0 missing). The engine is decided at F4 from the matched arms and world's slot 10.

```text
export MOLBHAV_SIE_MODE=live
export MOLBHAV_FINAL_ENGINE=live            # or all-sie
export MOLBHAV_FINAL_SESSION=<absolute path of the final recorded session folder, as named in the F3 recording>
```

| # | Command | Expect | Time | If it fails |
|---|---|---|---|---|
| 7 | `uv run molbhav eval deck-numbers` | `bench/results/finals/deck.json`, `deck.sources.json`, `deck.pending.json`; the pending file lists nothing but `supplier_link` (ship's fixed copy) | seconds | See "Slots and their producers" below for the file each key waits for |
| 7b | `uv run molbhav eval numbers-card` | `bench/results/finals/NUMBERS-CARD.md`; the "Not available" list is empty except what the talk does not use; no figure marked DEV DATA | 1 s | A row missing here is a key missing from `deck.json`: back to step 7. The presenter says only what is on this card |
| 8 | `uv run python demo/freeze2.py --dry` | exit 0; report `demo/out/freeze2/report.md` shows every input READY, no OPEN or STALE row, "Deck slots still open (0)" | 3 s (measured) | Each open slot names its producer in the report; fix that producer, re-run step 7 |
| 9 | `uv run molbhav eval readme-check` and `uv run molbhav eval readme-check --talk` | both "0 unmatched figures, 0 superseded refs"; `--talk` also lists `unknown_keys: none` | 3 s (measured) | An unmatched figure is typed by hand or stale: fix the doc through its owner, never the result file |
| 10 | `uv run molbhav eval doc-lint` and `uv run molbhav ui readme --check` | 0 problems; "README generated blocks are current" | 1 s (measured) | Broken link or anchor: send ship the line |
| 11 | `uv run python demo/freeze2.py` (without `--dry`) | exit 0 and every build step exit 0 (deck, readme, qa, narration, replay, export); no `⟨` left in the built deck or Q&A sheet | about 1 min | Never use `--allow-open` for the real run. A STALE row means a newer run exists under the same name: point the generator at it (ship) or delete the stale reference |
| 12 | `grep -rl '⟨' docs/deck-finals docs/site demo/out/qa-sheet` | no output | seconds | The file named has an unfilled slot: back to step 7 |
| 13 | `uv run pytest -q tests/eval` and `uv run ruff check src/molbhav/eval tests/eval` | all pass | about 10 s | Report to the owner of the failing test |
| 13b | `uv run molbhav eval po-accept-app --out bench/results/po-accept-app-final --dir <final session dir> --dir '<final session dir>/items/*'` (the final recorded session, including the basket run) | exit 0; "Runs with a mismatch: 0"; "Basket runs ... 1 checked" when a basket was recorded | seconds | A mismatch names the run and line: report to coord before the recording is used |

After F4 and before F5: the home-path scrub (replace `/home/nihal/Projects/Infer-a-thon/` with a repo-relative path in committed
result files, figures byte-identical; `run.db` files checked separately), then steps 9 and 10 again.

## Slots and their producers (from the dry run)

`deck_finals.SLOTS` has 69 slots. On dev data 37 were open; after the producers added on 2026-12-16 each has one of these:

| Keys | Producer | Reads | Fills when |
|---|---|---|---|
| `holdout_deals`, `holdout_n` | `eval deck-numbers` (`holdout_figures`) | `holdout2-final/SUMMARY.md`, the `MOLBHAV_FINAL_ENGINE` row | step 1 is real and gate-clean |
| `bluffs_sent`, `blocked`, `bluffs_blocked`, `landed_saving`, `limit_breaches`, `baseline_deals`, `saved_vs_*`, `owner_actions`, `messages_handled`, `cost_*`, `fx_note`, `headline_not_cheapest*`, `final_vs_headline_inr`, `scale_*`, `saved_per_rupee`, `sie_depth` | `eval deck-numbers` (`value_figures`) | `finals/value/value.json` | step 3, and only once step 1's figures exist |
| `allsie_frontier_tokens` | `value_figures`, from `arms.all-sie.frontier_tokens_median` | the all-sie arm's spend rows (`cost_per_neg`) | the `all-sie=` arm is in step 3 |
| `session_s`, `turn_median_s`, `turn_max_s`, `sie_cost_usd`, `msg_limits`, `spend_usd`, `routes` | `eval deck-numbers` (`extra_figures`) | `MOLBHAV_FINAL_SESSION`: `summary.json`, `run.db`, `sie_usage.jsonl`, `bench/spend.jsonl` rows with `run_id` equal to the folder name | the variable is set; `spend_usd` also needs the ledger rows under that run id |
| `money_fuzz`, `real_quotes_fields`, `market_example`, `market_spread` | `extra_figures` | newest `world/results/fw40-*/README.md`, `bench/results/real-quotes-*/SUMMARY.md`, world's market file | always (files exist) |
| `injections_*`, `fuzz_clean`, `intent_acc`, `match_acc`, `judge_typed`, `ask_*`, `load_*`, `cascade_*` | `eval deck-numbers` (`FROM_FILES`) | dev-set result files named in `deck.sources.json` | always; the cascade label says "before d374001" |
| `guard_*`, `sie_card`, `sie_ablation`, `wa_probe` | `deck_finals` itself | held-back guard results, the session card from `finals/sie_usage.jsonl`, `sie-ablation-*/TABLE.md`, newest `wa-security-*/SUMMARY.md` | the files exist (`sie_card` needs ship's `finals/sie_usage.jsonl`) |
| `sie_models` | `deck_finals._sie_rows` | `finals/sie_usage.jsonl` | ship writes the file; the slot is only the fallback |
| `competitors` | `deck_finals.competitors` | `docs/judges-and-competitors.md` table | the file exists |
| `supplier_link` | none, by decision | | coord 2026-12-16: the deck is published, so it carries fixed copy ("scan the QR on screen"); the live QR is only on `/stage` (ship) |

`deck-numbers` replaces only the keys it produces; any other key already in `deck.json` is kept.

## Numbers in the talk documents

`uv run molbhav eval readme-check --talk` traces every figure in `docs/pitch-draft.md` and `docs/judge-qa.md` to a file under
`bench/results/`, skips `⟨F4: ...⟩` placeholders, and fails on an `⟨F4: key⟩` whose key the deck does not read. On the dev tree:
0 unmatched figures in 2 documents (`bench/results/readme-check-talk/SUMMARY.md`). A figure matching a result file only proves the
number exists in some file, not that it is the right one; judge-qa's free-text placeholders (`⟨F4: g3 deals, full⟩` and the like)
are filled by `demo/qa_sheet.py` from its own facts, not from `deck.json`.
