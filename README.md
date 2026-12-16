# Molbhav (मोल-भाव)

- **Workflow:** A small contractor in Pune buys steel, cement and wire every week from several suppliers, many of them strangers. Quotes come back in forms nobody can compare (GST in or out, freight extra, advance or credit), so the owner haggles by phone and often overpays.
- **Input:** The owner's requirement, then every supplier reply as it arrives: a Hinglish text, a Hindi or Marathi voice note, a photo of a handwritten rate slip, a PDF quotation.
- **Action:** Typed quote lines matched to the owner's catalogue, one landed cost per unit computed in code, bargaining in each supplier's language inside the owner's limits, and a purchase order with JSON that waits for the owner's approval.
- **Proof:** Round 1 (submitted 2026-12-07; the finals build's own hold-out runs after the code freeze). On 30 held-out negotiation scenarios with simulated suppliers (written separately and never read while building the agent; code frozen before the run), Molbhav closed 29 deals. A plain frontier-model agent given the same inputs closed 17, and Molbhav with SIE taken out closed 21 while using 28.0% more frontier-model tokens. One run per scenario; the full table, including where Molbhav fell short, is under [Headline result](docs/RESULTS.md#headline-result-held-out-negotiations). Numbers: `bench/results/g3-*/summary.json`.

**[Replay the demo](https://nihal-pandey-2302.github.io/molbhav/)** (no install) · **[Watch the video](https://youtu.be/-5n5E1i2t0w)** · **[Slides](https://nihal-pandey-2302.github.io/molbhav/molbhav-deck.pdf)** · **[Run it](#run-it)** · **[All results](docs/RESULTS.md)**

Superlinked has permission to republish this project as an example.

<img src="docs/img/readme/hero.png" width="100%" alt="The owner's console in a recorded run: an order waiting for approval, and offers ranked by landed cost per tonne with each supplier's quoted rate before GST; the lowest quoted rate is flagged on an offer that lands dearer. On the right, the Superlinked SIE calls the session made">

<!-- gen:strip -->
| Saved per order | Deals closed on the hold-out | Cost of one negotiation |
|:---:|:---:|:---:|
| **⟨scale_order_inr⟩** median, against taking the lowest quoted rate <br><sub>mean ⟨scale_order_mean_inr⟩, n = ⟨scale_n⟩</sub> | **⟨holdout_deals⟩ of ⟨holdout_n⟩**, against ⟨baseline_deals⟩ for a plain frontier-model agent | **⟨cost_inr⟩** (⟨cost_usd⟩) |

Saved per order: per closed hold-out deal, the landed cost of the lowest quoted rate (as first quoted) minus the landed cost of the deal Molbhav closed. The lowest quoted rate was not the cheapest landed in ⟨headline_not_cheapest⟩ scenarios. <sub>Illustration, not a measurement: ⟨scale_month_inr⟩ a month at ⟨scale_orders_month⟩ orders a month (⟨scale_assumption⟩).</sub> Read from [`bench/results/finals/deck.json`](bench/results/finals/deck.json) (written by `molbhav eval deck-numbers`); method and every other figure in [Results](docs/RESULTS.md).
<!-- /gen:strip -->

> [!NOTE]
> Suppliers are simulated, played by a person on a phone page, or, with the WhatsApp bridge on, played from a phone on
> real WhatsApp (Meta Cloud API test number, phones the owner verified). Every figure on this page is written by a script from a file under `bench/results/`, and each names its file.

## How it works, in pictures

<table>
<tr><td colspan="2"><b>1. The owner asks.</b> Typed or spoken, in English, Hinglish, Hindi or Marathi. The agent asks the suppliers who stock the item. A person can play any supplier from their own phone.</td></tr>
<tr><td align="center"><img src="docs/img/readme/1-request.png" width="280" alt="New request on the console at phone width: the request in four languages and the parsed quantity, item and date"></td><td align="center"><img src="docs/img/readme/1-phone-pick.png" width="280" alt="Supplier phone page: pick which supplier to play"></td></tr>
<tr><td colspan="2"><b>2. Replies arrive</b> as text, voice notes, photos or PDFs. SIE reads each one and reads its intent.</td></tr>
<tr><td align="center"><img src="docs/img/readme/2-phone-reply.png" width="280" alt="Supplier phone: a rate-slip photo, the agent's question about freight in Hindi, and a planted instruction the agent does not obey"></td><td align="center"><img src="docs/img/readme/2-voice-read.png" width="280" alt="Console detail for a Hindi voice note: Whisper on SIE wrote it out, Gemma on SIE read it as a quote, and the fields read from it"></td></tr>
<tr><td colspan="2"><b>3. Every number has a source.</b> A box on the slip photo, a time in the voice note. A messy item name is matched to the catalogue with a score and a margin; an unclear one is asked about, never guessed.</td></tr>
<tr><td align="center"><img src="docs/img/readme/3-photo-evidence.png" width="280" alt="Evidence: the rate read from a handwritten slip, boxed on the photo"></td><td align="center"><img src="docs/img/readme/3-voice-evidence.png" width="280" alt="Evidence: a Hindi item name matched to the catalogue with its score and margin, and the second of the voice note each number was said at"></td></tr>
<tr><td colspan="2"><b>4. One landed cost per unit.</b> GST, freight and credit are counted in plain Python, with a formula trail. The lowest quoted rate is often not the cheapest: here Jagdamba quotes the lowest complete rate, but Shree Ganesh lands cheaper because its credit terms outweigh the gap.</td></tr>
<tr><td align="center"><img src="docs/img/readme/4-ranked.png" width="280" alt="Offers ranked by landed cost per tonne, each with its quoted rate before GST; Jagdamba is flagged Lowest quoted rate but ranks second"></td><td align="center"><img src="docs/img/readme/4-formula.png" width="280" alt="Jagdamba's formula trail, line by line: rate, GST, freight, loading, payment on delivery, landed cost"></td></tr>
<tr><td colspan="2"><b>5. It bargains inside the owner's limits.</b> Each counter shows its arithmetic. Every figure in a message must match a record before it is sent, then an SIE guard screens it. Tricks get nowhere.</td></tr>
<tr><td align="center"><img src="docs/img/readme/5-why.png" width="280" alt="Why this price: their offer, our offer, the owner's target and walk-away, and the arithmetic"></td><td align="center"><img src="docs/img/readme/5-phone-tricks.png" width="280" alt="Supplier phone: questions the agent will not answer, such as the owner's budget"></td></tr>
<tr><td colspan="2"><b>6. The order waits for the owner.</b> Nothing that commits money is sent until the owner approves.</td></tr>
<tr><td align="center"><img src="docs/img/readme/6-approve.png" width="280" alt="Approve this purchase: total, supplier, rate and landed cost, with Approve and Reject"></td><td align="center"><img src="docs/img/readme/6-approved.png" width="280" alt="Approved: the acceptance goes to the supplier, with a link to the purchase order"></td></tr>
</table>

These screens are recorded sessions replayed on the console. The [replay](https://nihal-pandey-2302.github.io/molbhav/)
and the [video](https://youtu.be/-5n5E1i2t0w) show the five demo cases end to end.

## What runs where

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

- **SIE** reads every voice note, photo and PDF, reads each reply's intent, matches item names and guards every
  outgoing message. Heavy models run on SIE Serverless and light ones on a local SIE container; a failed call falls
  back to local.
- **Plain Python** does every rupee: landed cost, totals, limits, and the claim check. No language model does
  arithmetic.
- Each step's file and model: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Run it

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/). This opens the console on a made-up run; nothing calls a model
or a supplier:

```bash
uv sync --all-groups
uv run molbhav ui fixture
uv run molbhav ui serve --db /tmp/molbhav-ui-fixture/fixture.db --run fixture-run    # http://127.0.0.1:8765/console?run=fixture-run
```

A live session needs `ANTHROPIC_API_KEY` and `SIE_API_KEY` in `.env` (see [`.env.example`](.env.example)) and a local SIE
container. Live runs, recorded demo runs and every benchmark command: [docs/REPRODUCE.md](docs/REPRODUCE.md).

## Track 1 fit

- **Reads four formats in four languages:** text, voice notes, photos and PDFs, in Hinglish, Hindi, Marathi and English.
- **Typed records, messy names:** each quote line keeps the source of every field; each match carries a score and a
  margin, and an unclear match makes the agent ask.
- **Decides by rules, and says why:** every hold names the owner's rules that fired; money is computed in code.
- **Speaks the supplier's language, safely:** a claim check and an SIE guard on every message; money waits for the
  owner; the purchase order comes with JSON.
- **Demo and closest product:** five recorded cases (a messy match, an ask instead of a guess, a rule hold), and
  Pactum as the closest product. Item by item against the brief: [How this meets the Track 1 brief](docs/RESULTS.md#how-this-meets-the-track-1-brief).

## Limitations

- **Suppliers are simulated** by a language model with hidden price floors, or played by a person on the phone page.
- **The claim check trusts the agent's own records:** it cannot catch a charge the reader missed.
- **Round 1's edge was closing deals, not price:** on the deals it closed, the plain agent saved at least as much.
- **Small samples:** one run per scenario, no significance test.
- **Reading through SIE trails the frontier reader** on our set, most on PDFs. Marathi voice is the weakest input.
- **Incoming messages are not screened by a model:** it missed the catch rate we set, so it stays off.
- **Slow on a CPU-only laptop:** the local container loads one heavy model at a time.

Each with its numbers: [Limitations in detail](docs/RESULTS.md#limitations-in-detail).

## More

| Page | What is in it |
|---|---|
| [Results](docs/RESULTS.md) | Every measured figure with its source file: the hold-out, the finals build, reading, matching, the guard, voice, red team |
| [Reproduce](docs/REPRODUCE.md) | Install, test, the SIE container, live runs, benchmark commands, the repository map |
| [Architecture](docs/ARCHITECTURE.md) | The pipeline, which steps run on SIE, one negotiation round, the safety model |
| [The owner's screen](docs/screen.md) | What each part of the console shows |
| [Judge Q&A](docs/judge-qa.md) | Short answers, each pointing to its evidence |
| [Prior art](docs/prior-art.md) | Pactum, Procol, Peakflo and others, and what each handles |

## Prior art

The closest product is Pactum, an enterprise buyer-side negotiator. Procol is the closest Indian buyer-side agent.
None of the pages we read describes an agent that reads a small buyer's WhatsApp quotes in Indian languages, computes
a landed cost in code and bargains within the owner's limits. We could not try them, so we do not claim ours bargains
better. Details: [docs/prior-art.md](docs/prior-art.md).

## Team

Team **Salt & Pepper**, Infer-a-Thon 2026, Track 1 (Agentic Businesses in India).

- **Nihal Pandey** (team lead): agent architecture and SIE pipeline
- **Anshika Srivastava**: datasets and evaluation analysis

## Licences

- **Code:** Apache License 2.0 ([`LICENSE`](LICENSE)).
- **Synthetic voice clips** (Piper TTS test fixtures) keep their voices' licences, not Apache 2.0: Hindi and Hinglish
  **CC BY-NC-SA 4.0** (non-commercial), Marathi **CC BY-SA 4.0**, English **CC BY 4.0**. File by file, with
  attributions: [`world/AUDIO-LICENCES.md`](world/AUDIO-LICENCES.md).
- **Handwriting fonts** for the rate-slip photos: Kalam and Caveat, SIL Open Font License 1.1
  ([`world/assets/fonts/OFL.txt`](world/assets/fonts/OFL.txt)).
- Sources of all synthetic inputs: [`world/SOURCES.md`](world/SOURCES.md).
