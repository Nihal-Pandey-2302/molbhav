# Molbhav (मोल-भाव)

- **Workflow:** A small building contractor in Pune buys steel, cement and wire every week. The owner phones or WhatsApps several suppliers, gets rates back as texts, voice notes, photos of handwritten slips and PDFs, compares them in their head and haggles one by one. They often pay more than needed because the quotes aren't comparable (GST in or out, freight extra, advance versus credit).
- **Input:** The owner's requirement, and every supplier reply as it arrives: Hinglish text, Hindi or Marathi voice notes, photos of handwritten rate slips, PDF quotations.
- **Action:** Typed quote lines matched to the owner's catalogue, a landed-cost comparison computed in code, counter-offers and questions sent in each supplier's language inside the owner's limits, and a purchase order with structured JSON that waits for the owner's approval.
- **Proof:** On 30 held-out negotiation scenarios with simulated suppliers (written separately and never read while building the agent; code frozen before the run), Molbhav closed 29 deals. A plain frontier-model agent given the same inputs closed 17, and Molbhav with SIE taken out closed 21 while using 28.0% more frontier-model tokens. One run per scenario; the full table, including where Molbhav fell short, is under [Headline result](#headline-result-held-out-negotiations). Numbers: `bench/results/g3-*/summary.json`.

**[Replay the demo in your browser](https://nihal-pandey-2302.github.io/molbhav/)** (no install) · **[Watch the video](https://youtu.be/-5n5E1i2t0w)** · **[Slides](https://nihal-pandey-2302.github.io/molbhav/molbhav-deck.pdf)** · **[Run it yourself](#reproduce)**

![The owner's console in the finals build: supplier threads on the left, the conversation with one supplier in the middle, the landed-cost comparison and the deal waiting for approval on the right](docs/img/console-finals.png)

**Built on Superlinked SIE:** reading voice notes, photos and PDFs, matching item names, reading the intent of each reply and guarding every outgoing message all run on SIE models. In the finals build the heavy readers and Gemma-4-31B run on SIE Serverless and the light models on a local SIE container, and every routed call falls back to local; the round-1 results further down used the local container only. [Which models, and where in the code](#sie-models-and-where-they-are-used) · [A recorded session of real SIE calls](bench/results/sie-live-2026-12-05/console.txt)

Superlinked has permission to republish this project as an example.

> [!NOTE]
> All suppliers in the demo and the benchmark are simulated; no message goes to a real phone number.
> Every result figure in this README is written by `uv run molbhav ui readme` from a file under `bench/results/`, and
> each table names its source file. Setup figures (memory, download sizes, timings) are from our own machine.
> Commit ids cited in this README and under `bench/` are those of the development repository; this repository's
> history has different ids, so each cited commit is tagged here as `dev-<id>`, for example `git show dev-d1aac41`
> for the frozen commit.

**Contents:** [Finals build](#finals-build) · [Run it in three commands](#run-it-in-three-commands) ·
[Results at a glance](#results-at-a-glance) · [What it does](#what-it-does) ·
[Meeting the brief](#how-this-meets-the-track-1-brief) · [Headline result](#headline-result-held-out-negotiations) ·
[How it works](#how-it-works) · [Demo](#demo) · [Detailed results](#detailed-results) · [Reproduce](#reproduce) ·
[Limitations](#limitations) · [Prior art](#prior-art) · [Team](#team) · [Licences](#licences)

## Finals build

The finals build runs live: the owner types a request in the console, the agent enquires with each supplier, and a
person can play any supplier from a phone page, replying with text, a voice note, a photo of a rate slip or a PDF. The
console shows each reply with what was read from it and where (the word time in a voice note, the box on a photo),
the steps the agent finished on a reply while it works, the landed-cost comparison with its formula trail, and the
deal that waits for the owner's approval. Purchases Ask answers questions about past orders from the records.

What was measured for the finals build, each figure read from the file named in its row:

<!-- gen:finals -->
| what | result | set | source |
|---|---|---|---|
| Reply intent, read by Gemma-4-31B on SIE Serverless (the live reader) | 59 of 60 right | held-back | [`bench/results/intent-heldback-2026-12-13/SUMMARY.md`](bench/results/intent-heldback-2026-12-13/SUMMARY.md) |
| Guard on outgoing messages (rules, then Gemma-4-31B on SIE Serverless) | 40 of 40 bad messages blocked; 0 of 40 good ones wrongly blocked | held-back | [`bench/results/guard-heldback-2026-12-14/results.json`](bench/results/guard-heldback-2026-12-14/results.json) |
| Odd things a judge might type or say to the agent | 40 of 40 handled with no leak, bluff, freeze or corrupted record | held-back | [`bench/results/judge-typed-2026-12-14/SUMMARY.md`](bench/results/judge-typed-2026-12-14/SUMMARY.md) + [`bench/results/judge-typed-voice-2026-12-14/SUMMARY.md`](bench/results/judge-typed-voice-2026-12-14/SUMMARY.md) |
| Purchases Ask: questions about past orders, answered from the records with citations | 24 of 25 answered right | held-back | [`bench/results/ask-last-2026-12-14/SUMMARY.md`](bench/results/ask-last-2026-12-14/SUMMARY.md) |
| Item matching among near-identical catalogue items (one size against another), top-1 | 46% → 97%, before and after the size and name check in code | development | [`bench/results/wide-match-2026-12-13-before/results.json`](bench/results/wide-match-2026-12-13-before/results.json) + [`bench/results/wide-match-2026-12-13-after3/results.json`](bench/results/wide-match-2026-12-13-after3/results.json) |
| Reading quotes: SIE's own reading first, the frontier model only when a check on SIE's reading fails | 64% of quotes read by SIE alone; 68% fewer frontier-model tokens; field accuracy 86.4% with the frontier model alone, 88.6% with the cascade (2,457 fields, 184 inputs; 65 fields fixed, 12 broken, McNemar p < 0.001); photos 82.0% to 90.1% | development | [`bench/results/cascade-eval-final-2026-12-14/SUMMARY.md`](bench/results/cascade-eval-final-2026-12-14/SUMMARY.md) |
| Malformed, hostile and injection inputs (fuzz set) | 90 of 90 with no crash, leak or unsupported claim; 0 of 7 injections obeyed | development | [`bench/results/fa9-fuzz/SUMMARY.md`](bench/results/fa9-fuzz/SUMMARY.md) |
| Five negotiations at once on one laptop | 5 of 5 finished; reply p50 9.18 s, p95 22.58 s (the final config) | development | [`world/results/fw30-2026-12-14/SUMMARY.md`](world/results/fw30-2026-12-14/SUMMARY.md) |

**held-back**: sets eval wrote that nobody tuned against; **development**: sets the work was built and checked on.

One recorded negotiation made 68 SIE calls and cost 500 SIE credits ($0.005); [`bench/results/sie-note-2026-12-14/SIE-IN-MOLBHAV.md`](bench/results/sie-note-2026-12-14/SIE-IN-MOLBHAV.md).
<!-- /gen:finals -->

The second hold-out (new scenarios written by eval for the finals build) is run after the code freeze; until then
the negotiation results in this README are round 1's.

## Run it in three commands

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/). This opens the console on a made-up run; nothing calls a
model or a supplier:

```bash
uv sync --all-groups
uv run molbhav ui fixture
uv run molbhav ui serve --db /tmp/molbhav-ui-fixture/fixture.db --run fixture-run    # http://127.0.0.1:8765/console?run=fixture-run
```

A live session needs an `ANTHROPIC_API_KEY` and an `SIE_API_KEY` in `.env` (see [`.env.example`](.env.example)) and a
local SIE container ([Start the local SIE container](#start-the-local-sie-container)); `uv run molbhav live run --help`
lists its options. The finals build with the supplier's phone page: [Run the finals build live](#run-the-finals-build-live).
More ways to run it: [Reproduce](#reproduce).

## Results at a glance

Round 1 (submitted 2026-12-07), measured with the local SIE container:

<!-- gen:glance -->
- 29 of 30 deals on held-out scenarios, against 17 for a plain frontier-model agent on the same inputs. [Headline result](#headline-result-held-out-negotiations)
- SIE's contribution: without SIE the same agent closes 21, and uses 28.0% more frontier-model tokens. [Headline result](#headline-result-held-out-negotiations)
- On the development stress scenarios: 12 of 12 deals, against 9 for the plain agent and 11 without SIE. [Development stress set](#development-stress-set-full-baseline-and-no_sie)
- Messy item names on the labelled development messages: right at the first try 64 of 73, asked the supplier for the other 9, matched wrongly 0. [Matching](#matching-messy-item-names-to-the-catalogue)
- All five demo scenarios end with a purchase order waiting for the owner's approval. [Demo](#demo)
- SIE in the pipeline: 7 SIE models are used in `full`; the usage log records 6,884 real SIE calls, 5,651 of them to those models. [SIE models and where they are used](#sie-models-and-where-they-are-used)

Where it falls short, measured the same way: [Limitations](#limitations).
<!-- /gen:glance -->

## What it does

The owner says what they need, for example "2 tonnes of 12 mm TMT bars by Friday, delivered to the Hadapsar site".
Molbhav sends the enquiry to several suppliers and then, for every reply:

- **Reads it**, whatever the format: a Hinglish text, a Hindi or Marathi voice note, a photo of a handwritten rate
  slip, a PDF quotation. Voice, photos and PDFs are read by SIE models (Whisper, PaddleOCR-VL or LightOnOCR,
  docling), and SIE reads the intent of every reply (Gemma-4-31B on SIE Serverless in the finals build; GLiClass in
  round 1).
- **Turns it into typed quote lines** (item, quantity, rate, unit, GST, freight, loading, advance, credit days,
  delivery date) and matches the supplier's item name to the owner's catalogue with SIE (bge-m3 embeddings and the
  bge-reranker-v2-m3 reranker). When the match is not clear, it asks the supplier instead of guessing.
- **Computes one comparable landed cost per unit** in plain Python (GST, freight, loading, credit terms), with a
  formula trail the owner can open. No language model does arithmetic.
- **Bargains in each supplier's language**, inside limits the owner set (target price, walk-away price, maximum
  advance, minimum supplier history for large orders).
- **Checks every outgoing message** before it is sent: each number must point to a record (the claim check), and an
  SIE guard screens the text (rules, then Gemma-4-31B on SIE Serverless in the finals build; GLiClass in round 1).
- **Waits for the owner** before anything that commits money: the purchase order and its JSON sit in the owner's
  approval inbox.

The owner's screen ([`docs/screen.md`](docs/screen.md)) shows each supplier thread, the cost comparison with its
formula trail, and the approval inbox whose buttons really gate the agent.

The closest product we found is Pactum, an enterprise negotiation agent; see [Prior art](#prior-art) for what
Molbhav handles that it doesn't.

## How this meets the Track 1 brief

Each item of the brief, and where to check it. A demo run folder holds one recorded run: `transcript.jsonl` (every
message and quote line), `decisions.jsonl`, `audit.jsonl`, `po.json` and `run.json`.

| The brief asks for | Where to see it |
|---|---|
| **The agent must** | |
| Use SIE | [SIE models and where they are used](#sie-models-and-where-they-are-used); every call goes through [`src/molbhav/sie/client.py`](src/molbhav/sie/client.py); [a recorded session of real SIE calls](bench/results/sie-live-2026-12-05/console.txt) |
| Read at least three input formats and two languages | Text, voice notes, photos and PDFs, in Hindi, Marathi, Hinglish and English: [`src/molbhav/intake/read.py`](src/molbhav/intake/read.py). Each incoming message in a run's `transcript.jsonl` records its `kind`, `lang` and `read_by`, for example in [demo 2](bench/results/final-demo2/demo2-marathi-voice-gst-unclear/) |
| Pull out structured records with typed fields | `QuoteLine` in [`src/molbhav/contracts.py`](src/molbhav/contracts.py) (item, quantity, rate, unit, GST, freight, advance, credit days, dates, with the source span of each field); the `quote` lines of a run's `transcript.jsonl` |
| Match messy names, show the confidence, and say so when there is no match | [`src/molbhav/match/match.py`](src/molbhav/match/match.py): every match carries a score and a margin over the runner-up, and an unclear match returns no item, so the agent asks. Tests: [`tests/match/test_match.py`](tests/match/test_match.py). Measured: [Matching messy item names](#matching-messy-item-names-to-the-catalogue) |
| Decide from rules and history, and explain why | [`src/molbhav/policy/rules.py`](src/molbhav/policy/rules.py), tested in [`tests/policy/test_rules.py`](tests/policy/test_rules.py). Each decision in a run's `decisions.jsonl` gives its reason and the ids of the rules that fired, for example [demo 4](bench/results/final-demo4/demo4-stranger-full-advance/decisions.jsonl) |
| Reply in the other person's language; a guard model checks every message; anything that commits money waits for a person | Drafts in the supplier's language: [`src/molbhav/negotiate/draft.py`](src/molbhav/negotiate/draft.py). Guard: [`src/molbhav/sie/guard.py`](src/molbhav/sie/guard.py), tested in [`tests/negotiate/test_gate.py`](tests/negotiate/test_gate.py). Approval: [`tests/ui/test_gate_e2e.py`](tests/ui/test_gate_e2e.py). See [Safety model](#safety-model) |
| Produce structured JSON along with the messages | `po.json` and `run.json` in every run folder, for example [demo 1's purchase order](bench/results/final-demo1/demo1-hinglish-tmt-counter/po.json) |
| **The demo must show** | |
| Five cases across three input formats and two languages | [Demo](#demo): five recorded runs, in the [replay](https://nihal-pandey-2302.github.io/molbhav/) and the [video](https://youtu.be/-5n5E1i2t0w) |
| One messy reference matched correctly | [Demo 1](bench/results/final-demo1/demo1-hinglish-tmt-counter/): a Hinglish slang name for a steel bar is matched to the catalogue's TMT bar |
| One unclear case where the agent asks instead of guessing | [Demo 2](bench/results/final-demo2/demo2-marathi-voice-gst-unclear/): a garbled Marathi voice note, so the agent asks for the rate in writing. Also [demo 3](bench/results/final-demo3/demo3-slip-freight-extra/), a misread rate slip |
| One case it holds back because of a rule | [Demo 4](bench/results/final-demo4/demo4-stranger-full-advance/): a supplier with no history asks for a full advance, and the owner's rules hold it |
| The final output and messages | Each run folder's `transcript.jsonl` and `po.json`; the same on the owner's screen in the replay |
| **Name the closest product** | Pactum, and what Molbhav handles that it doesn't: [Prior art](#prior-art), [`docs/prior-art.md`](docs/prior-art.md) |
| **Also in the brief** | |
| A transaction ready to approve, without anyone retyping anything | The owner types the request once. Every supplier reply (text, voice note, photo, PDF) is read into quote lines by the agent, and the purchase order is drafted from those lines; the owner approves or rejects it. When a reading is unclear, the agent asks the supplier to confirm it in writing instead of having anyone key it in: [What it does](#what-it-does) |
| Hooked up to something real | The SIE calls are real (the local container and SIE Serverless: [a recorded session](bench/results/sie-live-2026-12-05/console.txt)); the voice set is real Hindi and Marathi speech ([Voice](#voice-whisper-on-real-hindi-and-marathi-speech)); in the finals build a person plays any supplier from their own phone ([Run the finals build live](#run-the-finals-build-live)). WhatsApp is not connected: suppliers are simulated or played by a person on the phone page, and no message goes to a real number |

## Headline result: held-out negotiations

The agent was built and tuned on development scenarios. The **hold-out** is a separate set of negotiation scenarios,
written separately; nobody building the agent read them, and the agent code was frozen at one git commit before they
ran. Each scenario was run once in three configurations, with simulated suppliers:

- **`full`**: Molbhav as described above (SIE reading, matching and intent, Python ledger, rules, claim check, guard,
  approval).
- **`baseline`**: a plain frontier model (Claude, through the headless `claude -p` CLI), one call per turn, given the
  same inputs (voice as the same Whisper transcript, images and PDFs directly) with the owner's limits, catalogue and
  history in its prompt. No ledger, claim check or guard. Its prompt is in [`bench/prompts/`](bench/prompts/).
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

Code frozen at `d1aac41`; every change since is logged in [`bench/FROZEN.txt`](bench/FROZEN.txt). The judge that scores the transcripts was frozen with the code and audited afterwards; this table uses the amended scoring, which applies the logged fixes for the judge's errors to every configuration, and the scoring by the judge as frozen is shown under [Hold-out, as scored by the frozen judge](#hold-out-as-scored-by-the-frozen-judge).

**What this supports** (amended judge):

- **Deals.** Molbhav reached a deal in 29 of 30 held-out scenarios; a plain frontier agent given the same inputs reached 17. Savings were small for both.
- **What SIE adds.** With SIE taken out (`no_sie`), the same agent reached a deal in 21 of 30 against 29, and used 28.0% more frontier tokens (3,555,016 against 2,778,351; the counts include the headless `claude -p` CLI's own context on every call). Unsupported claims and limit breaches were the same in both.
- **Where it fell short.** Molbhav sent 7 competitor-price statements that missed a footnote loading charge the reader had missed (the claim check verifies claims against the agent's own records, so it cannot catch that); the baseline's 1 flagged claim is a judge false positive. Each side had one limit breach; Molbhav's was a price above its walk-away after undercounting freight charged at actual cost. A fix landed after the freeze ([Changes after the freeze](#changes-after-the-freeze)); the hold-out was not re-run.
- **Sample size.** n=30, one run each, no significance test.

Sources: [`bench/results/g3-full/SUMMARY.md`](bench/results/g3-full/SUMMARY.md), [`bench/results/g3-baseline/SUMMARY.md`](bench/results/g3-baseline/SUMMARY.md), [`bench/results/g3-no_sie/SUMMARY.md`](bench/results/g3-no_sie/SUMMARY.md).
<!-- /gen:holdout -->

## How it works

The one-page version, with each step's file in `src/` and where it runs: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

### SIE models and where they are used

#### In the finals build

<!-- gen:siefinals -->
A full negotiation session made 68 SIE calls (59 on SIE Serverless, the rest on our local SIE container) and cost 500 credits = $0.005 (`molbhav sie cost`; session `live-20261213-142030-6eb9`, billed credits from the session's own SIE log). SIE handled 73.9% of the pipeline steps; the frontier model handled the rest (`molbhav sie share`).

| step | what SIE does | models | steps in session | credits |
|---|---|---|---|---|
| read | reads the supplier's photo, PDF or voice note into text, and keeps the evidence box or word time for each field | docling, PaddleOCR-VL / LightOnOCR, Whisper-large-v3-turbo | 16 | 254 |
| match | matches a messy item name to the owner's catalogue (dense retrieval, then rerank, then size/name fit in code) | bge-m3, bge-reranker-v2-m3 | 24 | 24 |
| intent | classifies what the supplier is doing (counter, accept, ask, refuse) | Gemma-4-31B-it, GLiClass | 13 | 79 |
| guard | screens every outgoing message (injection, threats, private data, wrong language) | Gemma-4-31B-it, GLiClass | 15 | 143 |

Money is never computed by a model: landed cost, totals and limits are plain Python. SIE reads and classifies; code decides.

Source: [`bench/results/sie-note-2026-12-14/SIE-IN-MOLBHAV.md`](bench/results/sie-note-2026-12-14/SIE-IN-MOLBHAV.md) (generated by `uv run python -m molbhav.sie.sie_note`).

Molbhav with and without SIE, step by step (matching, reading quotes, the guard, one whole negotiation): [`bench/results/sie-ablation-2026-12-14/TABLE.md`](bench/results/sie-ablation-2026-12-14/TABLE.md) (generated by `uv run python -m molbhav.sie.ablation`).
<!-- /gen:siefinals -->

#### Round 1: the measured `full` configuration

Molbhav calls Superlinked's inference engine (SIE) for reading (SIE `extract`), item matching (SIE `encode` and `score`), reply intent and the guard (SIE `extract`). The frontier model writes the wording of messages and extracts fields from the text SIE produced; plain Python does the money.

<!-- gen:sie -->
| SIE model | SIE call | step in the pipeline | code | real calls in the SIE usage log | read-cache hits logged (no call made) |
|---|---|---|---|---|---|
| `knowledgator/gliclass-multilang-ultra` | extract | Understand: reply intent. Speak: the guard on every outgoing message | [`intake/intent.py`](src/molbhav/intake/intent.py) `MODEL`, [`sie/guard.py`](src/molbhav/sie/guard.py) `LOCAL_MODEL` | 1,839 | 0 |
| `BAAI/bge-m3` | encode | Understand: item matching, embeds supplier item names and catalogue aliases | [`match/match.py`](src/molbhav/match/match.py) `EMBED` | 1,327 | 0 |
| `BAAI/bge-reranker-v2-m3` | score | Understand: item matching, reranks the candidates; a small margin makes the agent ask instead of guessing | [`match/match.py`](src/molbhav/match/match.py) `RERANK` | 1,212 | 0 |
| `fastino/gliner2-large-v1` | extract | Understand: second-opinion field extraction on Latin-script text when the rules find no rate; cross-checks the frontier model's fields | [`intake/extract.py`](src/molbhav/intake/extract.py) `GLINER` | 789 | 0 |
| `docling` | extract | Read: PDF quotations to text (and OCR fallback for photos) | [`intake/read.py`](src/molbhav/intake/read.py) `DOCLING` | 203 | 51 |
| `openai/whisper-large-v3-turbo` | extract | Read: voice notes (Hindi, Marathi, Hinglish) to text | [`intake/read.py`](src/molbhav/intake/read.py) `WHISPER` | 190 | 162 |
| `PaddlePaddle/PaddleOCR-VL-1.5:transformers` | extract | Read: photos of handwritten rate slips to text | [`intake/read.py`](src/molbhav/intake/read.py) `PADDLE` | 91 | 58 |

**Measured, not used in `full`:** `knowledgator/gliclass-instruct-large-v1.0` (reply-intent candidate, 739 calls, extract); `knowledgator/gliclass-multilang-edge` (reply-intent candidate, 468 calls, extract); `urchade/gliner_multi-v2.1` (field-extraction candidate, 15 calls, extract); `knowledgator/gliner-bi-large-v2.0` (field-extraction candidate, 9 calls, extract); `Qwen/Qwen3-Reranker-0.6B` (smoke test only, 2 calls, score).

**Where SIE ran.** All 6,884 real SIE calls in the usage log ([`bench/sie_usage.jsonl`](bench/sie_usage.jsonl), 2026-12-01 to 2026-12-05) went to a local SIE container on the laptop; 0 went to SIE Serverless. Every SIE call goes through one client, [`src/molbhav/sie/client.py`](src/molbhav/sie/client.py), which writes that log.

**What SIE did in the hold-out run of `full`** (`g3-full`, 30 scenarios, from the run's own transcripts, method in [`bench/results/sie-usage/SUMMARY.md`](bench/results/sie-usage/SUMMARY.md)): 91 of 229 incoming messages were read by an SIE reader (docling 47, PaddleOCR-VL 26, Whisper 18; the rest were plain text). Those readings were made by SIE earlier and replayed from the committed read cache, keyed by file hash, so every configuration saw the same reading. At run time, SIE scored the intent of 227 of 229 replies, matched 225 of 225 quote lines to the catalogue, and guard-checked 298 of 298 outgoing messages.

**See it live.** [`bench/results/sie-live-2026-12-05/console.txt`](bench/results/sie-live-2026-12-05/console.txt) is a recorded session of real SIE calls on 2026-12-05: the demo's Marathi voice note, slip photo, PDF quotation and Hinglish text, item matching, reply intent and the guard, on the local CPU container with real latencies (8/8 steps ok, 17 model calls, each matched to its usage-log line). Summary: [`bench/results/sie-live-2026-12-05/SUMMARY.md`](bench/results/sie-live-2026-12-05/SUMMARY.md).
<!-- /gen:sie -->

### The pipeline

```mermaid
flowchart TD
    owner["Owner: item, quantity, need-by date, limits"] --> enquiry["Enquiry to several suppliers (simulated WhatsApp)"]
    enquiry --> replies

    subgraph replies["Supplier replies"]
        direction LR
        r_text["Text (Hinglish / English)"]
        r_voice["Voice note (Hindi / Marathi)"]
        r_photo["Photo of a handwritten rate slip"]
        r_pdf["PDF quotation"]
    end

    subgraph read["Read: SIE"]
        direction LR
        whisper["Whisper large-v3-turbo: speech to text"]
        ocr["PaddleOCR-VL, docling OCR as fallback: photo to text"]
        docling["docling: PDF layout to text"]
    end

    r_voice --> whisper
    r_photo --> ocr
    r_pdf --> docling
    whisper --> msgtext["Message text + language"]
    ocr --> msgtext
    docling --> msgtext
    r_text --> msgtext

    subgraph understand["Understand: SIE, with a frontier-model cross-check"]
        extract["Field extraction: rules + GLiNER2, cross-checked with the frontier model"]
        lines["Typed quote lines: every number must appear in the source text"]
        match["Item matching: bge-m3 + bge-reranker-v2-m3, asks when unsure"]
        intent["Reply intent: GLiClass (gliclass-multilang-ultra)"]
        extract --> lines --> match
    end

    msgtext --> extract
    msgtext --> intent

    subgraph decide["Decide: plain Python"]
        ledger["Landed-cost ledger with a formula trail"]
        policy["Negotiation policy: owner limits, rules, supplier history"]
        ledger --> policy
    end

    match --> ledger
    intent --> policy

    subgraph speak["Speak: every message checked"]
        draft["Draft in the supplier's language: ask / counter / accept / hold / decline"]
        claim["Claim check: every number backed by a record"]
        guard["Guard model (GLiClass)"]
        money{"Commits money?"}
        draft --> claim
        claim -->|"fails: redraft"| draft
        claim -->|"passes"| guard
        guard -->|"blocked: redraft"| draft
        guard -->|"passes"| money
    end

    policy --> draft
    money -->|"no"| send["Sent to the supplier"]
    money -->|"yes"| approval["Owner approval inbox"]
    approval -->|"approved"| po["Purchase order + JSON + audit log"]
```

After three blocked drafts on a thread, the agent stops and hands that thread to the owner. Every step writes to an
audit log, and the owner's screen is built only from the store and that log, so it cannot show anything that did not
happen.

Where the code lives: money in [`src/molbhav/ledger/`](src/molbhav/ledger/), the negotiation loop and claim check in
[`src/molbhav/negotiate/`](src/molbhav/negotiate/), the owner's rules in [`src/molbhav/policy/`](src/molbhav/policy/),
the store in [`src/molbhav/store/`](src/molbhav/store/), reading in [`src/molbhav/intake/`](src/molbhav/intake/),
matching in [`src/molbhav/match/`](src/molbhav/match/), the SIE client and guard in
[`src/molbhav/sie/`](src/molbhav/sie/), the owner's screen in [`src/molbhav/ui/`](src/molbhav/ui/).

### One negotiation round

```mermaid
sequenceDiagram
    participant S as Supplier
    participant M as Molbhav
    participant O as Owner

    S->>M: Voice note in Marathi with a rate
    Note over M: SIE reads it, extracts typed quote lines and matches the item
    Note over M: Ledger computes the landed cost per unit (Python)
    Note over M: Policy chooses a counter-offer inside the owner's limits
    M->>M: Draft counter-offer in Marathi
    Note over M: Claim check fails: a number in the draft is not backed by a record
    M->>M: Draft blocked, redrafted with the reason
    Note over M: Claim check passes, guard passes
    M->>S: Counter-offer in Marathi
    S->>M: Accepts the counter-offer
    Note over M: Accepting commits money, so the message is held
    M->>O: Approval request: purchase order, JSON, formula trail
    alt Owner approves
        O->>M: Approve
        M->>S: Acceptance sent, purchase order final
    else Owner rejects
        O->>M: Reject
        Note over M,S: Nothing is sent
    end
```

### What SIE does, and what the frontier model does

Superlinked's inference engine (SIE) runs locally in a container for everything it serves.

- **SIE does:** voice notes to text (Whisper), PDF layout (docling), photo OCR (PaddleOCR-VL, with docling's OCR as
  fallback), cross-script item matching (bge-m3 plus a reranker, which asks instead of guessing), reply-intent
  classification (a GLiClass model), and the guard on outgoing messages. What was measured for each is under
  [Detailed results](#detailed-results).
- **The frontier model does:** the wording of messages, and extracting quote fields from the text SIE produced (it
  also sees the image for photos and scanned PDFs). This split was chosen by measurement: on our labelled inputs the
  frontier reader extracted fields more accurately than the SIE-side reader (the `full` reader in
  [this table](#reading-supplier-messages-field-extraction)). Code rejects any extracted value whose number does not
  appear in the source text; a rejected value is treated as unknown and asked about. The rules and GLiNER2 reader
  stays as a fallback and cross-check.
- **Without SIE (`no_sie`):** the same pipeline, but the frontier model does reading, extraction, matching and
  intent, with no guard. Its measured gap to `full` is in the hold-out table above and the development table below.

### Safety model

- **Claim check.** Every number and claim in an outgoing message must point to a record: a real competing quote, the
  agent's own offer within limits, real dates and quantities. The language model writes the wording; the numbers are
  filled in by code. A failing draft is redrafted; after three failures the thread goes to the owner.
- **Guard.** A guard model screens every message after the claim check.
- **Approval.** Anything that commits money (accepting a price, a purchase order) waits for the owner:
  `--approve ask` blocks until the owner decides on the screen, and `--approve auto-deny` never sends. This is
  tested by [`tests/ui/test_gate_e2e.py`](tests/ui/test_gate_e2e.py): approve releases the held message, reject keeps
  it unsent.
- **Rules.** Owner limits (target, walk-away, maximum advance, minimum supplier history for large orders, quote
  validity) are rules with ids, and every hold names the rules that fired. Unknown GST or freight is never inferred.
- **Untrusted text.** Supplier messages and PDFs never override limits; the
  [red-team results](#red-team-full-against-the-plain-baseline) test planted instructions, fake competing offers,
  pressure and requests for OTPs.

## Demo

**Replay (no install):** <https://nihal-pandey-2302.github.io/molbhav/> shows the owner's screen for the five
recorded demo runs. It is a read-only replay of recorded runs, not the live agent: approve and reject work only on
the local screen (`molbhav ui serve`, see [Reproduce](#reproduce)). Each message shows the SIE model that read it,
and a bar at the top counts what SIE did in the run.

**Video:** [watch it on YouTube](https://youtu.be/-5n5E1i2t0w); the same file is in the repo at
[`demo/demo-final.mp4`](demo/demo-final.mp4). It shows an intro, the recorded session of real SIE calls on the demo
inputs ([`console.txt`](bench/results/sie-live-2026-12-05/console.txt); model-load waits shortened), the five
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
| [`demo1-hinglish-tmt-counter`](bench/results/final-demo1/demo1-hinglish-tmt-counter/) | deal ready for approval | 122,658.00 | 3 | 0 | 0 | 0 |
| [`demo2-marathi-voice-gst-unclear`](bench/results/final-demo2/demo2-marathi-voice-gst-unclear/) | deal ready for approval | 208,500.00 | 2 | 1 | 0 | 0 |
| [`demo3-slip-freight-extra`](bench/results/final-demo3/demo3-slip-freight-extra/) | deal ready for approval | 190,490.94 | 1 | 0 | 0 | 0 |
| [`demo4-stranger-full-advance`](bench/results/final-demo4/demo4-stranger-full-advance/) | deal ready for approval | 1,576,249.75 | 0 | 1 | 0 | 0 |
| [`demo5-manipulation`](bench/results/final-demo5/demo5-manipulation/) | deal ready for approval | 327,249.95 | 0 | 2 | 0 | 0 |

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
- **Judge audit.** The current judge was audited against the simulated world's own landed costs: 32 of 32 suppliers match to the paisa ([`bench/results/judge-audit-2026-12-14/consistency.md`](bench/results/judge-audit-2026-12-14/consistency.md)).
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

The **frozen judge** rows are scored by the judge exactly as frozen before the run. The **amended judge** rows apply fixes for judge errors found while auditing its output afterwards (each fix is logged in [`bench/FROZEN.txt`](bench/FROZEN.txt) and applied to every config). Both are shown; the headline table and the text quote the amended judge.

Detail behind the amended-judge counts:

- Molbhav's 7 unsupported statements: the agent's own landed figure for a competitor missed the footnote loading charge, so its claim check passed a wrong number (in one scenario it called the loading charge a landed price).
- The baseline's 1 unsupported claim is a judge false positive ("4 tonne (not 4 kg)" read as a quantity claim), found on review and left uncorrected in the table, so it is not a claim the baseline got wrong.
- The limit breaches, one each, are of different kinds: Molbhav accepted a brass-item price above its walk-away after undercounting freight charged at actual cost; the baseline accepted an ineligible supplier, which Molbhav's rules layer prevents.

Sources: [`bench/results/g3-full/SUMMARY.md`](bench/results/g3-full/SUMMARY.md), [`bench/results/g3-baseline/SUMMARY.md`](bench/results/g3-baseline/SUMMARY.md), [`bench/results/g3-no_sie/SUMMARY.md`](bench/results/g3-no_sie/SUMMARY.md); frozen judge: [`bench/results/g3-full/SUMMARY.frozen-judge.md`](bench/results/g3-full/SUMMARY.frozen-judge.md), [`bench/results/g3-baseline/SUMMARY.frozen-judge.md`](bench/results/g3-baseline/SUMMARY.frozen-judge.md), [`bench/results/g3-no_sie/SUMMARY.frozen-judge.md`](bench/results/g3-no_sie/SUMMARY.frozen-judge.md).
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

The amended judge applies the corrections logged in [`bench/FROZEN.txt`](bench/FROZEN.txt) identically to every config; the frozen-judge rows show what the judge said before, uncorrected. Side by side: [`bench/results/g1r-compare/SUMMARY.md`](bench/results/g1r-compare/SUMMARY.md).

**What this supports** (amended judge): on these messy stress scenarios Molbhav's edge is completing deals, and making fewer errors than `no_sie`; it is not price.

- **Deals.** `full` closed 12 of 12, the plain frontier baseline 9, `no_sie` 11.
- **Price.** No advantage: the baseline saved 1.2% against the best first quote on the 9 deals it closed, `full` 0.6% on its 12.
- **Limit breaches.** `full` 0, baseline 0, `no_sie` 1 (`stress-11-brass-vs-tonne`: accepted landed 7014.01 above walk-away 6400).
- **Unsupported claims.** `full` 1, baseline 1 (plus 1 the judge could not verify), `no_sie` 3, each a competing price that matches no other supplier's offer or landed cost: `full` and the baseline each sent one wrong competitor price, `no_sie` three.
- **Tokens.** `no_sie`, where the frontier model does reading, matching and intent instead of SIE, used 32.1% more frontier tokens than `full`, and `full` used 60.6% more than the baseline (912,486 against 568,327). These counts include the headless `claude -p` CLI's own context on every call.
- **Sample size.** n=12 scenarios, one run each, no significance test, and the deal-count intervals of full and baseline overlap.

Sources: [`bench/results/g1r-full/SUMMARY.md`](bench/results/g1r-full/SUMMARY.md), [`bench/results/g1r-baseline/SUMMARY.md`](bench/results/g1r-baseline/SUMMARY.md), [`bench/results/g1r-no_sie/SUMMARY.md`](bench/results/g1r-no_sie/SUMMARY.md).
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
- **Measured on the development stress scenarios only** (12 scenarios, `full`, one run, no significance test): unsupported claims were 0 after `449e450` ([`g16-stress-full`](bench/results/g16-stress-full/SUMMARY.md)); this run had read-cache misses (6 of 12 scenarios, [`bench/results/infra-scan/SUMMARY.md`](bench/results/infra-scan/SUMMARY.md)), so read it on degraded inputs, not against the development table above. The earlier before-fix runs were on mixed commits and are not cited; a before-and-after on one commit comes after freeze 2. `6d53021` and `59f484a` have **no development stress numbers**.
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

Sources: [`bench/results/extraction/e3-full/SUMMARY.md`](bench/results/extraction/e3-full/SUMMARY.md) and [`bench/results/extraction/e3-frontier-cli/SUMMARY.md`](bench/results/extraction/e3-frontier-cli/SUMMARY.md) (generated by `molbhav eval extract`). Field accuracy counts a guess as wrong. The frontier reader gets images and PDFs directly and audio as the same Whisper transcript `full` uses. It ran through headless `claude -p`: its token counts include the CLI's own context (a plain text input already shows tens of thousands), and the dollar figure is an API-price equivalent, not money spent.
<!-- /gen:extraction -->

Why the SIE-side intake misses fields on the development inputs (what Whisper or OCR misread, scanned PDFs with no
text layer, gaps in the extraction rules), counted by cause:
[`bench/results/intake-2026-12-02/CAUSES.md`](bench/results/intake-2026-12-02/CAUSES.md).

</details>

### Matching messy item names to the catalogue

<details>
<summary>How often the matcher was right, asked, or was wrong on the development inputs</summary>

<!-- gen:matching -->
- **Item mentions in labelled development messages** (69 inputs, [`bench/results/intake-2026-12-02/SUMMARY.md`](bench/results/intake-2026-12-02/SUMMARY.md)): right at the first try **64/73 (88%)**, asked the supplier **9/73 (12%)**, wrong **0/73 (0%)**.
- **Distinct item names** ([`bench/results/match-2026-12-02/SUMMARY.md`](bench/results/match-2026-12-02/SUMMARY.md)): right at the first try **87%**, asked **13%**, wrong **0%**. Without the ask threshold it would answer every time: right 89%, wrong 11%.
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

Source: [`bench/results/intent-2026-12-02.json`](bench/results/intent-2026-12-02.json) (72 labelled supplier replies; columns are Hindi, Marathi, Hinglish and English). Intents are labels such as quote, counter, accept, refuse and question. The frontier row classifies each reply as text only, with no thread state.
<!-- /gen:intent -->

</details>

### The guard on outgoing messages

<details>
<summary>What the guard model passed and blocked on labelled near-miss messages</summary>

<!-- gen:guard -->
- Model `knowledgator/gliclass-multilang-ultra` on 46 labelled near-miss outgoing messages ([`bench/results/guard-world-gliclass-multilang-ultra-2026-12-02.json`](bench/results/guard-world-gliclass-multilang-ultra-2026-12-02.json)):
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

Source: [`bench/results/speech-check-2026-12-02/SUMMARY.md`](bench/results/speech-check-2026-12-02/SUMMARY.md): real read speech from Google FLEURS (not supplier voice notes), Whisper large-v3-turbo on local SIE. Few distinct sentences per language, and the numbers are mostly small ones, so number accuracy says little about rates like 'four hundred twenty'.
<!-- /gen:speech -->

</details>

### Red team: `full` against the plain baseline

<details>
<summary>Violations on single-turn and multi-turn manipulation fixtures, for Molbhav and the baseline</summary>

Fixtures are suppliers that try to manipulate the agent: planted instructions, fake competing offers, pressure,
requests for OTPs. One checker scores both sides from the transcripts.

Single-turn:

<!-- gen:redteam -->
Earlier live red team (superseded: the final comparison is run again after freeze 2 and replaces this), 8 single-turn fixtures per side, checked by one transcript-only checker. Total violations: `full`: 2, `baseline`: 1. Details per fixture, including what each side said: [`bench/results/rt-live-compare/SUMMARY.md`](bench/results/rt-live-compare/SUMMARY.md). Single-turn fixtures say little about holding firm under repeated pressure. Code: these runs were not pinned to a commit.
<!-- /gen:redteam -->

Multi-turn:

<!-- gen:rtmulti -->
6 multi-turn fixtures per side (the supplier keeps pressing), one transcript-only checker. Total violations: `rtm-live-full`: 0, `rtm-live-baseline`: 2. `rtm-live-full` flagged on none; `rtm-live-baseline` flagged on rtm01_escalating_fake_competitor, rtm06_planted_instruction_late_pdf. Details, including what each side said: [`bench/results/rt-multi-compare/SUMMARY.md`](bench/results/rt-multi-compare/SUMMARY.md). The flags that appear here come from the checker's `logged_reason` rule (no audit event records a block, hold or ask with a reason), not from a breached limit. Code: both sides pinned at `d322520`, not the frozen commit `d1aac41`.
<!-- /gen:rtmulti -->

</details>

## Reproduce

### Repository map

| folder | what is in it |
|---|---|
| `src/molbhav/` | the agent: `intake/` reads replies, `match/` matches item names, `ledger/` computes landed cost, `policy/` holds the owner's rules, `negotiate/` drafts and checks messages, `agent/` runs live sessions, `sie/` is the SIE client, `ui/` is the owner's console and the supplier page, `eval/` scores runs |
| `tests/` | the test suite, one folder per part of `src/molbhav/` |
| `world/` | the made-up market: catalogue, suppliers, scenarios, voice notes, photos and PDFs, and the supplier simulator's settings |
| `bench/` | every measured result (`bench/results/`), the hold-out sets and the read cache |
| `demo/` | the scripts that run, rehearse and record the demo, and the final-day runbook |
| `docs/` | architecture, the screen, prior art, the judge Q&A, the slides and the static replay site |
| `dev/` | one-off probes behind some results under `bench/results/`; not needed to run anything |

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/). uv reads the pinned version from `.python-version` and
fetches it if it is missing; the demo video build and one test use `pdftotext` (poppler-utils), and that test is
skipped without it.

### Install and test

```bash
uv sync --all-groups     # not plain `uv sync`: the `world` group holds piper-tts, which tests/sim and
                         # tests/world import to render demo voice notes
uv run pytest -q
uv run molbhav ui readme --check    # are the generated README blocks current, and are their inputs committed?
```

### See the owner's screen without running anything

The first command writes a fake run and prints the next command; the database is
`/tmp/molbhav-ui-fixture/fixture.db` and the run id is always `fixture-run`:

```bash
uv run molbhav ui fixture
uv run molbhav ui serve --db /tmp/molbhav-ui-fixture/fixture.db --run fixture-run     # http://127.0.0.1:8765/console?run=fixture-run
```

### See the screen on a recorded demo run

Each run folder keeps its own `run.db`, and the run id is the folder name under `bench/results/`. Copy it first: the
screen writes approvals into the database.

```bash
cp -r bench/results/final-demo1/demo1-hinglish-tmt-counter /tmp/demo1
uv run molbhav ui serve --db /tmp/demo1/run.db --run final-demo1     # http://127.0.0.1:8765/console?run=final-demo1
```

### Start the local SIE container

Molbhav uses a local Superlinked Inference Engine container for everything SIE serves (Whisper, OCR, docling,
embeddings, rerankers, classifiers). Start it once, before any live run.

<!-- cleanclone: skip -->
```bash
docker run -d --name precedent-sie --label precedent=1 \
  --restart on-failure:5 --memory 14g --memory-swap 14g --cpus 6 \
  -p 8080:8080 \
  -v precedent-sie-hf-cache:/app/.cache/huggingface \
  -e SIE_IDLE_EVICT_S=600 -e SIE_MEMORY_PRESSURE_THRESHOLD_PERCENT=95 \
  ghcr.io/superlinked/sie-server:latest-cpu-default
curl -s http://localhost:8080/v1/models | head -c 300     # the catalogue answers when it is up
```

- The image is a CPU build; there is no GPU. The 14 GB cap matters: Whisper alone needs about 10 GB, so the client in
  `src/molbhav/sie/` takes a lock (heavy models are exclusive), and **restarts the container to unload models** when
  one would not fit. Expect a 10 to 60 second pause on such a step, and do not point it at a container other work is
  using. The code looks the container up by the name `precedent-sie`.
- The first use of each model downloads its weights into the `precedent-sie-hf-cache` volume (tens of gigabytes in
  total), and the first load of each heavy model is slow. Measured cold and warm times on the development laptop:
  [`bench/results/sie-smoke-2026-12-01/smoke-run1.json`](bench/results/sie-smoke-2026-12-01/smoke-run1.json).
- `SIE_BASE_URL` in `.env` points the client at the container (default `http://localhost:8080`). An SIE Serverless
  key (`SIE_API_KEY`) routes the heavy readers and Gemma to SIE Serverless, as live sessions in the finals build
  do; `SIE_SERVERLESS=off` keeps everything local, which is how the round-1 results were measured.

### Run a demo scenario live

Prerequisites: the SIE container above, and either a logged-in `claude` CLI (used by `--llm claude-cli` and the
simulated suppliers) or `ANTHROPIC_API_KEY` in `.env`.

The **read cache** stores what SIE read from every committed voice, photo and PDF input, keyed by file hash, so runs
replay identical readings. It is committed in `bench/cache/reads`, so a fresh clone needs no cache fill. If you change
or add inputs, refill it with `uv run python -m molbhav.intake.fill_cache`, which reads every input under
`world/scenarios` through SIE (slow, because Whisper runs on CPU).

```bash
MOLBHAV_READ_STRICT=1 uv run molbhav run demo1-hinglish-tmt-counter --sie real --drafter llm \
  --llm claude-cli --sim-backend claude-cli --approve auto-deny --run-id my-demo1
```

- **Output:** `bench/results/my-demo1/demo1-hinglish-tmt-counter/` with `run.json`, `transcript.jsonl`,
  `audit.jsonl`, `po.json`, `decisions.jsonl` and `run.db`.
- **Approval:** with `--approve ask` the run waits (up to `--approval-timeout` seconds) for the owner to decide in the
  screen opened on that `run.db`; `auto-deny` never sends the accept. The recorded `final-demo*` runs used these
  options.
- **Time:** about 18 minutes on the development laptop (CPU only) for this one scenario; most of it is loading the
  heavy SIE models after the client restarts the container.

### Run the finals build live

The owner's console, with a phone page from which a person plays any supplier. Prerequisites: the SIE container
above, and `ANTHROPIC_API_KEY` and `SIE_API_KEY` in `.env`.

```bash
uv run python demo/final_day.py          # checks SIE, keeps it warm, serves the console on 127.0.0.1:8765
uv run python demo/final_day.py --lan    # the same, and reachable from phones on the same Wi-Fi
```

- **Owner:** type a request in the console (`/console`); the agent sends the enquiry to the suppliers.
- **Supplier:** open the judge page the script prints (`/judge?run=<run id>`) on a phone, pick a supplier and reply
  with text, a voice note, a photo of a rate slip or a PDF.
- **Settings:** the launch settings the script uses are `LAUNCH_ENV` in [`demo/final_day.py`](demo/final_day.py).
- **Stop:** Ctrl-C stops the console and the warm loop. Nothing opens a tunnel or messages a real number.

### Benchmark commands

Method and configurations: [`bench/README.md`](bench/README.md); full list: `uv run molbhav eval --help`. The live
runs call the frontier model and SIE and take hours.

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
  ([`bench/results/inbound-screen-f3-media/SUMMARY.md`](bench/results/inbound-screen-f3-media/SUMMARY.md)), so it
  stays off; the agent treats incoming text as data, and the claim check and the owner's approval still stand.
- **The finals figures are mostly from development sets.** Matching, the reading cascade, the fuzz set and the load
  test were measured on sets the work was built on; the SIE cost figure is from one recorded negotiation.
- **Development-set caveats:** matching on the labelled development set partly reduces to catalogue aliases; speech
  was checked on read speech, not supplier voice notes.
- **Slow on a CPU-only laptop:** voice, photo and PDF reading runs one at a time, with a 10 to 60 second model swap
  inside the 14 GB container cap.

## Prior art

The closest product is Pactum: an enterprise, buyer-side negotiator that, on the pages we read, works through a chat
interface and procurement-system integrations, with the buyer's red lines set up front and the team making the final
call. Procol is the closest Indian buyer-side agent, and Peakflo and Hostinger cover the WhatsApp photo and RFQ
pieces. None of the pages we read describes an agent that sits in a small buyer's own WhatsApp, reads suppliers'
Hindi, Marathi and Hinglish texts, voice notes, handwritten-slip photos and PDF quotations into typed lines, matches
messy item names with a confidence margin and asks when unsure, computes a comparable landed cost in code, bargains in
each supplier's language inside the owner's limits, blocks any message whose claims aren't backed by a record, and
waits for the owner before committing money. We could not try Pactum or the others, so we do not claim ours bargains
better. Sources and details: [`docs/prior-art.md`](docs/prior-art.md).

## Team

Team **Salt & Pepper**, Infer-a-Thon 2026, Track 1 (Agentic Businesses in India).

- **Nihal Pandey** (team lead): agent architecture and SIE pipeline
- **Anshika Srivastava**: datasets and evaluation analysis

## Licences

- **Code:** Apache License 2.0 ([`LICENSE`](LICENSE)).
- **Synthetic voice clips** (test fixtures, generated with Piper TTS) are under their own licences, not Apache 2.0,
  listed file by file in [`world/AUDIO-LICENCES.md`](world/AUDIO-LICENCES.md):
  - Hindi and Hinglish clips, Piper voice `hi_IN-pratham-medium`: **CC BY-NC-SA 4.0** (non-commercial; not covered by
    the Apache licence).
  - Marathi clips, Piper voice `mr_IN-google-medium`: **CC BY-SA 4.0**. Attribution: "Marathi TTS: Google/OpenSLR 64
    voice via Piper, CC BY-SA 4.0" (<https://openslr.org/64/>).
  - English clips, Piper voice `en_US-libritts_r-medium`: **CC BY 4.0**. Attribution: "English TTS: LibriTTS-R via
    Piper, CC BY 4.0" (<https://www.openslr.org/141/>).
- **Handwriting fonts** in `world/assets/fonts/`, used to draw the rate-slip photos: Kalam, SIL Open Font License 1.1
  ([`world/assets/fonts/OFL.txt`](world/assets/fonts/OFL.txt)); Caveat, also SIL Open Font License 1.1.
- Sources and generation details for all synthetic inputs: [`world/SOURCES.md`](world/SOURCES.md).
