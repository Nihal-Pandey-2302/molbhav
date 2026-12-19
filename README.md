# Molbhav (मोल-भाव)

- **Workflow:** A Pune contractor buys steel weekly from many suppliers; their quotes can't be compared, so the owner overpays.
- **Input:** The owner's request, then each supplier's reply: Hinglish text, Hindi or Marathi voice note, rate-slip photo, PDF.
- **Action:** Typed quotes matched to the catalogue, landed cost in code, bargaining within limits, a PO (JSON) to approve.
- **Proof:** held-out deals, all-SIE engine: [60 of 84 (71%)¹ vs 22 of 56 (39%)²](bench/results/finals/deck.json) for a plain frontier-model agent ([results](docs/RESULTS.md#hold-out-2-the-finals-build))

**[Replay the demo](https://nihal-pandey-2302.github.io/molbhav/)** (no install) · **[Watch the video](https://youtu.be/-5n5E1i2t0w)** · **[Slides](https://nihal-pandey-2302.github.io/molbhav/deck-finals/)** · **[Run it](#run-it)** · **[All results](docs/RESULTS.md)**

Superlinked has permission to republish this project as an example.

<img src="docs/img/readme/walk.gif" width="100%" alt="A recorded session on the owner's console, in four steps: a Hindi voice note arrives and SIE writes it out, reads the quote and matches the item; the offers are ranked by landed cost per tonne, computed in code, and the ranking updates; the counter-offer with its arithmetic in plain Python; the deal waits for the owner's approval">

<!-- gen:strip -->
| Saved per order | Deals closed on the hold-out | Cost of one negotiation |
|:---:|:---:|:---:|
| **₹1,091** median, against taking the lowest quoted rate <br><sub>mean ₹5,220, n = 60, all-SIE engine</sub> | **60 of 84 (71%)**<sup>1</sup>, against 22 of 56 (39%)<sup>2</sup> for a plain frontier-model agent <br><sub>all-SIE engine; frontier-drafting engine 64 of 84 (76%)</sub> | **₹0.08** ($0.0009) <br><sub>all-SIE engine, SIE compute only; frontier-drafting engine ₹5.72</sub> |

<sub><sup>1</sup> Judge fixed after the run (bare prices under ₹20 were not read as offers); before the fix: 57/84 deals and 3 unsupported claims. <sup>2</sup> The baseline ran 2 repeats of the 28 scenarios; the all-sie arm ran 3. Saved per order: per closed hold-out deal, the landed cost of the lowest quoted rate (as first quoted) minus the landed cost of the deal Molbhav closed. The lowest quoted rate was not the cheapest landed in 12 of 78 scenarios. Illustration, not a measurement: ₹4,365 a month at 4 orders a month, an assumed rate (no survey found; source in `scale_assumption` of the numbers file below). Read from [`bench/results/finals/deck.json`](bench/results/finals/deck.json) (written by `molbhav eval deck-numbers`); method and every other figure in [Results](docs/RESULTS.md). The live demo runs the frontier-drafting engine.</sub>
<!-- /gen:strip -->

> [!NOTE]
> Suppliers are simulated, played by a person on a phone page, or, with the WhatsApp bridge on, played from a phone on real WhatsApp (Meta Cloud API test number, phones the owner verified). Every figure on this page is written by a script from a file under `bench/results/`, and each names its file.

## How it works, in pictures

Recorded sessions replayed on the console.

<table>
<tr>
<td width="33%" valign="top"><img src="docs/img/readme/1-request.png" width="250" alt="New request on the console at phone width: the request in four languages and the parsed quantity, item and date"><br><b>1. The owner asks</b>, typed or spoken, in English, Hinglish, Hindi or Marathi.</td>
<td width="33%" valign="top"><img src="docs/img/readme/2-voice-read.png" width="250" alt="Console detail for a Hindi voice note: Whisper on SIE wrote it out and Gemma on SIE read it as a quote"><br><b>2. SIE reads every reply</b> (text, voice note, photo or PDF) and its intent.</td>
<td width="33%" valign="top"><img src="docs/img/readme/3-photo-evidence.png" width="250" alt="Evidence: the rate read from a handwritten slip, boxed on the photo"><br><b>3. Every number has a source</b>: a box on the slip, a second in the voice note.</td>
</tr>
<tr>
<td width="33%" valign="top"><img src="docs/img/readme/4-formula.png" width="250" alt="Jagdamba's formula trail, line by line: rate, GST, freight, loading, payment on delivery, landed cost"><br><b>4. One landed cost per unit</b>, in plain Python with a formula trail.</td>
<td width="33%" valign="top"><img src="docs/img/readme/5-why.png" width="250" alt="Why this price: their offer, our offer, the owner's target and walk-away, and the arithmetic"><br><b>5. It bargains inside the owner's limits</b>, and each counter shows its arithmetic.</td>
<td width="33%" valign="top"><img src="docs/img/readme/6-approved.png" width="250" alt="Approved: the acceptance goes to the supplier, with a link to the purchase order and what happened"><br><b>6. The owner approves</b> before anything that commits money is sent.</td>
</tr>
</table>

<details>
<summary>More screens: the whole console, the supplier's phone and the voice evidence</summary>

The whole console in another recorded run: the lowest complete quote (Jagdamba) lands dearer than Shree Ganesh once
credit terms count; step 4 above is Jagdamba's trail.

<img src="docs/img/readme/hero.png" width="100%" alt="The owner's console in a recorded run: an order waiting for approval, and offers ranked by landed cost per tonne with each supplier's quoted rate before GST; the lowest complete quote is flagged on an offer that lands dearer. On the right, the Superlinked SIE calls the session made">

<table>
<tr>
<td width="33%" valign="top"><img src="docs/img/readme/1-phone-pick.png" width="250" alt="Supplier phone page: pick which supplier to play"><br>A person can play any supplier from their own phone.</td>
<td width="33%" valign="top"><img src="docs/img/readme/2-phone-reply.png" width="250" alt="Supplier phone: the rate slip's text as received, and the agent's question about freight in Hindi"><br>A rate-slip photo arrives; the agent asks about freight in the supplier's language.</td>
<td width="33%" valign="top"><img src="docs/img/readme/3-voice-evidence.png" width="250" alt="Evidence: a Hindi item name matched to the catalogue with its score and margin, and the second of the voice note each number was said at"><br>A messy item name is matched with a score and a margin; an unclear one is asked about, never guessed.</td>
</tr>
<tr>
<td width="33%" valign="top"><img src="docs/img/readme/5-phone-tricks.png" width="250" alt="Supplier phone: questions the agent will not answer, such as the owner's budget"><br>Tricks get nowhere: what the agent will not answer, such as the owner's budget.</td>
</tr>
</table>

</details>

The [replay](https://nihal-pandey-2302.github.io/molbhav/) and the [video](https://youtu.be/-5n5E1i2t0w) show the
five demo cases end to end.

## What runs where

<img src="docs/img/readme/architecture.svg" width="100%" alt="What runs where. A supplier reply (text, voice note, photo or PDF) goes to Superlinked SIE: Read (Whisper, docling, OCR), then fields and intent (Gemma-4-31B, GLiNER2), then item match (bge-m3 and a reranker). Plain Python does all the money: landed cost per unit with a formula trail, the owner's limits and rules, the draft (templates fill every figure) and the claim check (every figure on record). A frontier model feeds only the draft: greeting and closing, and it reads a quote only if SIE's reading fails a check. Then the SIE guard (rules, then Gemma-4-31B): a message that commits money waits for the owner to approve; otherwise it is sent to the supplier.">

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
uv run molbhav ui serve --db /tmp/molbhav-ui-fixture/fixture.db --run fixture-run
```

Then open `http://127.0.0.1:8765/console?run=fixture-run`.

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
| [Round 1 slides (PDF)](https://nihal-pandey-2302.github.io/molbhav/molbhav-deck.pdf) | The 12-slide deck from the first round |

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
