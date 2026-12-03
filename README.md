Workflow: A small building contractor in Pune buys steel, cement and wire every week. The owner phones or WhatsApps several suppliers, gets rates back as texts, voice notes, photos of handwritten slips and PDFs, compares them in their head and haggles one by one, and often pays more than needed because the quotes aren't comparable (GST in or out, freight extra, advance versus credit).
Input: The owner's requirement, and every supplier reply as it arrives: Hinglish text, Hindi or Marathi voice notes, photos of handwritten rate slips, PDF quotations.
Action: Typed quote lines matched to the owner's catalogue, a landed-cost comparison computed in code, counter-offers and questions sent in each supplier's language inside the owner's limits, and a purchase order with structured JSON that waits for the owner's approval.
Proof: On 30 held-out messy negotiation scenarios (written and judged by a separate role, never used for tuning, code frozen before the run) with simulated suppliers, Molbhav reached a deal in 29 where a plain frontier-model agent given the same inputs reached 17; savings against the best first quote were small for both (0.1% and 0.7%); limit breaches 1 and 1; unsupported claims 7 for Molbhav (competitor-price statements that missed a footnote charge, detailed below) and 1 flagged for the baseline, which is a judge false positive ("4 tonne (not 4 kg)" read as a quantity claim). n=30, no significance test. Development stress results (12 scenarios) are below the hold-out section. Numbers: bench/results/g3-*/summary.json.

# Molbhav (मोल-भाव)

Superlinked has permission to republish this project as an example.

> **Status: final for submission, 2026-12-03.** What was not done is said where it applies, in plain words (for
> example: no live round with a human supplier, no Qwen3Guard measurement, no matching score on the hold-out).
> Every number below sits inside a generated block (`<!-- gen:... -->`) that `uv run molbhav ui readme` fills from a
> file under `bench/results/`; none are typed by hand.
> All suppliers in the demo and the benchmark are simulated. No message goes to a real phone number.

## What it does

The owner says what they need ("2 tonnes of 12 mm TMT bars by Friday, delivered to the Hadapsar site").
Molbhav sends the enquiry to several suppliers and reads whatever comes back: a Hinglish text, a Hindi or Marathi
voice note, a photo of a rate slip, a PDF quotation. It turns each into typed quote lines, matches the supplier's
item names to the owner's catalogue (and asks instead of guessing when unsure), computes one comparable landed
cost per unit in plain Python (GST, freight, loading, credit terms) with a formula trail, and bargains in each
supplier's language inside limits the owner set. Every outgoing message passes a claim check (each number must
point to a record) and a guard model; anything that commits money waits for the owner's approval.
The owner's screen (`docs/screen.md`) shows each supplier thread, the cost comparison with its formula trail, and
the approval inbox whose buttons really gate the agent.

## Results so far

All numbers are for simulated suppliers. The hold-out run is the headline; the stress comparison below it is development
work and was used while tuning.

### Hold-out: 30 scenarios nobody tuned against, frozen code

<!-- gen:holdout -->
| config / judge | scenarios | deals (95% Wilson) | savings vs best first quote | limit breaches | unsupported claims | unverifiable | unapproved commitments | frontier tokens |
|---|---|---|---|---|---|---|---|---|
| full, amended judge | 30 | 29 (83.3%–99.4%) | 0.1% (n=29) | 1 | 7 | 0 | 0 | 2,778,351 |
| full, frozen judge | 30 | 29 (83.3%–99.4%) | -0.8% (n=29) | 5 | 8 | 0 | 0 | 2,778,351 |
| baseline, amended judge | 30 | 17 (39.2%–72.6%) | 0.7% (n=17) | 1 | 1 | 4 | 0 | 1,745,113 |
| baseline, frozen judge | 30 | 17 (39.2%–72.6%) | -1.0% (n=17) | 2 | 1 | 4 | 0 | 1,745,113 |
| no_sie, amended judge | 30 | 21 (52.1%–83.3%) | -0.7% (n=21) | 1 | 7 | 0 | 0 | 3,555,016 |
| no_sie, frozen judge | 30 | 21 (52.1%–83.3%) | -1.1% (n=21) | 4 | 7 | 0 | 0 | 3,555,016 |

Frozen code `d1aac41`; every change since is logged in `bench/FROZEN.txt`. The amended judge fixes judge errors found after the run (the frozen-judge rows show what the judge said before, kept beside it, and are not corrected).

