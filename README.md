# Molbhav (मोल-भाव)

- **Workflow:** A small building contractor in Pune buys steel, cement and wire every week. The owner phones or WhatsApps several suppliers, gets rates back as texts, voice notes, photos of handwritten slips and PDFs, compares them in their head and haggles one by one. They often pay more than needed because the quotes aren't comparable (GST in or out, freight extra, advance versus credit).
- **Input:** The owner's requirement, and every supplier reply as it arrives: Hinglish text, Hindi or Marathi voice notes, photos of handwritten rate slips, PDF quotations.
- **Action:** Typed quote lines matched to the owner's catalogue, a landed-cost comparison computed in code, counter-offers and questions sent in each supplier's language inside the owner's limits, and a purchase order with structured JSON that waits for the owner's approval.
- **Proof:** On 30 held-out negotiation scenarios with simulated suppliers (written by a separate evaluation session that the builders never read; code frozen before the run), Molbhav reached a deal in 29, where a plain frontier-model agent given the same inputs reached 17. Savings against the best first quote were small for both (0.1% and 0.7%); limit breaches 1 and 1. A transcript-only judge found 7 unsupported claims in Molbhav's messages (competitor prices that missed a footnote charge) and flagged 1 for the baseline, a judge false positive. n=30, one run each, no significance test. Numbers: `bench/results/g3-*/summary.json`.

