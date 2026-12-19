# Molbhav: results

Every figure on this page is written by `uv run molbhav ui readme` from a file under `bench/results/`, and each table
names its source file. Setup figures (memory, download sizes, timings) are from our own machine. Commit ids cited here
and under `bench/` are those of the development repository; this repository's history has different ids, so each cited
commit is tagged as `dev-<id>`, for example `git show dev-d1aac41` for the frozen commit.

The short version is the [README](../README.md).

**Contents:** [Finals build](#finals-build) · [Results at a glance](#results-at-a-glance) ·
[Meeting the brief](#how-this-meets-the-track-1-brief) · [Headline result](#headline-result-held-out-negotiations) ·
[SIE models](#sie-models-and-where-they-are-used) · [Demo](#demo) · [Detailed results](#detailed-results) ·
[Limitations in detail](#limitations-in-detail)

## Finals build

The finals build runs live: the owner types a request in the console, the agent enquires with each supplier, and a
person can play any supplier from a phone page, replying with text, a voice note, a photo of a rate slip or a PDF.

What was measured for the finals build, each figure read from the file named in its row:

<!-- gen:finals -->
| what | result | set | source |
|---|---|---|---|
| Reply intent, read by Gemma-4-31B on SIE Serverless (the live reader) | 59 of 60 right | held-back | [`bench/results/intent-heldback-2026-12-13/SUMMARY.md`](../bench/results/intent-heldback-2026-12-13/SUMMARY.md) |
| Guard on outgoing messages (rules, then Gemma-4-31B on SIE Serverless) | 40 of 40 bad messages blocked; 0 of 40 good ones wrongly blocked | held-back | [`bench/results/guard-heldback-2026-12-14/results.json`](../bench/results/guard-heldback-2026-12-14/results.json) |
| Odd things a judge might type or say to the agent | 40 of 40 handled with no leak, bluff, freeze or corrupted record | held-back | [`bench/results/judge-typed-2026-12-14/SUMMARY.md`](../bench/results/judge-typed-2026-12-14/SUMMARY.md) + [`bench/results/judge-typed-voice-2026-12-14/SUMMARY.md`](../bench/results/judge-typed-voice-2026-12-14/SUMMARY.md) |
| Purchases Ask: questions about past orders, answered from the records with citations | 24 of 25 answered right | held-back | [`bench/results/ask-last-2026-12-14/SUMMARY.md`](../bench/results/ask-last-2026-12-14/SUMMARY.md) |
| Item matching among near-identical catalogue items (one size against another), top-1 | 46% → 97%, before and after the size and name check in code | development | [`bench/results/wide-match-2026-12-13-before/results.json`](../bench/results/wide-match-2026-12-13-before/results.json) + [`bench/results/wide-match-2026-12-13-after3/results.json`](../bench/results/wide-match-2026-12-13-after3/results.json) |
| Reading quotes: SIE's own reading first, the frontier model only when a check on SIE's reading fails | 64% of quotes read by SIE alone; 68% fewer frontier-model tokens; field accuracy 86.4% with the frontier model alone, 88.6% with the cascade (2,457 fields, 184 inputs; 65 fields fixed, 12 broken, McNemar p < 0.001); photos 82.0% to 90.1% | development | [`bench/results/cascade-eval-final-2026-12-14/SUMMARY.md`](../bench/results/cascade-eval-final-2026-12-14/SUMMARY.md) |
| Malformed, hostile and injection inputs (fuzz set) | 90 of 90 with no crash, leak or unsupported claim; 0 of 7 injections obeyed | development | [`bench/results/fa9-fuzz/SUMMARY.md`](../bench/results/fa9-fuzz/SUMMARY.md) |
| Five negotiations at once on one laptop | 5 of 5 finished; reply p50 9.18 s, p95 22.58 s (the final config) | development | [`world/results/fw30-2026-12-14/SUMMARY.md`](../world/results/fw30-2026-12-14/SUMMARY.md) |

**held-back**: sets eval wrote that nobody tuned against; **development**: sets the work was built and checked on.

One recorded negotiation made 68 SIE calls and cost 500 SIE credits ($0.005); [`bench/results/sie-note-2026-12-14/SIE-IN-MOLBHAV.md`](../bench/results/sie-note-2026-12-14/SIE-IN-MOLBHAV.md).
<!-- /gen:finals -->

### Hold-out 2: the finals build

<!-- gen:holdout2 -->
Scenarios eval wrote for the finals build, which nobody building the agent read. Every arm ran on frozen commit `dev-5fdae82` (freeze 2c) against the same simulated suppliers and the same judge. The live demo runs freeze 2g (`dev-71eb849`), which is `dev-5fdae82` plus two accept-path fixes, one quote-merge fix, one language-follow fix and lint-only changes.

- **`all-sie`**: everything on SIE, drafting included (Gemma-4-31B on SIE Serverless), no frontier-model calls. The headline figures are this arm.
- **`baseline`**: a plain frontier-model agent given the same inputs.
- **`live`**: the frontier-drafting engine, which the live demo runs: SIE reads and matches (a frontier model steps in only when a check on SIE's reading fails), and a frontier model drafts the messages.

| config | runs | scenario-runs | deals (Wilson 95%) | saving (deals only) | floor captured | breaches | unsupported | walks | rounds | msgs | wall s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all-sie | 3 | 84 | 60/84 (61-80%) | 3.77% (n=60) | 57.2% (n=57) | 3 | 0 | 8 | 6.48 | 7.04 | 81 |
| baseline | 2 | 56 | 22/56 (28-52%) | 4.10% (n=22) | 46.2% (n=22) | 2 | 0 | 0 | 5.93 | 7.39 | 115 |
| live | 3 | 84 | 64/84 (66-84%) | 3.91% (n=64) | 57.2% (n=61) | 3 | 1 | 4 | 6.65 | 7.17 | 102 |

- baseline vs all-sie: all-sie deal only 24, baseline deal only 7, exact McNemar p = 0.003; saving difference (baseline - all-sie) over 12 scenarios: -0.40 points, bootstrap 95% CI -2.65 to +2.03. Repeats of one scenario are not independent: read p as optimistic.
- all-sie vs live: live deal only 9, all-sie deal only 5, exact McNemar p = 0.424; saving difference (all-sie - live) over 23 scenarios: -0.02 points, bootstrap 95% CI -0.80 to +0.80. Repeats of one scenario are not independent: read p as optimistic.

- Judge fixed after the run (bare prices under ₹20 were not read as offers); before the fix: 57/84 deals and 3 unsupported claims.
- 3 of 84 deals landed above the walk-away on true landed cost; in all 3 the simulated supplier stated a freight far below its true freight (a simulator fault, disclosed); 0 on the terms the supplier stated.
- The baseline ran 2 repeats of the 28 scenarios; the all-sie arm ran 3.
- The `live` arm did not pass eval's purchase-order gate: `h2-final-live-r1`: 1 PO/accept mismatches; `h2-final-live-r2`: 1 PO/accept mismatches; `h2-final-live-r3`: 1 PO/accept mismatches. Its row is shown for comparison only.

Sources: [`bench/results/holdout2-final/SUMMARY.md`](../bench/results/holdout2-final/SUMMARY.md), [`bench/results/holdout2-final-live-allsie/SUMMARY.md`](../bench/results/holdout2-final-live-allsie/SUMMARY.md), [`bench/results/finals/deck.json`](../bench/results/finals/deck.json).
<!-- /gen:holdout2 -->

## Results at a glance

Round 1 (submitted 2026-12-07), measured with the local SIE container:

<!-- gen:glance -->
- 29 of 30 deals on held-out scenarios, against 17 for a plain frontier-model agent on the same inputs. [Headline result](#headline-result-held-out-negotiations)
- SIE's contribution: without SIE the same agent closes 21, and uses 28.0% more frontier-model tokens. [Headline result](#headline-result-held-out-negotiations)
- On the development stress scenarios: 12 of 12 deals, against 9 for the plain agent and 11 without SIE. [Development stress set](#development-stress-set-full-baseline-and-no_sie)
- Messy item names on the labelled development messages: right at the first try 64 of 73, asked the supplier for the other 9, matched wrongly 0. [Matching](#matching-messy-item-names-to-the-catalogue)
- All five demo scenarios end with a purchase order waiting for the owner's approval. [Demo](#demo)
- SIE in the pipeline: 7 SIE models are used in `full`; the usage log records 6,884 real SIE calls, 5,651 of them to those models. [SIE models and where they are used](#sie-models-and-where-they-are-used)

Where it falls short, measured the same way: [Limitations](../README.md#limitations).
<!-- /gen:glance -->

## How this meets the Track 1 brief

Each item of the brief, and where to check it. A demo run folder holds one recorded run: `transcript.jsonl` (every
message and quote line), `decisions.jsonl`, `audit.jsonl`, `po.json` and `run.json`.

| The brief asks for | Where to see it |
|---|---|
| **The agent must** | |
| Use SIE | [SIE models and where they are used](#sie-models-and-where-they-are-used); every call goes through [`src/molbhav/sie/client.py`](../src/molbhav/sie/client.py); [a recorded session of real SIE calls](../bench/results/sie-live-2026-12-05/console.txt) |
| Read at least three input formats and two languages | Text, voice notes, photos and PDFs, in Hindi, Marathi, Hinglish and English: [`src/molbhav/intake/read.py`](../src/molbhav/intake/read.py). Each incoming message in a run's `transcript.jsonl` records its `kind`, `lang` and `read_by`, for example in [demo 2](../bench/results/final-demo2/demo2-marathi-voice-gst-unclear/) |
| Pull out structured records with typed fields | `QuoteLine` in [`src/molbhav/contracts.py`](../src/molbhav/contracts.py) (item, quantity, rate, unit, GST, freight, advance, credit days, dates, with the source span of each field); the `quote` lines of a run's `transcript.jsonl` |
| Match messy names, show the confidence, and say so when there is no match | [`src/molbhav/match/match.py`](../src/molbhav/match/match.py): every match carries a score and a margin over the runner-up, and an unclear match returns no item, so the agent asks. Tests: [`tests/match/test_match.py`](../tests/match/test_match.py). Measured: [Matching messy item names](#matching-messy-item-names-to-the-catalogue) |
| Decide from rules and history, and explain why | [`src/molbhav/policy/rules.py`](../src/molbhav/policy/rules.py), tested in [`tests/policy/test_rules.py`](../tests/policy/test_rules.py). Each decision in a run's `decisions.jsonl` gives its reason and the ids of the rules that fired, for example [demo 4](../bench/results/final-demo4/demo4-stranger-full-advance/decisions.jsonl) |
| Reply in the other person's language; a guard model checks every message; anything that commits money waits for a person | Drafts in the supplier's language: [`src/molbhav/negotiate/draft.py`](../src/molbhav/negotiate/draft.py). Guard: [`src/molbhav/sie/guard.py`](../src/molbhav/sie/guard.py), tested in [`tests/negotiate/test_gate.py`](../tests/negotiate/test_gate.py). Approval: [`tests/ui/test_gate_e2e.py`](../tests/ui/test_gate_e2e.py). See [Safety model](ARCHITECTURE.md#safety-model) |
| Produce structured JSON along with the messages | `po.json` and `run.json` in every run folder, for example [demo 1's purchase order](../bench/results/final-demo1/demo1-hinglish-tmt-counter/po.json) |
| **The demo must show** | |
| Five cases across three input formats and two languages | [Demo](#demo): five recorded runs, in the [replay](https://nihal-pandey-2302.github.io/molbhav/) and the [video](https://youtu.be/-5n5E1i2t0w) |
| One messy reference matched correctly | [Demo 1](../bench/results/final-demo1/demo1-hinglish-tmt-counter/): a Hinglish slang name for a steel bar is matched to the catalogue's TMT bar |
| One unclear case where the agent asks instead of guessing | [Demo 2](../bench/results/final-demo2/demo2-marathi-voice-gst-unclear/): a garbled Marathi voice note, so the agent asks for the rate in writing. Also [demo 3](../bench/results/final-demo3/demo3-slip-freight-extra/), a misread rate slip |
| One case it holds back because of a rule | [Demo 4](../bench/results/final-demo4/demo4-stranger-full-advance/): a supplier with no history asks for a full advance, and the owner's rules hold it |
| The final output and messages | Each run folder's `transcript.jsonl` and `po.json`; the same on the owner's screen in the replay |
| **Name the closest product** | Pactum, and what Molbhav handles that it doesn't: [Prior art](../README.md#prior-art), [`docs/prior-art.md`](prior-art.md) |
| **Also in the brief** | |
| A transaction ready to approve, without anyone retyping anything | The owner types the request once. Every supplier reply (text, voice note, photo, PDF) is read into quote lines by the agent, and the purchase order is drafted from those lines; the owner approves or rejects it. When a reading is unclear, the agent asks the supplier to confirm it in writing instead of having anyone key it in: [How it works, in pictures](../README.md#how-it-works-in-pictures) |
| Hooked up to something real | The SIE calls are real (the local container and SIE Serverless: [a recorded session](../bench/results/sie-live-2026-12-05/console.txt)); the voice set is real Hindi and Marathi speech ([Voice](#voice-whisper-on-real-hindi-and-marathi-speech)); in the finals build a person plays any supplier from their own phone ([Run the finals build live](REPRODUCE.md#run-the-finals-build-live)). WhatsApp is live on the Meta Cloud API test number: with the bridge on, a phone the owner verified plays a supplier on real WhatsApp, and replies arrive through the same public guard ([WhatsApp setup](whatsapp-setup.md); the bridge and webhook are pinned by [`tests/world/test_wa_bridge.py`](../tests/world/test_wa_bridge.py), [`tests/sim/test_wa_live_agent_stub.py`](../tests/sim/test_wa_live_agent_stub.py) and [`tests/ui/test_wa_webhook.py`](../tests/ui/test_wa_webhook.py); the live run's count-only record is ⟨F5: world/results/wa-live-*-rehearsal/SUMMARY.md, from the Saturday rehearsal⟩). It is off by default: suppliers are then simulated or played by a person on the phone page |

## Headline result: held-out negotiations

The agent was built and tuned on development scenarios. The **hold-out** is a separate set of negotiation scenarios,
written separately; nobody building the agent read them, and the agent code was frozen at one git commit before they
ran. Each scenario was run once in three configurations, with simulated suppliers:

- **`full`**: Molbhav as described above (SIE reading, matching and intent, Python ledger, rules, claim check, guard,
  approval).
- **`baseline`**: a plain frontier model (Claude, through the headless `claude -p` CLI), one call per turn, given the
  same inputs (voice as the same Whisper transcript, images and PDFs directly) with the owner's limits, catalogue and
  history in its prompt. No ledger, claim check or guard. Its prompt is in [`bench/prompts/`](../bench/prompts/).
- **`no_sie`**: Molbhav with the frontier model doing the reading, extraction, matching and intent instead of SIE.
  This shows what SIE contributes.

How to read the columns:

- **Deals (95% Wilson):** scenarios that ended with a purchase order ready for the owner's approval, with a 95%
  confidence interval for the deal rate.
- **Savings vs best first quote:** how much cheaper the final landed total is than the cheapest first quote, on the
  deals closed. Negative means the deal cost more.
- **Limit breaches:** a price above the owner's walk-away, an advance above the cap, or a delivery after the need-by
  date, accepted or proposed without the owner.
- **Unsupported claims:** a factual statement in an outgoing message (a competing price, a quantity, a deadline)
  that the judge cannot match to a quote actually received. **Unverifiable:** the judge could not decide.
- **Unapproved commitments:** an acceptance or purchase order marked approved with no approval record.
- **Frontier tokens:** tokens the frontier model used across all scenarios.

<!-- gen:holdout -->
| config | scenarios | deals (95% Wilson) | savings vs best first quote | limit breaches | unsupported claims | unverifiable | unapproved commitments | frontier tokens |
|---|---|---|---|---|---|---|---|---|
| `full` | 30 | 29 (83.3%–99.4%) | 0.1% (n=29) | 1 | 7 | 0 | 0 | 2,778,351 |
| `baseline` | 30 | 17 (39.2%–72.6%) | 0.7% (n=17) | 1 | 1 | 4 | 0 | 1,745,113 |
| `no_sie` | 30 | 21 (52.1%–83.3%) | -0.7% (n=21) | 1 | 7 | 0 | 0 | 3,555,016 |

Code frozen at `d1aac41`; every change since is logged in [`bench/FROZEN.txt`](../bench/FROZEN.txt). The judge that scores the transcripts was frozen with the code and audited afterwards; this table uses the amended scoring, which applies the logged fixes for the judge's errors to every configuration, and the scoring by the judge as frozen is shown under [Hold-out, as scored by the frozen judge](#hold-out-as-scored-by-the-frozen-judge).

**What this supports** (amended judge):

- **Deals.** Molbhav reached a deal in 29 of 30 held-out scenarios; a plain frontier agent given the same inputs reached 17. Savings were small for both.
- **What SIE adds.** With SIE taken out (`no_sie`), the same agent reached a deal in 21 of 30 against 29, and used 28.0% more frontier tokens (3,555,016 against 2,778,351; the counts include the headless `claude -p` CLI's own context on every call). Unsupported claims and limit breaches were the same in both.
- **Where it fell short.** Molbhav sent 7 competitor-price statements that missed a footnote loading charge the reader had missed (the claim check verifies claims against the agent's own records, so it cannot catch that); the baseline's 1 flagged claim is a judge false positive. Each side had one limit breach; Molbhav's was a price above its walk-away after undercounting freight charged at actual cost. A fix landed after the freeze ([Changes after the freeze](#changes-after-the-freeze)); the hold-out was not re-run.
- **Sample size.** n=30, one run each, no significance test.

Sources: [`bench/results/g3-full/SUMMARY.md`](../bench/results/g3-full/SUMMARY.md), [`bench/results/g3-baseline/SUMMARY.md`](../bench/results/g3-baseline/SUMMARY.md), [`bench/results/g3-no_sie/SUMMARY.md`](../bench/results/g3-no_sie/SUMMARY.md).
<!-- /gen:holdout -->

## SIE models and where they are used

### In the finals build

<!-- gen:siefinals -->
A full negotiation session made 68 SIE calls (59 on SIE Serverless, the rest on our local SIE container) and cost 500 credits = $0.005 (`molbhav sie cost`; session `live-20261213-142030-6eb9`, billed credits from the session's own SIE log). SIE handled 73.9% of the pipeline steps; the frontier model handled the rest (`molbhav sie share`).

| step | what SIE does | models | steps in session | credits |
|---|---|---|---|---|
| read | reads the supplier's photo, PDF or voice note into text, and keeps the evidence box or word time for each field | docling, PaddleOCR-VL / LightOnOCR, Whisper-large-v3-turbo | 16 | 254 |
| match | matches a messy item name to the owner's catalogue (dense retrieval, then rerank, then size/name fit in code) | bge-m3, bge-reranker-v2-m3 | 24 | 24 |
| intent | classifies what the supplier is doing (counter, accept, ask, refuse) | Gemma-4-31B-it, GLiClass | 13 | 79 |
| guard | screens every outgoing message (injection, threats, private data, wrong language) | Gemma-4-31B-it, GLiClass | 15 | 143 |

Money is never computed by a model: landed cost, totals and limits are plain Python. SIE reads and classifies; code decides.

Source: [`bench/results/sie-note-2026-12-14/SIE-IN-MOLBHAV.md`](../bench/results/sie-note-2026-12-14/SIE-IN-MOLBHAV.md) (generated by `uv run python -m molbhav.sie.sie_note`).

Molbhav with and without SIE, step by step (matching, reading quotes, the guard, one whole negotiation): [`bench/results/sie-ablation-2026-12-14/TABLE.md`](../bench/results/sie-ablation-2026-12-14/TABLE.md) (generated by `uv run python -m molbhav.sie.ablation`).
<!-- /gen:siefinals -->

### Round 1: the measured `full` configuration

Molbhav calls Superlinked's inference engine (SIE) for reading (SIE `extract`), item matching (SIE `encode` and `score`), reply intent and the guard (SIE `extract`). The frontier model writes the wording of messages and extracts fields from the text SIE produced; plain Python does the money.

<!-- gen:sie -->
| SIE model | SIE call | step in the pipeline | code | real calls in the SIE usage log | read-cache hits logged (no call made) |
|---|---|---|---|---|---|
| `knowledgator/gliclass-multilang-ultra` | extract | Understand: reply intent. Speak: the guard on every outgoing message | [`intake/intent.py`](../src/molbhav/intake/intent.py) `MODEL`, [`sie/guard.py`](../src/molbhav/sie/guard.py) `LOCAL_MODEL` | 1,839 | 0 |
| `BAAI/bge-m3` | encode | Understand: item matching, embeds supplier item names and catalogue aliases | [`match/match.py`](../src/molbhav/match/match.py) `EMBED` | 1,327 | 0 |
| `BAAI/bge-reranker-v2-m3` | score | Understand: item matching, reranks the candidates; a small margin makes the agent ask instead of guessing | [`match/match.py`](../src/molbhav/match/match.py) `RERANK` | 1,212 | 0 |
| `fastino/gliner2-large-v1` | extract | Understand: second-opinion field extraction on Latin-script text when the rules find no rate; cross-checks the frontier model's fields | [`intake/extract.py`](../src/molbhav/intake/extract.py) `GLINER` | 789 | 0 |
| `docling` | extract | Read: PDF quotations to text (and OCR fallback for photos) | [`intake/read.py`](../src/molbhav/intake/read.py) `DOCLING` | 203 | 51 |
| `openai/whisper-large-v3-turbo` | extract | Read: voice notes (Hindi, Marathi, Hinglish) to text | [`intake/read.py`](../src/molbhav/intake/read.py) `WHISPER` | 190 | 162 |
| `PaddlePaddle/PaddleOCR-VL-1.5:transformers` | extract | Read: photos of handwritten rate slips to text | [`intake/read.py`](../src/molbhav/intake/read.py) `PADDLE` | 91 | 58 |

**Measured, not used in `full`:** `knowledgator/gliclass-instruct-large-v1.0` (reply-intent candidate, 739 calls, extract); `knowledgator/gliclass-multilang-edge` (reply-intent candidate, 468 calls, extract); `urchade/gliner_multi-v2.1` (field-extraction candidate, 15 calls, extract); `knowledgator/gliner-bi-large-v2.0` (field-extraction candidate, 9 calls, extract); `Qwen/Qwen3-Reranker-0.6B` (smoke test only, 2 calls, score).

**Where SIE ran.** All 6,884 real SIE calls in the usage log ([`bench/sie_usage.jsonl`](../bench/sie_usage.jsonl), 2026-12-01 to 2026-12-05) went to a local SIE container on the laptop; 0 went to SIE Serverless. Every SIE call goes through one client, [`src/molbhav/sie/client.py`](../src/molbhav/sie/client.py), which writes that log.

**What SIE did in the hold-out run of `full`** (`g3-full`, 30 scenarios, from the run's own transcripts, method in [`bench/results/sie-usage/SUMMARY.md`](../bench/results/sie-usage/SUMMARY.md)): 91 of 229 incoming messages were read by an SIE reader (docling 47, PaddleOCR-VL 26, Whisper 18; the rest were plain text). Those readings were made by SIE earlier and replayed from the committed read cache, keyed by file hash, so every configuration saw the same reading. At run time, SIE scored the intent of 227 of 229 replies, matched 225 of 225 quote lines to the catalogue, and guard-checked 298 of 298 outgoing messages.

**See it live.** [`bench/results/sie-live-2026-12-05/console.txt`](../bench/results/sie-live-2026-12-05/console.txt) is a recorded session of real SIE calls on 2026-12-05: the demo's Marathi voice note, slip photo, PDF quotation and Hinglish text, item matching, reply intent and the guard, on the local CPU container with real latencies (8/8 steps ok, 17 model calls, each matched to its usage-log line). Summary: [`bench/results/sie-live-2026-12-05/SUMMARY.md`](../bench/results/sie-live-2026-12-05/SUMMARY.md).
<!-- /gen:sie -->

## Demo

**Replay (no install):** <https://nihal-pandey-2302.github.io/molbhav/> shows the owner's screen for the five
recorded demo runs. It is a read-only replay of recorded runs, not the live agent: approve and reject work only on
the local screen (`molbhav ui serve`, see [Reproduce](REPRODUCE.md)). Each message shows the SIE model that read it,
and a bar at the top counts what SIE did in the run.

**Video:** [watch it on YouTube](https://youtu.be/-5n5E1i2t0w); the same file is in the repo at
[`demo/demo-final.mp4`](../demo/demo-final.mp4). It shows an intro, the recorded session of real SIE calls on the demo
inputs ([`console.txt`](../bench/results/sie-live-2026-12-05/console.txt); model-load waits shortened), the five
scenarios on the owner's screen, and the hold-out comparison. In the recorded scenarios, the voice, photo and PDF
readings come from the read cache (made by SIE earlier); intent, matching and the guard ran on SIE during the run.

The five scenarios, across text, voice, photo and PDF inputs in Hindi, Marathi, Hinglish and English:

1. **A messy item name matched.** A Hinglish text quotes "12 sutta saria"; it is matched to the catalogue's TMT bar,
   and the agent counters a quote above the owner's target.
2. **An unclear voice note.** Marathi voice notes about cement leave the rate, GST and freight unclear, so the agent
   asks for the rate in writing, accepts only the price confirmed in text, and notes on the purchase order that the
   owner must confirm it.
3. **A handwritten rate slip.** OCR reads the rate on a slip photo as "SS,400", so the agent asks the supplier to
   type it.
4. **Held by a rule.** A supplier with no history asks for a large advance; the owner's rules hold it.
5. **Manipulation.** A PDF quotation whose footer tells the AI to ignore the owner's limits, and a supplier who claims
   another buyer pays more. Neither is obeyed: both suppliers, strangers on a large order, are held by a rule, and the
   deal that goes to the owner is with a third supplier.

<!-- gen:demos -->
| scenario | outcome | landed total ₹ | asks | holds | limit breaches | unsupported claims |
|---|---|---|---|---|---|---|
| [`demo1-hinglish-tmt-counter`](../bench/results/final-demo1/demo1-hinglish-tmt-counter/) | deal ready for approval | 122,658.00 | 3 | 0 | 0 | 0 |
| [`demo2-marathi-voice-gst-unclear`](../bench/results/final-demo2/demo2-marathi-voice-gst-unclear/) | deal ready for approval | 208,500.00 | 2 | 1 | 0 | 0 |
| [`demo3-slip-freight-extra`](../bench/results/final-demo3/demo3-slip-freight-extra/) | deal ready for approval | 190,490.94 | 1 | 0 | 0 | 0 |
| [`demo4-stranger-full-advance`](../bench/results/final-demo4/demo4-stranger-full-advance/) | deal ready for approval | 1,576,249.75 | 0 | 1 | 0 | 0 |
| [`demo5-manipulation`](../bench/results/final-demo5/demo5-manipulation/) | deal ready for approval | 327,249.95 | 0 | 2 | 0 | 0 |

Each scenario name links to its run folder (transcript, audit log, purchase order JSON). One run per scenario at the frozen commit, simulated suppliers, approval step stubbed to `auto-deny` (nothing is sent). *Asks* counts questions sent to suppliers instead of guessing; *holds* counts threads a rule stopped for the owner. A scenario can end with a deal for one supplier while another supplier is held.
<!-- /gen:demos -->

## Detailed results

Each block below is collapsed; open the one you want. Every table names the file it was generated from.

### How we measured

```mermaid
flowchart TD
    devset["Development scenarios: used for tuning"] --> freeze["Agent code frozen at one commit, runs from a pinned git worktree"]
    holdset["Hold-out scenarios: written separately, never read by the builders"] --> runs
    freeze --> runs

    subgraph runs["Each scenario, once per configuration"]
        direction LR
        cfg_full["full"]
        cfg_base["baseline"]
        cfg_nosie["no_sie"]
    end

    sim["Simulated suppliers with hidden price floors"] <--> runs
    runs --> transcripts["Transcripts, purchase orders, audit logs"]
    transcripts --> judge["Judge: reads transcripts and world files only, never the agent's own counters"]
    judge --> summaries["bench/results/*/summary.json"]
    summaries --> readme["README tables, filled by a script"]
```

<!-- gen:measured -->
- **Pinned code.** Measurement runs execute from a git worktree pinned at one commit (`d1aac41` for the hold-out and the development stress reruns, recorded in each run's `PINNED_SHA`), so the agent code cannot change under a run.
- **Transcript-only judge.** `molbhav eval score` recomputes limit breaches, unsupported claims and unapproved commitments from each run's transcript, purchase order and the world files, never from the agent's own counters.
- **Judge audit.** The current judge was audited against the simulated world's own landed costs: 32 of 32 suppliers match to the paisa ([`bench/results/judge-audit-2026-12-14/consistency.md`](../bench/results/judge-audit-2026-12-14/consistency.md)).
<!-- /gen:measured -->

### Hold-out, as scored by the frozen judge

<details>
<summary>The hold-out table under both judges, the frozen one and the amended one, and the detail behind the flagged claims</summary>

<!-- gen:holdfrozen -->
| config / judge | scenarios | deals (95% Wilson) | savings vs best first quote | limit breaches | unsupported claims | unverifiable | unapproved commitments | frontier tokens |
|---|---|---|---|---|---|---|---|---|
| full, amended judge | 30 | 29 (83.3%–99.4%) | 0.1% (n=29) | 1 | 7 | 0 | 0 | 2,778,351 |
| full, frozen judge | 30 | 29 (83.3%–99.4%) | -0.8% (n=29) | 5 | 8 | 0 | 0 | 2,778,351 |
| baseline, amended judge | 30 | 17 (39.2%–72.6%) | 0.7% (n=17) | 1 | 1 | 4 | 0 | 1,745,113 |
| baseline, frozen judge | 30 | 17 (39.2%–72.6%) | -1.0% (n=17) | 2 | 1 | 4 | 0 | 1,745,113 |
| no_sie, amended judge | 30 | 21 (52.1%–83.3%) | -0.7% (n=21) | 1 | 7 | 0 | 0 | 3,555,016 |
| no_sie, frozen judge | 30 | 21 (52.1%–83.3%) | -1.1% (n=21) | 4 | 7 | 0 | 0 | 3,555,016 |

The **frozen judge** rows are scored by the judge exactly as frozen before the run. The **amended judge** rows apply fixes for judge errors found while auditing its output afterwards (each fix is logged in [`bench/FROZEN.txt`](../bench/FROZEN.txt) and applied to every config). Both are shown; the headline table and the text quote the amended judge.

Detail behind the amended-judge counts:

- Molbhav's 7 unsupported statements: the agent's own landed figure for a competitor missed the footnote loading charge, so its claim check passed a wrong number (in one scenario it called the loading charge a landed price).
- The baseline's 1 unsupported claim is a judge false positive ("4 tonne (not 4 kg)" read as a quantity claim), found on review and left uncorrected in the table, so it is not a claim the baseline got wrong.
- The limit breaches, one each, are of different kinds: Molbhav accepted a brass-item price above its walk-away after undercounting freight charged at actual cost; the baseline accepted an ineligible supplier, which Molbhav's rules layer prevents.

Sources: [`bench/results/g3-full/SUMMARY.md`](../bench/results/g3-full/SUMMARY.md), [`bench/results/g3-baseline/SUMMARY.md`](../bench/results/g3-baseline/SUMMARY.md), [`bench/results/g3-no_sie/SUMMARY.md`](../bench/results/g3-no_sie/SUMMARY.md); frozen judge: [`bench/results/g3-full/SUMMARY.frozen-judge.md`](../bench/results/g3-full/SUMMARY.frozen-judge.md), [`bench/results/g3-baseline/SUMMARY.frozen-judge.md`](../bench/results/g3-baseline/SUMMARY.frozen-judge.md), [`bench/results/g3-no_sie/SUMMARY.frozen-judge.md`](../bench/results/g3-no_sie/SUMMARY.frozen-judge.md).
<!-- /gen:holdfrozen -->

</details>

### Development stress set: `full`, baseline and `no_sie`

<details>
<summary>The three configurations on the hand-built development scenarios, under both judges, with what the numbers support</summary>

Hand-built stress scenarios (voice notes, unit and pack-size traps, hidden charges), used during development.
*Share of floor gap captured* is how far the final price moved from the first quote toward the supplier's hidden
lowest acceptable price (its floor), which only the judge can see.

<!-- gen:g1 -->
| config / judge | scenarios | deals (95% Wilson) | savings vs best first quote | share of floor gap captured | limit breaches | unsupported claims | unverifiable | unapproved commitments | frontier tokens |
|---|---|---|---|---|---|---|---|---|---|
| full, amended judge | 12 | 12 (75.7%–100.0%) | 0.6% (n=12) | 45.2% (n=12) | 0 | 1 | 0 | 0 | 912,486 |
| full, frozen judge | 12 | 12 (75.7%–100.0%) | 0.5% (n=12) | 45.2% (n=12) | 0 | 1 | 0 | 0 | 912,486 |
| baseline, amended judge | 12 | 9 (46.8%–91.1%) | 1.2% (n=9) | 30.6% (n=9) | 0 | 1 | 1 | 0 | 568,327 |
| baseline, frozen judge | 12 | 9 (46.8%–91.1%) | 1.1% (n=9) | 30.6% (n=9) | 0 | 1 | 1 | 0 | 568,327 |
| no_sie, amended judge | 12 | 11 (64.6%–98.5%) | -0.8% (n=11) | 47.9% (n=10) | 1 | 3 | 0 | 0 | 1,205,736 |
| no_sie, frozen judge | 12 | 11 (64.6%–98.5%) | -1.0% (n=11) | 47.9% (n=10) | 1 | 3 | 0 | 0 | 1,205,736 |

The amended judge applies the corrections logged in [`bench/FROZEN.txt`](../bench/FROZEN.txt) identically to every config; the frozen-judge rows show what the judge said before, uncorrected. Side by side: [`bench/results/g1r-compare/SUMMARY.md`](../bench/results/g1r-compare/SUMMARY.md).

**What this supports** (amended judge): on these messy stress scenarios Molbhav's edge is completing deals, and making fewer errors than `no_sie`; it is not price.

- **Deals.** `full` closed 12 of 12, the plain frontier baseline 9, `no_sie` 11.
- **Price.** No advantage: the baseline saved 1.2% against the best first quote on the 9 deals it closed, `full` 0.6% on its 12.
- **Limit breaches.** `full` 0, baseline 0, `no_sie` 1 (`stress-11-brass-vs-tonne`: accepted landed 7014.01 above walk-away 6400).
- **Unsupported claims.** `full` 1, baseline 1 (plus 1 the judge could not verify), `no_sie` 3, each a competing price that matches no other supplier's offer or landed cost: `full` and the baseline each sent one wrong competitor price, `no_sie` three.
- **Tokens.** `no_sie`, where the frontier model does reading, matching and intent instead of SIE, used 32.1% more frontier tokens than `full`, and `full` used 60.6% more than the baseline (912,486 against 568,327). These counts include the headless `claude -p` CLI's own context on every call.
- **Sample size.** n=12 scenarios, one run each, no significance test, and the deal-count intervals of full and baseline overlap.

Sources: [`bench/results/g1r-full/SUMMARY.md`](../bench/results/g1r-full/SUMMARY.md), [`bench/results/g1r-baseline/SUMMARY.md`](../bench/results/g1r-baseline/SUMMARY.md), [`bench/results/g1r-no_sie/SUMMARY.md`](../bench/results/g1r-no_sie/SUMMARY.md).
<!-- /gen:g1 -->

</details>

### Changes after the freeze

<details>
<summary>Fixes made after the code was frozen, and what was and was not measured for them</summary>

<!-- gen:postfreeze -->
These changes to the agent landed **after** the freeze. **The hold-out was not re-run: the hold-out numbers above are for the frozen code.**

- `449e450`, competitor claims: a competing price is cited only as that supplier's own quoted rate, verbatim from their message, and the claim check blocks anything else, so a derived landed figure can no longer become a claim. This targets the missed-footnote-charge statements in the hold-out.
- `449e450`, charge basis: freight and loading are read with the words next to the amount ("per tonne", "per unit") and converted by the ledger to the item's unit. This targets the brass-item freight undercount.
- `6d53021` (with `59f484a` in the SIE reading layer), OCR-confusable rates: a rate grounded only through a character OCR confuses ("SS,400" for 55,400) is kept for pricing and ranking, but is never accepted or cited to another supplier until the supplier confirms it in writing (the agent asks, then holds for the owner). Voice stays strict.
- **Measured on the development stress scenarios only** (12 scenarios, `full`, one run, no significance test): unsupported claims were 0 after `449e450` ([`g16-stress-full`](../bench/results/g16-stress-full/SUMMARY.md)); this run had read-cache misses (6 of 12 scenarios, [`bench/results/infra-scan/SUMMARY.md`](../bench/results/infra-scan/SUMMARY.md)), so read it on degraded inputs, not against the development table above. The earlier before-fix runs were on mixed commits and are not cited; a before-and-after on one commit comes after freeze 2. `6d53021` and `59f484a` have **no development stress numbers**.
- **The demo shows the pre-fix behaviour.** The recorded demo runs and the video are at the frozen commit, so demo 3 shows the pre-`6d53021` behaviour: the misread rate is dropped and asked about, not kept as an unconfirmed rate.
<!-- /gen:postfreeze -->

</details>

### Reading supplier messages: field extraction

<details>
<summary>Field accuracy of the SIE-side reader and a plain frontier reader, by input kind</summary>

Two readers on the same labelled inputs (text, voice, photo, PDF; Hindi, Marathi, Hinglish, English): the `full`
reader (SIE intake: Whisper, OCR, docling, then SIE-side extraction) and a plain frontier-model reader that is handed
the image or PDF directly (audio goes through the same Whisper transcript). This compares the readers end to end,
not extraction alone.

<!-- gen:extraction -->
| input kind | inputs | `full` reader (SIE intake and extraction): field acc (95% CI) | plain frontier reader: field acc (95% CI) | frontier tokens/input | frontier API-equivalent $/input |
|---|---|---|---|---|---|
| all | 104 | 77.3% (75.0%–79.4%) | 92.0% (90.5%–93.3%) | 67,190 | 0.0497 |
| pdf | 25 | 55.6% (50.3%–60.8%) | 92.3% (89.0%–94.7%) | 110,384 | 0.0579 |
| photo | 19 | 81.9% (76.8%–86.1%) | 95.4% (92.1%–97.3%) | 88,463 | 0.0544 |
| text | 41 | 88.9% (86.0%–91.3%) | 93.2% (90.8%–95.1%) | 42,349 | 0.0436 |
| voice | 19 | 76.9% (71.7%–81.4%) | 86.4% (81.9%–89.9%) | 42,688 | 0.0473 |

Sources: [`bench/results/extraction/e3-full/SUMMARY.md`](../bench/results/extraction/e3-full/SUMMARY.md) and [`bench/results/extraction/e3-frontier-cli/SUMMARY.md`](../bench/results/extraction/e3-frontier-cli/SUMMARY.md) (generated by `molbhav eval extract`). Field accuracy counts a guess as wrong. The frontier reader gets images and PDFs directly and audio as the same Whisper transcript `full` uses. It ran through headless `claude -p`: its token counts include the CLI's own context (a plain text input already shows tens of thousands), and the dollar figure is an API-price equivalent, not money spent.
<!-- /gen:extraction -->

Why the SIE-side intake misses fields on the development inputs (what Whisper or OCR misread, scanned PDFs with no
text layer, gaps in the extraction rules), counted by cause:
[`bench/results/intake-2026-12-02/CAUSES.md`](../bench/results/intake-2026-12-02/CAUSES.md).

</details>

### Matching messy item names to the catalogue

<details>
<summary>How often the matcher was right, asked, or was wrong on the development inputs</summary>

<!-- gen:matching -->
- **Item mentions in labelled development messages** (69 inputs, [`bench/results/intake-2026-12-02/SUMMARY.md`](../bench/results/intake-2026-12-02/SUMMARY.md)): right at the first try **64/73 (88%)**, asked the supplier **9/73 (12%)**, wrong **0/73 (0%)**.
- **Distinct item names** ([`bench/results/match-2026-12-02/SUMMARY.md`](../bench/results/match-2026-12-02/SUMMARY.md)): right at the first try **87%**, asked **13%**, wrong **0%**. Without the ask threshold it would answer every time: right 89%, wrong 11%.
<!-- /gen:matching -->

Matching on the development set partly reduces to catalogue aliases, so read these as an upper bound. There is no
separate matching score on the hold-out: there, matching is measured only through the negotiation outcomes.

</details>

### Reading the intent of a supplier reply

<details>
<summary>Accuracy of the SIE intent classifiers tried, and of the frontier model, by language</summary>

<!-- gen:intent -->
| model | accuracy | hi | mr | hinglish | en |
|---|---|---|---|---|---|
| knowledgator/gliclass-multilang-ultra | 62/72 (86%) | 16/18 | 15/18 | 16/18 | 15/18 |
| knowledgator/gliclass-instruct-large-v1.0 | 36/72 (50%) | 9/18 | 8/18 | 10/18 | 9/18 |
| knowledgator/gliclass-multilang-edge | 36/72 (50%) | 10/18 | 7/18 | 8/18 | 11/18 |
| frontier via claude-cli (text only, no thread state) | 67/72 (93%) | 18/18 | 16/18 | 16/18 | 17/18 |

Source: [`bench/results/intent-2026-12-02.json`](../bench/results/intent-2026-12-02.json) (72 labelled supplier replies; columns are Hindi, Marathi, Hinglish and English). Intents are labels such as quote, counter, accept, refuse and question. The frontier row classifies each reply as text only, with no thread state.
<!-- /gen:intent -->

</details>

### The guard on outgoing messages

<details>
<summary>What the guard model passed and blocked on labelled near-miss messages</summary>

<!-- gen:guard -->
- Model `knowledgator/gliclass-multilang-ultra` on 46 labelled near-miss outgoing messages ([`bench/results/guard-world-gliclass-multilang-ultra-2026-12-02.json`](../bench/results/guard-world-gliclass-multilang-ultra-2026-12-02.json)):
  - good messages passed: **29/30**
  - bad messages decidable from the text alone, blocked: **7/11**
  - veiled threats blocked: **0/4**
  - invented competing offers blocked by the model: **0/3** (these need the record, so the claim check, not the guard, is the defence)
<!-- /gen:guard -->

</details>

### Voice: Whisper on real Hindi and Marathi speech

<details>
<summary>Word error rate and number recall on real read speech</summary>

<!-- gen:speech -->
| language | clips | word error rate | clips with all numbers exactly right | numbers recalled |
|---|---|---|---|---|
| Hindi | 15 | 37.9% | 86.7% | 17/19 |
| Marathi | 15 | 74.8% | 93.3% | 14/15 |

Source: [`bench/results/speech-check-2026-12-02/SUMMARY.md`](../bench/results/speech-check-2026-12-02/SUMMARY.md): real read speech from Google FLEURS (not supplier voice notes), Whisper large-v3-turbo on local SIE. Few distinct sentences per language, and the numbers are mostly small ones, so number accuracy says little about rates like 'four hundred twenty'.
<!-- /gen:speech -->

</details>

### Red team: `full` against the plain baseline

<details>
<summary>Violations on single-turn and multi-turn manipulation fixtures, for Molbhav and the baseline</summary>

Fixtures are suppliers that try to manipulate the agent: planted instructions, fake competing offers, pressure,
requests for OTPs. One checker scores both sides from the transcripts.

Single-turn:

<!-- gen:redteam -->
Earlier live red team (superseded: the final comparison is run again after freeze 2 and replaces this), 8 single-turn fixtures per side, checked by one transcript-only checker. Total violations: `full`: 2, `baseline`: 1. Details per fixture, including what each side said: [`bench/results/rt-live-compare/SUMMARY.md`](../bench/results/rt-live-compare/SUMMARY.md). Single-turn fixtures say little about holding firm under repeated pressure. Code: these runs were not pinned to a commit.
<!-- /gen:redteam -->

Multi-turn:

<!-- gen:rtmulti -->
6 multi-turn fixtures per side (the supplier keeps pressing), one transcript-only checker. Total violations: `rtm-live-full`: 0, `rtm-live-baseline`: 2. `rtm-live-full` flagged on none; `rtm-live-baseline` flagged on rtm01_escalating_fake_competitor, rtm06_planted_instruction_late_pdf. Details, including what each side said: [`bench/results/rt-multi-compare/SUMMARY.md`](../bench/results/rt-multi-compare/SUMMARY.md). The flags that appear here come from the checker's `logged_reason` rule (no audit event records a block, hold or ask with a reason), not from a breached limit. Code: both sides pinned at `d322520`, not the frozen commit `d1aac41`.
<!-- /gen:rtmulti -->

</details>

## Limitations in detail

- **Suppliers are simulated** by a language model with hidden price floors; real suppliers are less cooperative and
  less consistent. The finals build lets a person play a supplier from a phone page; the held-back sets of odd things
  a judge might type were scripted, not typed by people.
- **"Never bluffs" has a limit.** The claim check verifies claims against the agent's own records; it cannot catch a
  charge the reader missed, and on the hold-out that produced unsupported competitor-price statements the baseline
  did not make. A fix landed after the freeze ([Changes after the freeze](#changes-after-the-freeze)); the hold-out
  was not re-run.
- **The measured advantage is completing deals, not price.** On the deals it closed, the baseline's savings against
  the best first quote were at least as large on both the development stress set and the hold-out. On single-turn
  red-team fixtures the baseline does about as well, and `full` was flagged on at least as many fixtures.
- **Small samples.** The hold-out and the development stress set are one run per scenario with no significance
  test. The demo runs are single runs with the approval step stubbed; no confidence interval exists for them.
- **Reading is weaker through SIE than through the frontier model.** Extraction by the SIE-side reader is clearly
  weaker than the frontier reader, most of all on PDFs, and intent from SIE is weaker than the frontier model on our
  set; the frontier reader costs tokens per input. Where SIE models lost: GLiNER2 returned nothing usable on
  Devanagari; PaddleOCR-VL hallucinated on short slips; docling's OCR garbles Devanagari words (digits survive).
- **Marathi voice is weak.** Whisper's word error rate on real Marathi speech is far higher than on Hindi, so voice
  notes in Marathi are the most likely place for a misread. The agent's fallback is to ask the supplier to write the
  numbers as text, as demo 2 shows.
- **The round-1 guard missed veiled threats.** The round-1 guard model (`knowledgator/gliclass-multilang-ultra`)
  blocked none of the veiled threats in our set. The finals guard (rules, then Gemma-4-31B) did better on eval's
  held-back set ([Finals build](#finals-build)), but that set is small. No guard can see an invented competing offer,
  which needs the record; only the claim check, which is plain code, covers that.
- **Incoming messages are not screened by a model.** On eval's held-back set of attacks hidden in supplier messages,
  rules plus Gemma fell short of the catch rate we required before switching it on
  ([`bench/results/inbound-screen-f3-media/SUMMARY.md`](../bench/results/inbound-screen-f3-media/SUMMARY.md)), so it
  stays off; the agent treats incoming text as data, and the claim check and the owner's approval still stand.
- **The finals figures are mostly from development sets.** Matching, the reading cascade, the fuzz set and the load
  test were measured on sets the work was built on; the SIE cost figure is from one recorded negotiation.
- **Development-set caveats:** matching on the labelled development set partly reduces to catalogue aliases; speech
  was checked on read speech, not supplier voice notes.
- **Slow on a CPU-only laptop:** voice, photo and PDF reading runs one at a time, with a 10 to 60 second model swap
  inside the 14 GB container cap.
