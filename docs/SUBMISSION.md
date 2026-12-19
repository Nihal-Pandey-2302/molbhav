# Submission text

The text we entered in the organisers' submission form, kept in the repo so the record and the form agree. Nothing
in this file submits anything. Numbers are copied from the files named next to them; if a file changes, the
README's generated blocks (`uv run molbhav ui readme`) are the up-to-date version.

## Name

Molbhav (मोल-भाव)

## One-line pitch

A buying agent for small Indian businesses that reads supplier quotes from WhatsApp texts, voice notes, photos and
PDFs in Hindi, Marathi and Hinglish, compares the true landed cost in code, and haggles inside the owner's limits,
with every purchase waiting for the owner's approval.

## Track

Track 1: Agentic Businesses in India

## Short description (about 80 words)

Molbhav buys for a small business owner, such as a building contractor in Pune. The owner says what they need; the
agent asks several suppliers and reads whatever comes back: a Hinglish text, a Hindi or Marathi voice note, a photo of
a handwritten rate slip or a PDF quotation. It turns each reply into typed quote lines, matches messy item names to
the owner's catalogue, computes one comparable landed cost in plain Python, bargains in each supplier's language, asks
when unsure, and prepares a purchase order the owner approves.

## Long description (about 250 words)

Small Indian businesses buy over WhatsApp. A contractor asks five suppliers for a rate and gets back a Hinglish text,
a Marathi voice note, a photo of a handwritten slip and a PDF, each with GST, freight, loading and credit terms stated
differently or not at all. Comparing them is slow, and the owner often pays more than needed.

Molbhav does that buying. It sends the enquiry, reads each reply through Superlinked's inference engine (Whisper for
voice, docling and OCR for PDFs and photos), extracts typed quote lines, and checks every extracted number against
the source text. Supplier item names are matched to the owner's catalogue with an embedding model and a reranker;
when the match is not clear, the agent asks instead of guessing. Landed cost per unit (GST, freight, loading, cost of
credit) is computed in plain Python with a formula trail, never by a language model.

The agent then negotiates in each supplier's language inside limits the owner set: target price, walk-away price,
maximum advance, minimum history for large orders. Every outgoing message passes a claim check (each number must point
to a record) and a guard model. Anything that commits money waits in the owner's approval inbox, and the output is a
purchase order with structured JSON.

On 30 held-out scenarios with simulated suppliers, Molbhav reached a deal in 29 where a plain frontier-model agent
reached 17. Savings against the best first quote were small for both, and Molbhav made 7 unsupported competitor-price
statements, all from a footnote charge it missed; the README reports these limits in full. All suppliers are
simulated; no message went to a real person.

## SIE models used, and for what

All run on a local SIE container (CPU image); the usage log records 0 SIE Serverless calls. Source: the README section
"SIE models and where they are used" (generated from `bench/results/sie-usage/summary.json`, which also gives the
real call count per model), and the model constants in the code files named below.

| Model | SIE call | Used for | Code |
|---|---|---|---|
| `openai/whisper-large-v3-turbo` | extract | Voice notes to text (Hindi, Marathi, Hinglish) | `src/molbhav/intake/read.py` |
| `PaddlePaddle/PaddleOCR-VL-1.5:transformers` | extract | Photos of handwritten rate slips to text; its digits check the numbers read from the photo | `src/molbhav/intake/read.py` |
| `docling` | extract | PDF quotations to text and tables; OCR fallback for photos | `src/molbhav/intake/read.py` |
| `fastino/gliner2-large-v1` | extract | Second-opinion field extraction on Latin-script text; cross-checks the frontier model's fields | `src/molbhav/intake/extract.py` |
| `BAAI/bge-m3` | encode | Item matching: embeds supplier item names and catalogue aliases | `src/molbhav/match/match.py` |
| `BAAI/bge-reranker-v2-m3` | score | Item matching: reranks candidates; a small margin makes the agent ask instead of guessing | `src/molbhav/match/match.py` |
| `knowledgator/gliclass-multilang-ultra` | extract | Intent of each supplier reply; the guard on every outgoing message (a local stand-in) | `src/molbhav/intake/intent.py`, `src/molbhav/sie/guard.py` |

Measured as candidates and not used in `full`: `knowledgator/gliclass-instruct-large-v1.0`,
`knowledgator/gliclass-multilang-edge`, `urchade/gliner_multi-v2.1`, `knowledgator/gliner-bi-large-v2.0`,
`Qwen/Qwen3-Reranker-0.6B`. A recorded session of real SIE calls on the demo inputs:
`bench/results/sie-live-2026-12-05/console.txt`; the demo video shows it right after the intro.

Not used, so do not list them: Qwen3Guard (the planned guard; it runs on SIE Serverless and that measurement was not
done), `superlinked/pii-redact`, translation models.

## Headline results (hold-out)

Source: `bench/results/g3-compare/SUMMARY.md` (amended judge rows). 30 held-out scenarios written and judged by a
separate role, never used for tuning, code frozen before the run, simulated suppliers, one run each, no significance
test.