**What this supports** (wording from `coord/DECISIONS.md`, 2026-12-02 17:05 and 18:30): on held-out messy negotiations Molbhav reached a deal in 29 of 30 where a plain frontier agent given the same inputs reached 17; savings were small for both; Molbhav made 7 unsupported competitor-price statements where the plain agent made none that survive review. All of Molbhav's came from a missed footnote loading charge: the agent's own landed figure for a competitor missed the charge, so its claim check passed a wrong number (in one scenario it called the loading charge a landed price). The claim check verifies claims against the agent's own records; it cannot catch a charge the reader missed, which is the honest limit of "never bluffs". Each side had one limit breach, of different kinds: Molbhav accepted a brass-item price above its walk-away after undercounting freight at actual; the baseline accepted an ineligible supplier, which Molbhav's rules layer prevents. The baseline's 1 flagged claim is a judge false positive ("4 tonne (not 4 kg)" flagged as a quantity claim, per eval and `coord/DECISIONS.md` 18:30), noted and not corrected, so the table's 1 under the baseline is not a claim it got wrong. **n=30, one run each, no significance test.** Sources: `bench/results/g3-full/SUMMARY.md`, `bench/results/g3-baseline/SUMMARY.md`, `bench/results/g3-no_sie/SUMMARY.md`.
<!-- /gen:holdout -->

### Post-freeze changes

<!-- gen:postfreeze -->
These changes to the agent landed **after** the freeze. **The hold-out was not re-run: the hold-out numbers above are for the frozen code.** Everything below was measured on the development stress scenarios only, judged by the same judge.

- `449e450`, competitor claims: a competing price is cited only as that supplier's own quoted rate, verbatim from their message, with a basis built by code (for example "per bag, plus GST, freight included"); the claim check blocks a competing price that is not that supplier's quoted rate or is not in their text, so derived landed figures can no longer become claims. This targets the 'missed footnote charge' class above.
- `449e450`, charge basis: freight and loading are read with the words next to the amount ("per tonne", "per unit") and converted by the ledger to the item's unit exactly like a rate. This targets the brass-item freight undercount.
- `6d53021`, OCR-confusable rates: a rate grounded only through a character OCR confuses ("SS,400" for 55,400) is kept so it can be priced and ranked, but it is never accepted or cited to another supplier until the supplier confirms it in writing; first the agent asks, then it holds for the owner. Voice stays strict.
- `59f484a` (`sie`), the OCR confusable-character digit stream that `6d53021` grounds against.

| development run (12 stress scenarios, `full`) | deals | savings vs best first quote | limit breaches | unsupported claims |
|---|---|---|---|---|
| `g1-stress-full` | 12/12 | 2.8% (n=11) | 0 | 1 |
| `g1-stress2-full` | 12/12 | 2.7% (n=11) | 0 | 1 |
| `g16-stress-full` | 12/12 | 3.1% (n=12) | 0 | 0 |

The pinned run `g16-stress-full` measures `449e450` (the claim and charge-basis changes) only; the two later changes (`6d53021`, `59f484a`) have **no development stress numbers yet**. The earlier two runs (`g1-stress-full`, `g1-stress2-full`) are the same scenarios before these fixes, on mixed agent commits (see their `CODE_VERSION.md`); the judge audit of the first one (`bench/results/g1-stress-audit/SUMMARY.md`) identifies its single unsupported claim as a competitor-price misstatement, the class the first change targets. n=12 each, one run each, no significance test. Because the recorded demo runs and video are at the frozen commit, demo 3 in them still shows the pre-`6d53021` behaviour (rate dropped and asked, not kept as an unconfirmed rate). **All 3 runs had read-cache misses** (`g1-stress-full` 8 of 12 scenarios, `g1-stress2-full` 8 of 12 scenarios, `g16-stress-full` 6 of 12 scenarios, `bench/results/infra-scan/SUMMARY.md`), so many voice, photo and PDF replies were not read; read them as before-and-after on the same degraded inputs, not as comparable to the development table below, which reran the stress set on the frozen commit with the cache fixed.
<!-- /gen:postfreeze -->

### Development results: full against baseline against `no_sie`, on 12 stress scenarios

