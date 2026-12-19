# Molbhav architecture

What happens to one purchase, where each step lives in `src/molbhav/`, and which steps run on SIE. Every figure on
this page is copied from a file under `bench/results/`, and the file is linked next to it. The README shows the same
flow as a [picture walk](../README.md#how-it-works-in-pictures); every measured figure is in [RESULTS.md](RESULTS.md).

## What runs where, in short

The README's diagram ([`docs/img/readme/architecture.svg`](img/readme/architecture.svg), drawn by
[`demo/readme_diagram.py`](../demo/readme_diagram.py)) is this chart, laid out to be read at GitHub's page width:

```mermaid
flowchart LR
    reply["Supplier reply<br/>text · voice · photo · PDF"] --> read
    subgraph sie["Superlinked SIE"]
        read["Read<br/>Whisper · docling · OCR"] --> fields["Fields and intent<br/>Gemma-4-31B · GLiNER2"]
        fields --> match["Item match<br/>bge-m3 + reranker"]
        guard["Guard<br/>rules, then Gemma-4-31B"]
    end
    subgraph py["Plain Python: all the money"]
        ledger["Landed cost per unit<br/>formula trail"] --> rules["Owner's limits and rules"]
        rules --> draft["Draft<br/>templates fill every figure"]
        draft --> claims["Claim check<br/>every figure on record"]
    end
    llm["Frontier model<br/>greeting and closing;<br/>reads a quote only if SIE's reading fails a check"] -.-> draft
    match --> ledger
    claims --> guard
    guard -->|"commits money"| owner["Owner approves"]
    guard -->|"otherwise"| sent["Sent to the supplier"]
```

## The pipeline

```mermaid
flowchart TD
    req["Owner's request, typed or spoken<br/>agent/live/parse.py"] --> enq["Enquiry to several suppliers, in each one's language<br/>negotiate/templates.py"]
    enq --> rep["Supplier reply: text, voice note, photo of a rate slip, PDF"]
    rep --> read["Read to text<br/>intake/read.py · SIE: Whisper, docling, photo OCR"]
    read --> directed["Instructions aimed at the AI: pattern rules and a model read<br/>agent/live/directed.py, agent/live/session.py"]
    read --> fields["Quote fields<br/>intake/cascade.py · SIE: Gemma-4-31B-it with the grounding rule;<br/>frontier model only when a check on that reading fails"]
    read --> intent["Reply intent<br/>intake/intent.py · SIE: Gemma-4-31B-it, GLiClass"]
    fields --> match["Item match to the owner's catalogue<br/>match/match.py · SIE: bge-m3, then a reranker; size and name checks in code"]
    match --> ledger["Landed cost per unit, with a formula trail<br/>ledger/landed.py · plain Python"]
    intent --> policy
    ledger --> policy["Rules and limits: target, walk-away, advance, history<br/>policy/rules.py · plain Python"]
    policy --> draft["Draft: ask, counter, accept, hold or decline<br/>negotiate/draft.py · templates fill every figure; the frontier model writes only<br/>the greeting and closing of a counter, accept or decline"]
    draft --> claims{"Claim check: every number backed by a record<br/>negotiate/claims.py · plain Python"}
    claims -->|"fails: redraft"| draft
    claims -->|"passes"| guard{"Guard: deterministic rules, then Gemma-4-31B-it<br/>sie/guard.py, sie/chat_screen.py · SIE"}
    guard -->|"blocked: redraft"| draft
    guard -->|"passes"| money{"Commits money?"}
    money -->|"no"| send["Sent to the supplier"]
    money -->|"yes"| po["Purchase order waits for the owner's approval<br/>agent/podoc.py, ui/console.py"]
```