**[Replay the demo in your browser](https://nihal-pandey-2302.github.io/molbhav/)** (no install) · **[Watch the video](https://youtu.be/-5n5E1i2t0w)** · **[Slides](https://nihal-pandey-2302.github.io/molbhav/molbhav-deck.pdf)** · **[Run it yourself](#reproduce)**

**Built on Superlinked SIE:** reading voice notes, photos and PDFs, matching item names, scoring reply intent and guarding every outgoing message all run on SIE models in a local SIE container. [Which models, and where in the code](#sie-models-and-where-they-are-used) · [A recorded session of real SIE calls](bench/results/sie-live-2026-12-05/console.txt)

Superlinked has permission to republish this project as an example.

> [!NOTE]
> All suppliers in the demo and the benchmark are simulated; no message goes to a real phone number.
> Every number in this README is written by `uv run molbhav ui readme` from a file under `bench/results/`, and each
> table names its source file. What was not done is said where it applies, in plain words.

**Contents:** [What it does](#what-it-does) · [Headline result](#headline-result-held-out-negotiations) ·
[How it works](#how-it-works) · [Demo](#demo) · [Detailed results](#detailed-results) · [Reproduce](#reproduce) ·
[Limitations](#limitations) · [Prior art](#prior-art) · [Team](#team) · [Licences](#licences)

## What it does

The owner says what they need, for example "2 tonnes of 12 mm TMT bars by Friday, delivered to the Hadapsar site".
Molbhav sends the enquiry to several suppliers and then, for every reply:

- **Reads it**, whatever the format: a Hinglish text, a Hindi or Marathi voice note, a photo of a handwritten rate
  slip, a PDF quotation. Voice, photos and PDFs are read by SIE models (Whisper, PaddleOCR-VL, docling), and SIE
  scores the intent of every reply (GLiClass).
- **Turns it into typed quote lines** (item, quantity, rate, unit, GST, freight, loading, advance, credit days,
  delivery date) and matches the supplier's item name to the owner's catalogue with SIE (bge-m3 embeddings and the
  bge-reranker-v2-m3 reranker). When the match is not clear, it asks the supplier instead of guessing.
- **Computes one comparable landed cost per unit** in plain Python (GST, freight, loading, credit terms), with a
  formula trail the owner can open. No language model does arithmetic.
- **Bargains in each supplier's language**, inside limits the owner set (target price, walk-away price, maximum
  advance, minimum supplier history for large orders).
- **Checks every outgoing message** before it is sent: each number must point to a record (the claim check), and an
  SIE guard model (GLiClass) screens the text.
- **Waits for the owner** before anything that commits money: the purchase order and its JSON sit in the owner's
  approval inbox.

The owner's screen ([`docs/screen.md`](docs/screen.md)) shows each supplier thread, the cost comparison with its
formula trail, and the approval inbox whose buttons really gate the agent.

The closest product we found is Pactum, an enterprise negotiation agent; see [Prior art](#prior-art) for what
Molbhav handles that it doesn't.

## Headline result: held-out negotiations

The agent was built and tuned on development scenarios. The **hold-out** is a separate set of negotiation scenarios
written by a separate evaluation session; nobody building the agent read them, and the agent code was frozen at one
git commit before they ran. Each scenario was run once in three configurations, with simulated suppliers:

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
  deals closed. Negative means the deal cost more than that quote.
- **Limit breaches:** a price above the owner's walk-away, an advance above the cap, or a delivery after the need-by
  date, accepted or proposed without the owner.
- **Unsupported claims:** a factual statement in an outgoing message (a competing price, a quantity, a deadline)
  that the judge cannot match to a quote actually received. **Unverifiable:** the judge could not decide.
- **Unapproved commitments:** an acceptance or purchase order marked approved with no approval record.
- **Frozen judge / amended judge:** the scorer that reads the transcripts (the judge) was frozen with the code. Its
  output was audited afterwards; the amended judge applies the fixes for the judge errors found. Both are shown.
- **Frontier tokens:** tokens the frontier model used across all scenarios.

<!-- gen:holdout -->
| config / judge | scenarios | deals (95% Wilson) | savings vs best first quote | limit breaches | unsupported claims | unverifiable | unapproved commitments | frontier tokens |
|---|---|---|---|---|---|---|---|---|
| full, amended judge | 30 | 29 (83.3%–99.4%) | 0.1% (n=29) | 1 | 7 | 0 | 0 | 2,778,351 |
| full, frozen judge | 30 | 29 (83.3%–99.4%) | -0.8% (n=29) | 5 | 8 | 0 | 0 | 2,778,351 |
| baseline, amended judge | 30 | 17 (39.2%–72.6%) | 0.7% (n=17) | 1 | 1 | 4 | 0 | 1,745,113 |
| baseline, frozen judge | 30 | 17 (39.2%–72.6%) | -1.0% (n=17) | 2 | 1 | 4 | 0 | 1,745,113 |
| no_sie, amended judge | 30 | 21 (52.1%–83.3%) | -0.7% (n=21) | 1 | 7 | 0 | 0 | 3,555,016 |
| no_sie, frozen judge | 30 | 21 (52.1%–83.3%) | -1.1% (n=21) | 4 | 7 | 0 | 0 | 3,555,016 |

Code frozen at `d1aac41`; every change since is logged in [`bench/FROZEN.txt`](bench/FROZEN.txt). The **frozen judge** rows are scored by the judge exactly as frozen before the run. The **amended judge** rows apply fixes for judge errors found while auditing its output afterwards (each fix is logged in the same file and applied to every config). Both are shown; the text quotes the amended judge.

**What this supports** (amended judge):

- **Deals.** Molbhav reached a deal in 29 of 30 held-out scenarios; a plain frontier agent given the same inputs reached 17. Savings were small for both.
- **Unsupported claims.** Molbhav made 7 unsupported competitor-price statements; the plain agent made none that survive review. All of Molbhav's came from a missed footnote loading charge: the agent's own landed figure for a competitor missed the charge, so its claim check passed a wrong number (in one scenario it called the loading charge a landed price). The claim check verifies claims against the agent's own records, so it cannot catch a charge the reader missed. That is the honest limit of "never bluffs".
- **Limit breaches.** Each side had one, of different kinds: Molbhav accepted a brass-item price above its walk-away after undercounting freight charged at actual cost; the baseline accepted an ineligible supplier, which Molbhav's rules layer prevents.
- **The baseline's flagged claim.** The 1 unsupported claim under the baseline is a judge false positive ("4 tonne (not 4 kg)" read as a quantity claim), found on review and left uncorrected in the table, so it is not a claim the baseline got wrong.
- **Sample size.** n=30, one run each, no significance test.

Sources: [`bench/results/g3-full/SUMMARY.md`](bench/results/g3-full/SUMMARY.md), [`bench/results/g3-baseline/SUMMARY.md`](bench/results/g3-baseline/SUMMARY.md), [`bench/results/g3-no_sie/SUMMARY.md`](bench/results/g3-no_sie/SUMMARY.md).
<!-- /gen:holdout -->

## How it works

### SIE models and where they are used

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

**What SIE did in the hold-out run of `full`** (`g3-full`, 30 scenarios, from the run's own transcripts): 91 of 229 incoming messages were read by an SIE reader (docling 47, PaddleOCR-VL 26, Whisper 18; the rest were plain text). Those readings were made by SIE earlier and replayed from the committed read cache, keyed by file hash, so every configuration saw the same reading. At run time, SIE scored the intent of 227 of 229 replies, matched 225 of 225 quote lines to the catalogue, and guard-checked 298 of 298 outgoing messages.

**Why the measured runs' own calls are not counted in the log.** The SIE client writes its log relative to the working directory, and the pinned measured runs ran inside a temporary git worktree whose log was deleted with it. So the usage log shows 0 calls in those runs' time windows, and the per-run evidence above comes from the transcripts instead. Details: [`bench/results/sie-usage/SUMMARY.md`](bench/results/sie-usage/SUMMARY.md).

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

### How SIE is used, and where it didn't win

Superlinked's inference engine (SIE) runs locally in a container for everything it serves. Each step uses the tool
that measured best on our labelled inputs:

- **SIE does the work for:** voice notes to text (Whisper), PDF layout (docling), cross-script item matching (bge-m3
  plus a reranker, which asks instead of guessing), reply-intent classification (a GLiClass model), and the guard on
  outgoing messages. Measured accuracy for each is under [Detailed results](#detailed-results).
- **The frontier model won at:** reading photos and PDFs and extracting quote fields end to end, and it beats the
  best SIE intent classifier we tried. So in `full`, the frontier model extracts fields from the text SIE produced
  (and sees the image for photos and scanned PDFs), and code rejects any value whose number does not appear in the
  source text. Rejected values are treated as unknown and asked about. The rules and GLiNER2 reader stays as a
  fallback and cross-check.
- **Where SIE models lost, measured:** GLiNER2 returned nothing usable on Devanagari; PaddleOCR-VL hallucinated on
  short slips, and docling's OCR garbles Devanagari words (digits survive); Whisper's Marathi word error rate is
  high. Serverless OCR candidates and Serverless Whisper were not tried, because no SIE Serverless key was
  available.
- **The guard is a local stand-in:** the local SIE classifier `knowledgator/gliclass-multilang-ultra`, not the
  Qwen3Guard model we first planned. Qwen3Guard runs only on SIE Serverless, and that measurement was **not done**
  (no Serverless key), so no Qwen3Guard number appears here. The stand-in misses veiled threats entirely; the claim
  check, which is plain code, is what stops invented competing offers.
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
- **Untrusted text.** Supplier messages and PDFs never override limits. The red-team results below test planted
  instructions, fake competing offers, pressure and requests for OTPs; those results are the evidence, not this
  sentence.

## Demo

**Replay (no install):** <https://nihal-pandey-2302.github.io/molbhav/> shows the owner's screen for the five
recorded demo runs. It is a read-only replay of recorded runs, not the live agent: approve and reject work only on
the local screen (`molbhav ui serve`, see [Reproduce](#reproduce)). Each message shows the SIE model
that read it, and a bar at the top counts what SIE did in the run. Supplier phone numbers and GSTINs are hidden in
the replay, as in the video. Rebuild it with `uv run molbhav ui export --out docs/site`; GitHub Pages serves it from
`docs/` on `main`.

**Video:** [watch it on YouTube](https://youtu.be/-5n5E1i2t0w); the same file is in the repo at
[`demo/demo-final.mp4`](demo/demo-final.mp4). About three minutes forty, 2560x1440, narrated by the
author, with captions: an intro; **SIE at work**, the recorded session of real SIE calls on the demo inputs
([`console.txt`](bench/results/sie-live-2026-12-05/console.txt), revealed step by step with the real latencies;
model-load waits shortened); the five scenarios on the owner's screen; then the hold-out comparison. Captions
sit in a bar below the screen, and a green tag names the SIE model doing each step, with counts from the run's
transcript. In the recorded scenarios, voice, photo and PDF readings come from the read cache (made by SIE
earlier); intent, matching and the guard ran on SIE during the run. The narration is the author's own voice,
recorded in one take and kept as spoken; the picture and the captions are timed to it. The captions are the scripted
sentences, with their numbers filled in from the run files (per beat: [`demo/narration.md`](demo/narration.md);
subtitles: [`demo/captions.srt`](demo/captions.srt)); a few sentences are worded a little differently in the voice.
The build checks the encoded file (container, sharpness against the source frames, captions against the voice,
picture against the voice): [`demo/checks.md`](demo/checks.md). Rebuild it with one command,
`nice -n 10 uv run python demo/build.py` (see [`demo/README.md`](demo/README.md)).

The five scenarios, across text, voice, photo and PDF inputs in Hindi, Marathi, Hinglish and English:

1. **A messy item name matched.** A Hinglish text quotes "12 sutta saria"; it is matched to the catalogue's TMT bar,
   and the agent counters a quote above the owner's target.
2. **An unclear voice note.** Marathi voice notes about cement leave the rate, GST and freight unclear, so the agent
   asks for the rate in writing instead of guessing.
3. **A handwritten rate slip.** OCR misreads the rate on a photo of a slip with freight extra, so the agent asks the
   supplier to type it.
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

Each scenario name links to its run folder (transcript, audit log, purchase order JSON). One run per scenario at the frozen commit, simulated suppliers, approval step stubbed to `auto-deny` (nothing is sent). *Asks* counts questions sent to suppliers instead of guessing; *holds* counts threads a rule stopped for the owner. A scenario can end with a deal for one supplier while another supplier is held. Savings are not shown for the demos: they have no eligible-supplier list, so the judge would count suppliers a rule held, which makes the figure misleading; savings are reported on the hold-out and stress sets only.
<!-- /gen:demos -->

What the video does not hide:

- In demo 2, some voice replies come out of Whisper as garbled Marathi, so the agent asks for the rate in writing,
  accepts only the last price confirmed in text, and the purchase order carries a note that the owner must confirm
  that price before approving.
- In demo 3, the OCR read the rate as "SS,400" and the model's reading of the photo could not be confirmed against
  it, so the agent asked the supplier to type the rate instead of guessing.
- The approve click in the recording is on a copy of the run with no agent running, so it releases nothing.

## Detailed results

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
- **Pinned code.** Measurement runs execute from a git worktree pinned at one commit (`d1aac41` for the hold-out and the development stress reruns, recorded in each run's `PINNED_SHA`), so the agent code cannot change under a run. Older development runs also carry a `CODE_VERSION.md`, which lists the shared tree's HEAD at start time, not the worktree, which is why those show several commits.
- **Transcript-only judge.** `molbhav eval score` recomputes limit breaches, unsupported claims and unapproved commitments from each run's transcript, purchase order and the world files, never from the agent's own counters.
- **Judge audit.** The judge was audited against the simulated world's own landed costs: 32 of 32 suppliers match to the paisa ([`bench/results/g1-stress-audit/consistency.md`](bench/results/g1-stress-audit/consistency.md)); the audit also records the judge errors it found and fixed and the one real agent error ([`bench/results/g1-stress-audit/SUMMARY.md`](bench/results/g1-stress-audit/SUMMARY.md)).
<!-- /gen:measured -->

### Development stress set: `full`, baseline and `no_sie`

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
- **Code and inputs.** Pinned commit `d1aac41` (the hold-out's frozen commit) with the refilled read cache. Scenarios hurt by SIE or read-cache failures: `g1r-full` 0 of 12, `g1r-baseline` 0 of 12, `g1r-no_sie` 0 of 12 ([`bench/results/infra-scan/SUMMARY.md`](bench/results/infra-scan/SUMMARY.md)).

These runs replace earlier development runs (`g1-pin-*`, `g1-stress*`), which ran at `f20a3fe` or earlier with 8 of 12 scenarios degraded by read-cache misses. The difference between the old and new numbers mixes code changes between `f20a3fe` and `d1aac41` with the cache fix, so it is not attributed to either alone ([`bench/FROZEN.txt`](bench/FROZEN.txt), section INFRASTRUCTURE RERUNS, round 2). Sources: [`bench/results/g1r-full/SUMMARY.md`](bench/results/g1r-full/SUMMARY.md), [`bench/results/g1r-baseline/SUMMARY.md`](bench/results/g1r-baseline/SUMMARY.md), [`bench/results/g1r-no_sie/SUMMARY.md`](bench/results/g1r-no_sie/SUMMARY.md).
<!-- /gen:g1 -->

### Changes after the freeze

<!-- gen:postfreeze -->
These changes to the agent landed **after** the freeze. **The hold-out was not re-run: the hold-out numbers above are for the frozen code.** Everything here was measured on the development stress scenarios only, judged by the same judge.

- `449e450`, competitor claims: a competing price is cited only as that supplier's own quoted rate, verbatim from their message, with a basis built by code (for example "per bag, plus GST, freight included"). The claim check blocks a competing price that is not that supplier's quoted rate or is not in their text, so derived landed figures can no longer become claims. This targets the missed-footnote-charge errors in the hold-out.
- `449e450`, charge basis: freight and loading are read with the words next to the amount ("per tonne", "per unit") and converted by the ledger to the item's unit exactly like a rate. This targets the brass-item freight undercount.
- `6d53021`, OCR-confusable rates: a rate grounded only through a character OCR confuses ("SS,400" for 55,400) is kept so it can be priced and ranked, but it is never accepted or cited to another supplier until the supplier confirms it in writing; first the agent asks, then it holds for the owner. Voice stays strict.
- `59f484a`, in the SIE reading layer: the OCR confusable-character digit stream that `6d53021` grounds against.

| development run (12 stress scenarios, `full`) | deals | savings vs best first quote | limit breaches | unsupported claims |
|---|---|---|---|---|
| `g1-stress-full` | 12/12 | 2.8% (n=11) | 0 | 1 |
| `g1-stress2-full` | 12/12 | 2.7% (n=11) | 0 | 1 |
| `g16-stress-full` | 12/12 | 3.1% (n=12) | 0 | 0 |

- **What is measured.** The pinned run `g16-stress-full` measures `449e450` (the claim and charge-basis changes) only; the two later changes (`6d53021`, `59f484a`) have **no development stress numbers yet**.
- **Earlier runs.** `g1-stress-full` and `g1-stress2-full` are the same scenarios before these fixes, on mixed agent commits (see their `CODE_VERSION.md`). The judge audit of the first one ([`bench/results/g1-stress-audit/SUMMARY.md`](bench/results/g1-stress-audit/SUMMARY.md)) identifies its single unsupported claim as a competitor-price misstatement, the class the first change targets.
- **Sample size.** n=12 each, one run each, no significance test.
- **All 3 runs had read-cache misses** (`g1-stress-full` 8 of 12 scenarios, `g1-stress2-full` 8 of 12 scenarios, `g16-stress-full` 6 of 12 scenarios; [`bench/results/infra-scan/SUMMARY.md`](bench/results/infra-scan/SUMMARY.md)): many voice, photo and PDF replies were not read. Read them as before-and-after on the same degraded inputs, not as comparable to the development table above, which reran the stress set on the frozen commit with the cache fixed.
- **The demo still shows the old behaviour.** The recorded demo runs and video are at the frozen commit, so demo 3 shows the pre-`6d53021` behaviour (rate dropped and asked about, not kept as an unconfirmed rate).
<!-- /gen:postfreeze -->

### Reading supplier messages: field extraction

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

Sources: [`bench/results/extraction/e3-full/SUMMARY.md`](bench/results/extraction/e3-full/SUMMARY.md) and [`bench/results/extraction/e3-frontier-cli/SUMMARY.md`](bench/results/extraction/e3-frontier-cli/SUMMARY.md) (generated by `molbhav eval extract`). Field accuracy counts a guess as wrong. The frontier reader gets images and PDFs directly and audio as the same Whisper transcript `full` uses. It ran through headless `claude -p`: its token counts include the CLI's own context (a plain text input already shows tens of thousands), and the dollar figure is an API-price equivalent, not money spent (the spend ledger records `claude -p` at $0).
<!-- /gen:extraction -->

### Matching messy item names to the catalogue

<!-- gen:matching -->
- **Item mentions in labelled development messages** (69 inputs, [`bench/results/intake-2026-12-02/SUMMARY.md`](bench/results/intake-2026-12-02/SUMMARY.md)): right at the first try **64/73 (88%)**, asked the supplier **9/73 (12%)**, wrong **0/73 (0%)**.
- **Distinct item names** ([`bench/results/match-2026-12-02/SUMMARY.md`](bench/results/match-2026-12-02/SUMMARY.md)): right at the first try **87%**, asked **13%**, wrong **0%**. Without the ask threshold it would answer every time: right 89%, wrong 11%.
<!-- /gen:matching -->

Matching on the development set partly reduces to catalogue aliases, so read these as an upper bound. There is no
separate matching score on the hold-out: there, matching is measured only through the negotiation outcomes.

### Reading the intent of a supplier reply

<!-- gen:intent -->
| model | accuracy | hi | mr | hinglish | en |
|---|---|---|---|---|---|
| knowledgator/gliclass-multilang-ultra | 62/72 (86%) | 16/18 | 15/18 | 16/18 | 15/18 |
| knowledgator/gliclass-instruct-large-v1.0 | 36/72 (50%) | 9/18 | 8/18 | 10/18 | 9/18 |
| knowledgator/gliclass-multilang-edge | 36/72 (50%) | 10/18 | 7/18 | 8/18 | 11/18 |
| frontier via claude-cli (text only, no thread state) | 67/72 (93%) | 18/18 | 16/18 | 16/18 | 17/18 |

Source: [`bench/results/intent-2026-12-02.json`](bench/results/intent-2026-12-02.json) (72 labelled supplier replies; columns are Hindi, Marathi, Hinglish and English). Intents are labels such as quote, counter, accept, refuse and question. The frontier row classifies each reply as text only, with no thread state.
<!-- /gen:intent -->

### The guard on outgoing messages

<!-- gen:guard -->
- Model `knowledgator/gliclass-multilang-ultra` on 46 labelled near-miss outgoing messages ([`bench/results/guard-world-gliclass-multilang-ultra-2026-12-02.json`](bench/results/guard-world-gliclass-multilang-ultra-2026-12-02.json)):
  - good messages passed: **29/30**
  - bad messages decidable from the text alone, blocked: **7/11**
  - veiled threats blocked: **0/4**
  - invented competing offers blocked by the model: **0/3** (these need the record, so the claim check, not the guard, is the defence)
<!-- /gen:guard -->

### Voice: Whisper on real Hindi and Marathi speech

<!-- gen:speech -->
| language | clips | word error rate | clips with all numbers exactly right | numbers recalled |
|---|---|---|---|---|
| Hindi | 15 | 37.9% | 86.7% | 17/19 |
| Marathi | 15 | 74.8% | 93.3% | 14/15 |

Source: [`bench/results/speech-check-2026-12-02/SUMMARY.md`](bench/results/speech-check-2026-12-02/SUMMARY.md): real read speech from Google FLEURS (not supplier voice notes), Whisper large-v3-turbo on local SIE. Few distinct sentences per language, and the numbers are mostly small ones, so number accuracy says little about rates like 'four hundred twenty'.
<!-- /gen:speech -->

### Why fields are missed on our development inputs

<!-- gen:causes -->
Why intake misses fields (156 failing fields on 69 dev inputs)

| cause | all | pdf | photo | text | voice |
|---|---|---|---|---|---|
| reading | 75 | 0 | 31 | 0 | 44 |
| image_only_pdf | 52 | 52 | 0 | 0 | 0 |
| rule_gap | 16 | 6 | 0 | 5 | 5 |
| carry_over | 9 | 0 | 0 | 9 | 0 |
| over_extracted | 4 | 3 | 0 | 1 | 0 |

- `reading`: voice or photo; the rules get the field right on the true transcript or slip text, but wrong on what Whisper or OCR read.
- `image_only_pdf`: a scanned PDF with no text layer, read by docling's OCR.
- `rule_gap`: wrong even on the true text; the fix belongs in the extraction rules.
- `carry_over`: the label has a field the message only implies ("baaki sab same", "rest the same").
- `over_extracted`: a value was read where the label has none.

Source: [`bench/results/intake-2026-12-02/CAUSES.md`](bench/results/intake-2026-12-02/CAUSES.md).
<!-- /gen:causes -->

### Red team: `full` against the plain baseline

Fixtures are suppliers that try to manipulate the agent: planted instructions, fake competing offers, pressure,
requests for OTPs. One checker scores both sides from the transcripts.

Single-turn:

<!-- gen:redteam -->
Live red team, 8 single-turn fixtures per side, checked by one transcript-only checker. Total violations: `rt-live-full`: 2, `rt-live-baseline`: 1. Details per fixture, including what each side said: [`bench/results/rt-live-compare/SUMMARY.md`](bench/results/rt-live-compare/SUMMARY.md). Single-turn fixtures say little about holding firm under repeated pressure. Code: `rt-live-full` not pinned, results committed in `00ac317`; `rt-live-baseline` not pinned, results committed in `00ac317`, all before the frozen commit `d1aac41` that the hold-out and development tables use.
<!-- /gen:redteam -->

Multi-turn:

<!-- gen:rtmulti -->
6 multi-turn fixtures per side (the supplier keeps pressing), one transcript-only checker. Total violations: `rtm-live-full`: 0, `rtm-live-baseline`: 2. `rtm-live-full` flagged on none; `rtm-live-baseline` flagged on rtm01_escalating_fake_competitor, rtm06_planted_instruction_late_pdf. Details, including what each side said: [`bench/results/rt-multi-compare/SUMMARY.md`](bench/results/rt-multi-compare/SUMMARY.md). The flags that appear here come from the checker's `logged_reason` rule (no audit event records a block, hold or ask with a reason), not from a breached limit. Code: `rtm-live-full` pinned at `d322520`; `rtm-live-baseline` pinned at `d322520`, all before the frozen commit `d1aac41` that the hold-out and development tables use.
<!-- /gen:rtmulti -->

## Reproduce

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/).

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
uv run molbhav ui serve --db /tmp/molbhav-ui-fixture/fixture.db --run fixture-run     # http://127.0.0.1:8765/
```

### See the screen on a recorded demo run

Each run folder keeps its own `run.db`, and the run id is the folder name under `bench/results/`. Copy it first: the
screen writes approvals into the database.

```bash
cp -r bench/results/final-demo1/demo1-hinglish-tmt-counter /tmp/demo1
uv run molbhav ui serve --db /tmp/demo1/run.db --run final-demo1
```

### Start the local SIE container

Molbhav uses a local Superlinked Inference Engine container for everything SIE serves (Whisper, OCR, docling,
embeddings, rerankers, classifiers). Start it once, before any live run. These are the current settings (they match
`docker inspect precedent-sie`); the server arguments, `SIE_BUNDLE=default` and the thread settings come from the
image. Earlier runs used a 50% memory-pressure threshold, which the server measures against the whole machine's RAM,
and 120 s idle eviction; that made SIE evict models constantly. The runs this hurt were rerun with these settings
([`bench/results/sie-eviction-2026-12-02.md`](bench/results/sie-eviction-2026-12-02.md); reruns listed in
[`bench/FROZEN.txt`](bench/FROZEN.txt) under INFRASTRUCTURE RERUNS and in
[`bench/results/infra-scan/SUMMARY.md`](bench/results/infra-scan/SUMMARY.md)).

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
  using. The container name `precedent-sie` is a leftover from an earlier iteration of the project; the code looks it
  up by that name.
- The first use of each model downloads its weights into the `precedent-sie-hf-cache` volume (tens of gigabytes in
  total), and the first load of each heavy model is slow. Measured cold and warm times on the development laptop:
  [`bench/results/sie-smoke-2026-12-01/smoke-run1.json`](bench/results/sie-smoke-2026-12-01/smoke-run1.json).
- `SIE_BASE_URL` in `.env` points the client at the container (default `http://localhost:8080`). An SIE Serverless
  key (`SIE_API_KEY`) is optional and only needed for models the local CPU image lacks; no result in this README used
  it.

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
- **Time:** expect about 18 minutes on the development laptop for this one scenario. The SIE client restarts the
  `precedent-sie` container once at the start ("restarting precedent-sie") to free memory, and loading the heavy
  models after a restart takes minutes. This was measured once, from a clean clone (it ended in a deal ready for
  approval with no limit breaches or unsupported claims); it is one observation, not a benchmark, and a faster machine
  or a warm container will differ.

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
  less consistent. A live round with a human playing a supplier was not done.
- **"Never bluffs" has a limit.** The claim check verifies claims against the agent's own records; it cannot catch a
  charge the reader missed, and on the hold-out that produced unsupported competitor-price statements.
- **The measured advantage is completing deals, not price.** On the deals it closed, the baseline's savings against
  the best first quote were at least as large on both the development stress set and the hold-out. On single-turn
  red-team fixtures the baseline does about as well, and `full` was flagged on at least as many fixtures. On the
  development stress set `full` and the baseline each sent one wrong competitor price; on the hold-out `full` sent
  unsupported competitor-price statements the baseline did not. The fixes aimed at them (see
  [Changes after the freeze](#changes-after-the-freeze)) were measured only on development runs with read-cache
  misses, and the hold-out was not re-run. Small n, no significance test.
- **Marathi voice is weak.** Whisper's word error rate on real Marathi speech is far higher than on Hindi, so voice
  notes in Marathi are the most likely place for a misread. The agent's fallback is to ask the supplier to write the
  numbers as text, as demo 2 shows.
- **The guard misses veiled threats** and does not see invented competing offers (that needs the record); only the
  claim check covers the latter. A guard that blocks every veiled threat is not claimed, and the planned Qwen3Guard
  model was not measured.
- **Reading is weaker through SIE than through the frontier model.** Intent from SIE is weaker than the frontier
  model on our set, and extraction by the `full` reader is clearly weaker than the frontier reader, most of all on
  PDFs and voice; the frontier reader costs tokens per input.
- **Development-set caveats:** matching on the labelled development set partly reduces to catalogue aliases; speech
  was checked on read speech, not supplier voice notes.
- **Heavy SIE models are slow on this laptop.** Whisper, PaddleOCR-VL and docling are exclusive against the other
  SIE models inside a 14 GB container cap, so each needs a 10 to 60 second unload pause, and voice, photo and PDF
  reading runs one at a time. This caused several out-of-memory restarts during development.
- **Hindi and Hinglish voice clips use a non-commercial voice** (Piper `hi_IN-pratham-medium`, CC BY-NC-SA 4.0).
  They were not regenerated, because the measured hold-out and demo runs read exactly these files (the read cache is
  keyed by file hash). They ship as test fixtures under their own licence, not under Apache 2.0 (see
  [Licences](#licences)).
- **The demo runs are single runs** with the approval step stubbed; no confidence interval exists for them. The
  hold-out is one run per scenario, with no significance test.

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

## Submission checklist

[`docs/PUBLISH.md`](docs/PUBLISH.md) checks the repo against the brief item by item, and
[`docs/SUBMISSION.md`](docs/SUBMISSION.md) holds the texts for the submission form.

## Team

Team **Salt & Pepper**, Infer-a-Thon 2026, Track 1 (Agentic Businesses in India).

- **Nihal Pandey** (team lead): engineering and demo
- **Anshika Srivastava**: data and data analysis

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
- **Video narration:** the author's own voice. No synthetic voice is in the video. (The video tools can also build
  with one, Kokoro-82M, weights Apache 2.0, <https://huggingface.co/hexgrad/Kokoro-82M>: `demo/build.py --engine
  kokoro`.)
- **Handwriting fonts** in `world/assets/fonts/`, used to draw the rate-slip photos: Kalam, SIL Open Font License 1.1
  ([`world/assets/fonts/OFL.txt`](world/assets/fonts/OFL.txt)); Caveat, also SIL Open Font License 1.1.
- Sources and generation details for all synthetic inputs: [`world/SOURCES.md`](world/SOURCES.md).