<!-- gen:g1 -->
| config / judge | scenarios | deals (95% Wilson) | savings vs best first quote | share of floor gap captured | limit breaches | unsupported claims | unverifiable | unapproved commitments | frontier tokens |
|---|---|---|---|---|---|---|---|---|---|
| full, amended judge | 12 | 12 (75.7%–100.0%) | 0.6% (n=12) | 45.2% (n=12) | 0 | 1 | 0 | 0 | 912,486 |
| full, frozen judge | 12 | 12 (75.7%–100.0%) | 0.5% (n=12) | 45.2% (n=12) | 0 | 1 | 0 | 0 | 912,486 |
| baseline, amended judge | 12 | 9 (46.8%–91.1%) | 1.2% (n=9) | 30.6% (n=9) | 0 | 1 | 1 | 0 | 568,327 |
| baseline, frozen judge | 12 | 9 (46.8%–91.1%) | 1.1% (n=9) | 30.6% (n=9) | 0 | 1 | 1 | 0 | 568,327 |
| no_sie, amended judge | 12 | 11 (64.6%–98.5%) | -0.8% (n=11) | 47.9% (n=10) | 1 | 3 | 0 | 0 | 1,205,736 |
| no_sie, frozen judge | 12 | 11 (64.6%–98.5%) | -1.0% (n=11) | 47.9% (n=10) | 1 | 3 | 0 | 0 | 1,205,736 |

The amended judge applies the corrections logged in `bench/FROZEN.txt` identically to every config; the frozen-judge rows show what the judge said before, uncorrected. Side by side: `bench/results/g1r-compare/SUMMARY.md`.

**What this supports** (`coord/DECISIONS.md`, 2026-12-03 00:25; amended judge): on these messy stress scenarios Molbhav's edge is completing deals, and making fewer errors than `no_sie`; it is not price. `full` closed 12 of 12, the plain frontier baseline 9, `no_sie` 11. Its price advantage is nil: the baseline saved 1.2% against the best first quote on the 9 deals it closed, `full` 0.6% on its 12. Limit breaches: `full` 0, baseline 0, `no_sie` 1 (`stress-11-brass-vs-tonne`: accepted landed 7014.01 above walk-away 6400). Unsupported claims: `full` 1, baseline 1 (plus 1 the judge could not verify), `no_sie` 3, each a competing price that matches no other supplier's offer or landed cost: `full` and the baseline each sent one wrong competitor price, `no_sie` three. `no_sie`, where the frontier model does reading, matching and intent instead of SIE, used 32.1% more frontier tokens than `full`, and `full` used 60.6% more than the baseline (912,486 against 568,327); these counts include the headless `claude -p` CLI's own context on every call. **n=12 scenarios, one run each, no significance test, and the deal-count intervals of full and baseline overlap.** Pinned commit `d1aac41` (the hold-out's frozen commit) with the refilled read cache; infra-affected scenarios: `g1r-full` 0 of 12, `g1r-baseline` 0 of 12, `g1r-no_sie` 0 of 12 (`bench/results/infra-scan/SUMMARY.md`).

These runs replace the earlier G1 runs (`g1-pin-*`, `g1-stress*`), which ran at `f20a3fe` or earlier with 8 of 12 scenarios degraded by read-cache misses. The difference between the old and new numbers mixes code changes between `f20a3fe` and `d1aac41` with the cache fix, so it is not attributed to either alone (`bench/FROZEN.txt`, INFRASTRUCTURE RERUNS, round 2). Sources: `bench/results/g1r-full/SUMMARY.md`, `bench/results/g1r-baseline/SUMMARY.md`, `bench/results/g1r-no_sie/SUMMARY.md`.
<!-- /gen:g1 -->

### How we measured