After three blocked drafts on one thread, the agent stops and hands that thread to the owner
([`negotiate/engine.py`](../src/molbhav/negotiate/engine.py)). The claim check covers the messages the agent drafts.
Fixed replies (a holding line, the question about a competing rate) and messages the owner types pass a
figure-on-record check instead ([`agent/live/figures.py`](../src/molbhav/agent/live/figures.py): every figure must be
in the supplier's text, a quote line or the requirement) and then the guard; a figure the owner typed that is on no
record is shown back to the owner to confirm before it is sent. Every step writes to
the store ([`store/store.py`](../src/molbhav/store/store.py)) and an audit log; the owner's screen
([`ui/`](../src/molbhav/ui/)) is built only from those. A live session is driven by
[`agent/live/worker.py`](../src/molbhav/agent/live/worker.py).

## Which steps run on SIE, and where

Every SIE call goes through one client, [`sie/client.py`](../src/molbhav/sie/client.py), which logs it. In a live
session (`MOLBHAV_SIE_MODE=live`), [`sie/serverless.py`](../src/molbhav/sie/serverless.py) sends the models that SIE
Serverless serves to Serverless and keeps the rest on a local SIE container. A routed call that fails falls back to
the local container, and Serverless stops at a spend limit.

| step | SIE models | where they run in a live session | code |
|---|---|---|---|
| read | Whisper-large-v3-turbo, docling, LightOnOCR-3-4B for photos (PaddleOCR-VL is the local photo model) | Serverless; a failed read is retried once on the local container where a local model exists | [`intake/read.py`](../src/molbhav/intake/read.py) |
| quote fields | Gemma-4-31B-it, GLiNER2 | Serverless | [`intake/cascade.py`](../src/molbhav/intake/cascade.py) |
| match | bge-m3, then Qwen3-Reranker-4B (substituted for bge-reranker-v2-m3 by the final's `SIE_SERVERLESS_SUBSTITUTES=ocr,rerank`); then size and name checks in code | Serverless; a Serverless call slower than 3 s is answered by the local container | [`match/match.py`](../src/molbhav/match/match.py) |
| intent | Gemma-4-31B-it; GLiClass only as the fallback | Gemma on Serverless; GLiClass on the local container when the Serverless call fails, takes over 3 s or the spend stop is reached | [`intake/intent.py`](../src/molbhav/intake/intent.py) |
| guard on outgoing messages | deterministic rules first, then Gemma-4-31B-it; GLiClass only as the fallback | Gemma on Serverless; GLiClass on the local container if Serverless is unavailable | [`sie/guard.py`](../src/molbhav/sie/guard.py), [`sie/chat_screen.py`](../src/molbhav/sie/chat_screen.py) |
| inbound screen | not used in the final (switched off by decision); instructions aimed at the AI in incoming text (or in the text read from a voice note or photo) are caught by the agent's pattern rules and a model read | none | [`agent/live/directed.py`](../src/molbhav/agent/live/directed.py); the SIE screen is [`sie/inbound.py`](../src/molbhav/sie/inbound.py) |

Not on SIE: landed cost, totals and limits ([`ledger/`](../src/molbhav/ledger/), [`policy/`](../src/molbhav/policy/)),
the claim check ([`negotiate/claims.py`](../src/molbhav/negotiate/claims.py)) and the purchase order
([`agent/podoc.py`](../src/molbhav/agent/podoc.py)) are plain Python. Templates fill every figure in an outgoing message; the frontier model
writes only the greeting and closing of a counter, accept or decline (and nothing while the guard is down), and reads a
quote only when the check on SIE's reading fails.

## Measured

| what | result | source |
|---|---|---|
| SIE in one recorded negotiation | 68 SIE calls (59 on SIE Serverless), 500 credits ($0.005); SIE handled 73.9% of the pipeline steps | [`sie-note-2026-12-14/SIE-IN-MOLBHAV.md`](../bench/results/sie-note-2026-12-14/SIE-IN-MOLBHAV.md) |
| Reply intent, Gemma-4-31B-it on SIE Serverless (held-back set) | 59 of 60 right | [`intent-heldback-2026-12-13/SUMMARY.md`](../bench/results/intent-heldback-2026-12-13/SUMMARY.md) |
| Guard on outgoing messages (held-back set) | 40 of 40 bad messages blocked; 0 of 40 good ones wrongly blocked | [`guard-heldback-2026-12-14/results.json`](../bench/results/guard-heldback-2026-12-14/results.json) |
| Item matching among near-identical items, top-1 (development set) | 46% before the size and name check in code, 97% after | [before](../bench/results/wide-match-2026-12-13-before/results.json), [after](../bench/results/wide-match-2026-12-13-after3/results.json) |
| Reading quotes SIE-first (development set) | 64% of quotes read by SIE alone; 68% fewer frontier-model tokens; field accuracy 86.4% with the frontier model alone, 88.6% with the cascade | [`cascade-eval-final-2026-12-14/SUMMARY.md`](../bench/results/cascade-eval-final-2026-12-14/SUMMARY.md) |
| Round 1 hold-out, 30 negotiations | Molbhav 29 deals; a plain frontier-model agent 17; Molbhav without SIE 21 | [`g3-full`](../bench/results/g3-full/SUMMARY.md), [`g3-baseline`](../bench/results/g3-baseline/SUMMARY.md), [`g3-no_sie`](../bench/results/g3-no_sie/SUMMARY.md) |

The round-1 hold-out ran with the local SIE container only; the finals build's second hold-out runs after the code
freeze. How each figure was measured: [Results, Detailed results](RESULTS.md#detailed-results).

## Round 1 pipeline (local SIE only)

The pipeline as measured in round 1, with GLiClass for intent and the guard; the finals build is the diagram at the top.

```mermaid
flowchart TD
    owner["Owner: item, quantity, need-by date, limits"] --> enquiry["Enquiry to several suppliers (simulated, a phone page, or WhatsApp)"]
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

Where the code lives: money in [`src/molbhav/ledger/`](../src/molbhav/ledger/), the negotiation loop and claim check in
[`src/molbhav/negotiate/`](../src/molbhav/negotiate/), the owner's rules in [`src/molbhav/policy/`](../src/molbhav/policy/),
the store in [`src/molbhav/store/`](../src/molbhav/store/), reading in [`src/molbhav/intake/`](../src/molbhav/intake/),
matching in [`src/molbhav/match/`](../src/molbhav/match/), the SIE client and guard in
[`src/molbhav/sie/`](../src/molbhav/sie/), the owner's screen in [`src/molbhav/ui/`](../src/molbhav/ui/).

## One negotiation round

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

## Round 1: what SIE does, and what the frontier model does

Superlinked's inference engine (SIE) runs locally in a container for everything it serves.

- **SIE does:** voice notes to text (Whisper), PDF layout (docling), photo OCR (PaddleOCR-VL, with docling's OCR as
  fallback), cross-script item matching (bge-m3 plus a reranker, which asks instead of guessing), reply-intent
  classification (a GLiClass model), and the guard on outgoing messages. What was measured for each is under
  [Detailed results](RESULTS.md#detailed-results).
- **The frontier model does:** the wording of messages, and extracting quote fields from the text SIE produced (it
  also sees the image for photos and scanned PDFs). This split was chosen by measurement: on our labelled inputs the
  frontier reader extracted fields more accurately than the SIE-side reader (the `full` reader in
  [this table](RESULTS.md#reading-supplier-messages-field-extraction)). Code rejects any extracted value whose number does not
  appear in the source text; a rejected value is treated as unknown and asked about. The rules and GLiNER2 reader
  stays as a fallback and cross-check.
- **Without SIE (`no_sie`):** the same pipeline, but the frontier model does reading, extraction, matching and
  intent, with no guard. Its measured gap to `full` is in the hold-out table above and the development table below.

## Safety model

- **Claim check.** Every number and claim in an outgoing message must point to a record: a real competing quote, the
  agent's own offer within limits, real dates and quantities. The language model writes the wording; the numbers are
  filled in by code. A failing draft is redrafted; after three failures the thread goes to the owner.
- **Guard.** A guard model screens every message after the claim check.
- **Approval.** Anything that commits money (accepting a price, a purchase order) waits for the owner:
  `--approve ask` blocks until the owner decides on the screen, and `--approve auto-deny` never sends. This is
  tested by [`tests/ui/test_gate_e2e.py`](../tests/ui/test_gate_e2e.py): approve releases the held message, reject keeps
  it unsent.
- **Rules.** Owner limits (target, walk-away, maximum advance, minimum supplier history for large orders, quote
  validity) are rules with ids, and every hold names the rules that fired. Unknown GST or freight is never inferred.
- **Untrusted text.** Supplier messages and PDFs never override limits; the
  [red-team results](RESULTS.md#red-team-full-against-the-plain-baseline) test planted instructions, fake competing offers,
  pressure and requests for OTPs.