| config | deals | savings vs best first quote (n) | limit breaches | unsupported claims |
|---|---|---|---|---|
| Molbhav (`full`) | 29/30 | 0.1% (29) | 1 | 7 |
| plain frontier-model agent (`baseline`) | 17/30 | 0.7% (17) | 1 | 1 (+4 unverifiable) |
| Molbhav without SIE (`no_sie`) | 21/30 | -0.7% (21) | 1 | 7 |

The baseline's 1 unsupported claim is a judge false positive (README, hold-out section). Development results on 12
stress scenarios: `bench/results/g1r-compare/SUMMARY.md`.

## Demo video

The video is on YouTube. The demo link to paste into the form is:

```text
https://youtu.be/-5n5E1i2t0w
```

The same file is also committed at `demo/demo-final.mp4`. It is narrated in English, with
captions in the picture; the narration text per beat is in `demo/narration.md` and the subtitles in
`demo/captions.srt`. The title, description, chapters and tags written for the upload are in `docs/YOUTUBE.md`. The
README's top links and Demo section link the YouTube video first, then the file.

## Live demo link (replay)

```text
https://nihal-pandey-2302.github.io/molbhav/
```

A read-only replay of the owner's screen for the five recorded demo runs (recorded runs on the frozen commit,
simulated suppliers; no backend). Use it wherever the form asks for a live or demo link, next to the video link. It
works only after the push and after GitHub Pages is switched on (step 3 below).

## Slides (the form's "PPT" field)

```text
https://nihal-pandey-2302.github.io/molbhav/deck-finals/
```

The finals deck: 8 talk slides and 5 backup slides for questions, 16:9, generated from the result files by
`uv run molbhav ui deck-finals` (HTML in `docs/deck-finals/`). Every figure comes from a result file and names its
source. Like the replay, the link works after the push, once GitHub Pages has rebuilt.

The round-1 deck (12 slides, `uv run molbhav ui deck`, HTML in `docs/deck/`) stays at
https://nihal-pandey-2302.github.io/molbhav/molbhav-deck.pdf.

## Progress update (for the Kiro credits form, "what your project does so far")

Molbhav is a buying agent for small Indian businesses that works the way they already buy: over WhatsApp. It reads
supplier quotes sent as Hinglish texts, Hindi and Marathi voice notes, photos of handwritten rate slips and PDFs,
turns them into typed quote lines, and computes a comparable landed cost (GST, freight, loading, credit) in code. It
then haggles in each supplier's language inside limits the owner sets, blocks any message whose numbers it cannot back
with a record, and leaves every purchase waiting for the owner's approval. The full pipeline runs end to end against
simulated suppliers, with an owner's screen, five recorded demo cases and a 30-scenario held-out evaluation against a
plain frontier-model agent.

## Publish (your steps)

1. In the browser, create a new **public** repository on GitHub. Leave it empty: no README, no licence, no
   `.gitignore` (the repo already has them; adding them on GitHub makes the first push fail).
2. In a terminal:

   ```bash
   cd ~/Projects/Infer-a-thon
   git remote add origin <url of the new repo>
   git push -u origin main
   ```

3. Switch on GitHub Pages: on the repo page, **Settings → Pages → Build and deployment → Source: Deploy from a
   branch**, branch `main`, folder `/docs`, then **Save**. After a minute or two the replay is at
   https://nihal-pandey-2302.github.io/molbhav/ (the repo must be named `molbhav` for this address).
4. Open the video link and the replay link in the browser once to check both work, then paste them into the form.

## Pre-push checklist

Run from `~/Projects/Infer-a-thon`. Each should give the stated result.

- [ ] No `.env` committed: `git ls-files | grep -i env` lists only `.env.example` and a few markdown files whose
      names contain "env"; no line is exactly `.env`.
- [ ] Secret scan clean: `uv run python docs/publish/scan_secrets.py` exits 0 (review any `warn:` lines; see
      `docs/PUBLISH.md`).
- [ ] Licence present: `head -3 LICENSE` shows "Apache License" and "Version 2.0", and `grep license pyproject.toml` shows
      `Apache-2.0`.
- [ ] README starts with the title and then the four lines `Workflow:`, `Input:`, `Action:`, `Proof:`, one list item each (`head -6 README.md`).
- [ ] README contains "Superlinked has permission to republish this project as an example."
      (`grep -c "Superlinked has permission" README.md` prints 1).
- [ ] Audio licences listed: `world/AUDIO-LICENCES.md` is committed (`git ls-files world/AUDIO-LICENCES.md` prints it).
- [ ] Video committed: `git ls-files demo/demo-final.mp4` prints it. (The upload is done: the same file is on
      YouTube, link under "Demo video" above.)
- [ ] Replay committed: `git ls-files docs/index.html docs/.nojekyll docs/site | wc -l` prints more than 10.
- [ ] Nothing left uncommitted that should ship: `git status --short` (untracked run caches are fine).
- [ ] The full brief checklist is in `docs/PUBLISH.md`, section 3.