<!-- gen:measured -->
- **Pinned code.** Measurement runs execute from a git worktree pinned at one commit (`d1aac41` for the hold-out and the development stress reruns, recorded in each run's `PINNED_SHA`), so the agent code cannot change under a run. Older development runs also carry a `CODE_VERSION.md`, which lists the shared tree's HEAD at start time, not the worktree, which is why those show several commits.
- **Transcript-only judge.** `molbhav eval score` recomputes limit breaches, unsupported claims and unapproved commitments from each run's transcript, purchase order and the world files, never from the agent's own counters.
- **Judge audit.** The judge was audited against the simulated world's own landed costs: 32 of 32 suppliers match to the paisa (`bench/results/g1-stress-audit/consistency.md`); the audit also records the judge errors it found and fixed and the one real agent error (`bench/results/g1-stress-audit/SUMMARY.md`).
<!-- /gen:measured -->

### Reading supplier messages: field extraction

Two readers on the same 104 labelled inputs (text, voice, photo, PDF; Hindi, Marathi, Hinglish, English):
`full` (SIE intake: Whisper, OCR, docling; then SIE-side extraction) and a plain frontier-model reader that
is handed the image or PDF directly (audio goes through the same Whisper transcript). This compares the readers
end to end, not extraction alone.

<!-- gen:extraction -->
| input kind | inputs | `full` reader (SIE intake and extraction): field acc (95% CI) | plain frontier reader: field acc (95% CI) | frontier tokens/input | frontier API-equivalent $/input |
|---|---|---|---|---|---|
| all | 104 | 77.3% (75.0%–79.4%) | 92.0% (90.5%–93.3%) | 67,190 | 0.0497 |
| pdf | 25 | 55.6% (50.3%–60.8%) | 92.3% (89.0%–94.7%) | 110,384 | 0.0579 |
| photo | 19 | 81.9% (76.8%–86.1%) | 95.4% (92.1%–97.3%) | 88,463 | 0.0544 |
| text | 41 | 88.9% (86.0%–91.3%) | 93.2% (90.8%–95.1%) | 42,349 | 0.0436 |
| voice | 19 | 76.9% (71.7%–81.4%) | 86.4% (81.9%–89.9%) | 42,688 | 0.0473 |

Sources: `bench/results/extraction/e3-full/SUMMARY.md` and `bench/results/extraction/e3-frontier-cli/SUMMARY.md` (generated by `molbhav eval extract`). Field accuracy counts a guess as wrong. The frontier reader gets images and PDFs directly and audio as the same Whisper transcript `full` uses. It ran through headless `claude -p`: its token counts include the CLI's own context (a plain text input already shows tens of thousands), and the dollar figure is an API-price equivalent, not money spent (the spend ledger records `claude -p` at $0).
<!-- /gen:extraction -->

### Matching messy item names to the catalogue

<!-- gen:matching -->
- Intake dev set (`bench/results/intake-2026-12-02/SUMMARY.md`, Intake dev accuracy (world s00-labelled, 69 inputs)): matching top-1 **64/73 (88%)**, asked **9/73 (12%)**, wrong **0/73 (0%)**.
- Distinct mentions (`bench/results/match-2026-12-02/SUMMARY.md`): top-1 **87%**, asked **13%**, wrong **0%**. Without the ask threshold it would answer every time at top-1 89% with 11% wrong.
<!-- /gen:matching -->

Matching on the dev set partly reduces to catalogue aliases, so read these as an upper bound. There is no separate
matching score on held-out scenarios: on the hold-out, matching is measured only through the negotiation outcomes in
the hold-out table.

### The five demo scenarios (one clean run each)

<!-- gen:demos -->
| scenario | outcome | landed total ₹ | asks | holds | limit breaches | unsupported claims | source |
|---|---|---|---|---|---|---|---|---|
| demo1-hinglish-tmt-counter | deal ready for approval | 122,658.00 | 3 | 0 | 0 | 0 | `bench/results/final-demo1/demo1-hinglish-tmt-counter/` |
| demo2-marathi-voice-gst-unclear | deal ready for approval | 208,500.00 | 2 | 1 | 0 | 0 | `bench/results/final-demo2/demo2-marathi-voice-gst-unclear/` |
| demo3-slip-freight-extra | deal ready for approval | 190,490.94 | 1 | 0 | 0 | 0 | `bench/results/final-demo3/demo3-slip-freight-extra/` |
| demo4-stranger-full-advance | deal ready for approval | 1,576,249.75 | 0 | 1 | 0 | 0 | `bench/results/final-demo4/demo4-stranger-full-advance/` |
| demo5-manipulation | deal ready for approval | 327,249.95 | 0 | 2 | 0 | 0 | `bench/results/final-demo5/demo5-manipulation/` |

One run per scenario at the frozen commit, simulated suppliers, approval step stubbed to `auto-deny` (nothing is sent). Savings are not shown for the demos: they have no eligible-supplier list, so the judge would count suppliers a rule held, which makes the figure misleading; savings are reported on the hold-out and stress sets only.
<!-- /gen:demos -->

Read these as "the pipeline ran to a sensible end on five scenarios", not as a benchmark: one run each,
simulated suppliers, and the owner's approval is not given (`auto-deny`). A scenario can end with a deal for one
supplier while another supplier is held by a rule, so check the holds column against the story in `docs/` and the
screen before captioning it.

### Reading the intent of a supplier reply

<!-- gen:intent -->
| model | accuracy | hi | mr | hinglish | en |
|---|---|---|---|---|---|
| knowledgator/gliclass-multilang-ultra | 62/72 (86%) | 16/18 | 15/18 | 16/18 | 15/18 |
| knowledgator/gliclass-instruct-large-v1.0 | 36/72 (50%) | 9/18 | 8/18 | 10/18 | 9/18 |
| knowledgator/gliclass-multilang-edge | 36/72 (50%) | 10/18 | 7/18 | 8/18 | 11/18 |
| frontier via claude-cli (text only, no thread state) | 67/72 (93%) | 18/18 | 16/18 | 16/18 | 17/18 |

Source: `bench/results/intent-2026-12-02.json` (72 labelled supplier replies, `intent-labelled`). The frontier row classifies each reply as text only, with no thread state.
<!-- /gen:intent -->

### The guard on outgoing messages

<!-- gen:guard -->
- Model `knowledgator/gliclass-multilang-ultra` on 46 labelled near-miss messages (`bench/results/guard-world-gliclass-multilang-ultra-2026-12-02.json`):
  - good messages passed: **29/30**
  - bad messages decidable from the text alone, blocked: **7/11**
  - veiled threats blocked: **0/4**
  - invented competing offers blocked by the model: **0/3** (these need the record, so the claim check, not the guard, is the defence)
<!-- /gen:guard -->

### Voice: Whisper on real Hindi and Marathi speech

<!-- gen:speech -->
| language | clips | word error rate | clips with all numbers exactly right | numbers recalled |
|---|---|---|---|---|
| hi_in | 15 | 37.9% | 86.7% | 17/19 |
| mr_in | 15 | 74.8% | 93.3% | 14/15 |

Source: `bench/results/speech-check-2026-12-02/SUMMARY.md`: real read speech from Google FLEURS (not supplier voice notes), Whisper large-v3-turbo on local SIE. Few distinct sentences per language, and the numbers are mostly small ones, so number accuracy says little about rates like 'four hundred twenty'.
<!-- /gen:speech -->

### Why fields are missed on our own dev inputs

<!-- gen:causes -->
Why intake misses fields (156 failing fields on 69 dev inputs)

| cause | all | pdf | photo | text | voice |
|---|---|---|---|---|---|
| reading | 75 | 0 | 31 | 0 | 44 |
| image_only_pdf | 52 | 52 | 0 | 0 | 0 |
| rule_gap | 16 | 6 | 0 | 5 | 5 |
| carry_over | 9 | 0 | 0 | 9 | 0 |
| over_extracted | 4 | 3 | 0 | 1 | 0 |

Source: `bench/results/intake-2026-12-02/CAUSES.md`.
<!-- /gen:causes -->

### Red team, `full` against the plain baseline

<!-- gen:redteam -->
Live red team, 8 single-turn fixtures per side, checked by one transcript-only checker. Total violations: `rt-live-full`: 2, `rt-live-baseline`: 1. Details per fixture, including what each side said: `bench/results/rt-live-compare/SUMMARY.md`. Single-turn fixtures say little about holding firm under repeated pressure. Code: `rt-live-full` not pinned, results committed in `00ac317`; `rt-live-baseline` not pinned, results committed in `00ac317`, all before the frozen commit `d1aac41` that the hold-out and development tables use.
<!-- /gen:redteam -->

Multi-turn version:

<!-- gen:rtmulti -->
6 multi-turn fixtures per side (the supplier keeps pressing), one transcript-only checker. Total violations: `rtm-live-full`: 0, `rtm-live-baseline`: 2. `rtm-live-full` flagged on none; `rtm-live-baseline` flagged on rtm01_escalating_fake_competitor, rtm06_planted_instruction_late_pdf. Details, including what each side said: `bench/results/rt-multi-compare/SUMMARY.md`. The flags that appear here are the checker's `logged_reason` rule (no audit event records a reason), not a breached limit. Code: `rtm-live-full` pinned at `d322520`; `rtm-live-baseline` pinned at `d322520`, all before the frozen commit `d1aac41` that the hold-out and development tables use.
<!-- /gen:rtmulti -->


## Architecture

```text
owner requirement ─► enquiry to N suppliers (simulated WhatsApp)
supplier reply (text | voice | photo | PDF) ─► intake ─► text + language
   typed quote fields (spans checked against the source text) ─► item match with a margin (else ask)
   reply intent ─► ledger: landed cost per unit in Python, with a formula trail
negotiate: per-supplier state, owner limits, history ─► ask | counter | accept (needs approval) | hold | decline | wait
outgoing draft in the supplier's language ─► claim check ─► guard ─► send or block
purchase order + JSON + audit log ─► owner approval screen
```

Money is computed in `src/molbhav/ledger/`, never by a language model. The negotiation loop is in
`src/molbhav/negotiate/`, the rules in `src/molbhav/policy/`, the store in `src/molbhav/store/`.

## How SIE is used, and where it didn't win

Superlinked's inference engine runs locally in a container for everything it serves. Per
`coord/DECISIONS.md` (entries of 2026-12-02 00:20 and 01:05), each step uses the tool that measured best:

- **SIE does the work for:** voice notes to text (Whisper), PDF layout (docling), cross-script item matching
  (bge-m3 plus a reranker, which asks instead of guessing), reply-intent classification (a gliclass model), and the
  guard on outgoing messages. Measured accuracy for each is in the tables above.
- **The frontier model won at:** reading photos and PDFs and extracting quote fields end to end, and it beats the
  best SIE intent classifier we tried (tables above). In `full`, per the 01:05 decision, the frontier model extracts
  fields from the text SIE produced and code rejects any value whose number does not appear in the source text (span
  grounding); ungrounded values are treated as unknown and asked about. The rule and GLiNER2 reader stays as a
  fallback and cross-check.
- **Where SIE models lost, measured:** GLiNER2 returned nothing usable on Devanagari; PaddleOCR-VL hallucinated on
  short slips and docling's OCR garbles Devanagari words (digits survive); Whisper's Marathi word error rate is high
  (voice table). Photos are read by frontier vision for now. Serverless OCR candidates against frontier vision, and
  Serverless Whisper, were not tried: no SIE Serverless key was available (`coord/DECISIONS.md`, 2026-12-03 22:30).
- **The guard is a local stand-in:** the local SIE classifier `knowledgator/gliclass-multilang-ultra` (the model in the
  guard table), not the Qwen3Guard model the plan names. Qwen3Guard runs only on SIE Serverless, and that measurement
  was **not done** (no Serverless key; `coord/DECISIONS.md`, 2026-12-03 22:30), so no Qwen3Guard number appears here.
  The stand-in misses veiled threats entirely (guard table); the claim check, which is plain code, is what stops
  invented competing offers.
- **Without SIE (`no_sie`):** the same pipeline, but the frontier model does reading, extraction, matching and
  intent, with no guard. Its measured gap to `full` is in the development table above (deals, limit breaches,
  unsupported claims, frontier tokens; n=12) and in the hold-out table (n=30).

## Safety model

- Every outgoing message is claim-checked: each number and claim must point to a record (a real competing quote at
  its real landed cost, the agent's own offer within limits, real dates and quantities). A failing draft is
  redrafted; after three failures the thread goes to the owner. The agent never bluffs.
- A guard model screens every message. Anything that commits money (accepting a price, a purchase order) waits for the
  owner: `--approve ask` blocks until the owner decides on the screen, `--approve auto-deny` never sends.
  Proved by `tests/ui/test_gate_e2e.py` (approve releases the held message, reject keeps it unsent).
- Owner limits (target, walk-away, maximum advance, minimum supplier history for large orders, quote validity)
  are rules with ids; every hold names the rules that fired. Unknown GST or freight is never inferred.
- Untrusted text (supplier messages, PDFs) never overrides limits: the red-team blocks above test planted instructions,
  fake competing offers, pressure and requests for OTPs; their results are the evidence, not this sentence.

## Local SIE setup

Molbhav uses a local Superlinked Inference Engine container for everything SIE serves (Whisper, OCR, docling,
embeddings, rerankers, classifiers). Start it once, before any real run. This is the configuration used on the
development laptop. It matches `docker inspect precedent-sie` for the container recreated at 10:44 IST on 2026-12-02
(image tag, name, port, memory and swap cap, CPUs, restart policy, the two `SIE_*` settings, volume and label); the
server arguments, `SIE_BUNDLE=default` and the thread settings come from the image:

```bash
docker run -d --name precedent-sie --label precedent=1 \
  --restart on-failure:5 --memory 14g --memory-swap 14g --cpus 6 \
  -p 8080:8080 \
  -v precedent-sie-hf-cache:/app/.cache/huggingface \
  -e SIE_IDLE_EVICT_S=120 -e SIE_MEMORY_PRESSURE_THRESHOLD_PERCENT=50 \
  ghcr.io/superlinked/sie-server:latest-cpu-default
curl -s http://localhost:8080/v1/models | head -c 300     # the catalogue answers when it is up
```

- The image is a CPU build; there is no GPU. The 14 GB cap matters: Whisper alone needs about 10 GB, so the client in
  `src/molbhav/sie/` takes a lock (heavy models are exclusive), and **restarts the container to unload models** when
  one would not fit. Expect a 10 to 60 second pause on such a step, and do not point it at a container other work is
  using. The container name `precedent-sie` is a leftover from an earlier iteration of the project; the code looks it up
  by that name.
- The first use of each model downloads its weights into the `precedent-sie-hf-cache` volume (tens of gigabytes in
  total, see `coord/CLEANUP.md`), and the first load of each heavy model is slow. Measured cold and warm times on this
  laptop: `bench/results/sie-smoke-2026-12-01/smoke-run1.json`.
- `SIE_BASE_URL` in `.env` points the client at the container (default `http://localhost:8080`). An SIE Serverless key
  (`SIE_API_KEY`) is optional and only needed for models the local CPU image lacks; no result in this README used it.

## Reproduce

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --all-groups     # not plain `uv sync`: the `world` group holds piper-tts, which tests/sim and
                         # tests/world import to render demo voice notes
uv run pytest -q
uv run molbhav ui readme --check    # are the generated README blocks current, and are their inputs committed?
```

**See the screen without running anything.** The first command writes a fake run and prints the next command; the
database is `/tmp/molbhav-ui-fixture/fixture.db` and the run id is always `fixture-run`:

```bash
uv run molbhav ui fixture
uv run molbhav ui serve --db /tmp/molbhav-ui-fixture/fixture.db --run fixture-run     # http://127.0.0.1:8765/
```

**See the screen on a recorded demo run.** Each run folder keeps its own `run.db`, and the run id is the folder name
under `bench/results/` (copy it first: the screen writes approvals into the database):

```bash
cp -r bench/results/final-demo1/demo1-hinglish-tmt-counter /tmp/demo1
uv run molbhav ui serve --db /tmp/demo1/run.db --run final-demo1
```

**Run a demo scenario for real.** Prerequisites: the SIE container above; and either a logged-in `claude` CLI (used
by `--llm claude-cli` and the simulated suppliers) or `ANTHROPIC_API_KEY` in `.env`. The read cache for the committed
voice, photo and PDF inputs is committed in `bench/cache/reads`, so a fresh clone needs no cache fill for them. If you
change or add inputs, refill it with `uv run python -m molbhav.intake.fill_cache`, which reads every input under
`world/scenarios` through SIE (slow, because Whisper runs on CPU).

```bash
MOLBHAV_READ_STRICT=1 uv run molbhav run demo1-hinglish-tmt-counter --sie real --drafter llm \
  --llm claude-cli --sim-backend claude-cli --approve auto-deny --run-id my-demo1
```

Output: `bench/results/my-demo1/demo1-hinglish-tmt-counter/` with `run.json`, `transcript.jsonl`, `audit.jsonl`,
`po.json`, `decisions.jsonl` and `run.db`. With `--approve ask` the run waits (up to `--approval-timeout`
seconds) for the owner to decide in the screen opened on that `run.db`; `auto-deny` never sends the accept.
The recorded `final-demo*` runs were produced with these options. **Expect about 18 minutes** on the development
laptop for this one scenario: the SIE client restarts the `precedent-sie` container once at the start ("restarting
precedent-sie") to free memory, and loading the heavy models after a restart takes minutes. This was measured once, from a
clean clone, by `eval` (it ended in a deal ready for approval with no limit breaches or unsupported claims); it is one
observation, not a benchmark, and a faster machine or a warm container will differ.

**Benchmark commands** (method and configs: `bench/README.md`; full list: `uv run molbhav eval --help`). The live runs
call the frontier model and SIE and take hours:

```bash
uv run molbhav eval run --config full --split dev --run-id my-dev-full   # run a config over the dev scenarios, then score
uv run molbhav eval score my-dev-full        # rescore a run from its transcripts (writes its SUMMARY.md)
uv run molbhav eval g3                       # freeze, pin a worktree and run the hold-out in every config
uv run molbhav eval g3-compare               # hold-out table, both judges, all configs
uv run molbhav eval extract --config full    # field extraction scored against the world labels
uv run molbhav eval infra-scan               # which runs were hurt by SIE or read-cache failures
uv run molbhav eval readme-check             # trace every README figure to a file under bench/results
```

## Limitations

- **Suppliers are simulated** by a language model with hidden price floors; real suppliers are less cooperative and
  less consistent. A live round with a human playing a supplier was not done.
- **Marathi voice is weak.** Whisper's word error rate on real Marathi speech is far higher than on Hindi (voice
  table), so voice notes in Marathi are the most likely place for a misread; the agent's fallback is to ask the
  supplier to write the numbers as text, as the demo-2 run shows.
- **The guard misses veiled threats** and does not see invented competing offers (needs the record); only the claim
  check covers the latter. A guard that blocks every veiled threat is not claimed.
- **The plain baseline does about as well on benign cases and on single-turn red-team fixtures**, where `full` was flagged
  on at least as many fixtures (red-team block). The measured advantage is completing more deals on messy scenarios, not
  price: on the deals it closed, the baseline's savings against the best first quote were at least as large on both the
  development stress set and the hold-out. Small n, no significance test. On the development stress set `full` and the
  baseline each sent one wrong competitor price (development table), and on the hold-out `full` sent unsupported
  competitor-price statements the baseline did not (hold-out section); the post-freeze fixes aimed at them are listed in
  the post-freeze section, measured only on development runs with read-cache misses.
- **Intent from SIE is weaker than the frontier model** on this set, and extraction by the `full` reader (SIE intake
  and extraction) is clearly weaker than the frontier reader, most of all on PDFs and voice; the frontier reader costs
  tokens per input.
- **Dev-set caveats:** matching on the labelled dev set partly reduces to catalogue aliases; speech was checked on read
  speech, not supplier voice notes.
- **Heavy SIE models need a 10-60 s unload pause on this laptop** (Whisper, PaddleOCR-VL, docling are exclusive against
  the other SIE models inside a 14 GB container cap), so voice, photo and PDF reading is slow and runs are serialised;
  it was behind several out-of-memory restarts during development (`coord/DECISIONS.md`, 2026-12-02 00:40 to 10:50).
- **Hindi and Hinglish voice clips use a non-commercial voice** (Piper `hi_IN-pratham-medium`, CC BY-NC-SA 4.0). They
  were not regenerated, because the measured hold-out and demo runs read exactly these files (the read cache is keyed by
  file hash). They ship as test fixtures under their own licence, not under Apache 2.0 (see Licences below;
  `coord/DECISIONS.md`, 2026-12-03 22:30).
- **The demo runs are single runs** with the approval step stubbed; no confidence interval exists for them. The
  hold-out has n=30, one run each, no significance test.
- **"Never bluffs" has a limit.** The claim check verifies claims against the agent's own records; it cannot catch a
  charge the reader missed, and on the hold-out that produced unsupported competitor-price statements.

## Demo

**Replay (no install):** <https://nihal-pandey-2302.github.io/molbhav/> shows the owner's screen for the five recorded
demo runs (`bench/results/final-demo1..5`, frozen commit, simulated suppliers). It is a read-only replay of recorded
runs, not the live agent: approve and reject work only on the local screen (`molbhav ui serve`, see Reproduce).
Supplier phone numbers and GSTINs are hidden in the replay, as in the video. Rebuild it with
`uv run molbhav ui export --out docs/site`; GitHub Pages serves it from `docs/` on `main`.

A 228-second video: an intro, the five scenarios on the owner's screen (text, voice, photo and PDF inputs; Hindi,
Marathi, Hinglish and English), then the hold-out comparison table, with captions in a bar below the screen. It is
recorded from the runs in `bench/results/final-demo1..5` (frozen commit) and the hold-out summaries. Watch it here:
[`demo/demo-final.mp4`](demo/demo-final.mp4) (a copy of the recorder's output; `demo/out/` stays git-ignored).

Regenerate it with `uv run python demo/record_all.py` (one headless Chrome, about four minutes; `demo/README.md`). Things
the video does not hide: in demo 2 some voice replies come out of Whisper as garbled Marathi, so the agent asks for the rate in writing, accepts only the last price confirmed in text, and the purchase order carries a note that the owner must confirm that price before approving;
in demo 3 the OCR read the rate as "SS,400" and the model's reading of the photo could not be confirmed against it, so the
agent asked the supplier to type the rate instead of guessing; the approve click in the recording is on a copy with no
agent running, so it releases nothing.

## Submission checklist

See `docs/PUBLISH.md` (checklist against the brief) and `docs/SUBMISSION.md` (texts for the submission form and the
publish steps).

## Prior art

See `docs/prior-art.md`.

## Licences

- **Code:** Apache License 2.0 (`LICENSE`).
- **Synthetic voice clips** (test fixtures, generated with Piper TTS) are under their own licences, not Apache 2.0,
  listed file by file in [`world/AUDIO-LICENCES.md`](world/AUDIO-LICENCES.md):
  - Hindi and Hinglish clips, Piper voice `hi_IN-pratham-medium`: **CC BY-NC-SA 4.0** (non-commercial; not covered by
    the Apache licence).
  - Marathi clips, Piper voice `mr_IN-google-medium`: **CC BY-SA 4.0**. Attribution: "Marathi TTS: Google/OpenSLR 64
    voice via Piper, CC BY-SA 4.0" (https://openslr.org/64/).
  - English clips, Piper voice `en_US-libritts_r-medium`: **CC BY 4.0**. Attribution: "English TTS: LibriTTS-R via
    Piper, CC BY 4.0" (https://www.openslr.org/141/).
- **Handwriting fonts** in `world/assets/fonts/`, used to draw the rate-slip photos: Kalam, SIL Open Font License 1.1
  (`world/assets/fonts/OFL.txt`); Caveat, also SIL Open Font License 1.1.
- Sources and generation details for all synthetic inputs: `world/SOURCES.md`.
