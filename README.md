Workflow: A small building contractor in Pune buys steel, cement and wire every week. The owner phones or WhatsApps several suppliers, gets rates back as texts, voice notes, photos of handwritten slips and PDFs, compares them in their head and haggles one by one, and often pays more than needed because the quotes aren't comparable (GST in or out, freight extra, advance versus credit).
Input: The owner's requirement, and every supplier reply as it arrives: Hinglish text, Hindi or Marathi voice notes, photos of handwritten rate slips, PDF quotations.
Action: Typed quote lines matched to the owner's catalogue, a landed-cost comparison computed in code, counter-offers and questions sent in each supplier's language inside the owner's limits, and a purchase order with structured JSON that waits for the owner's approval.
Proof: No results yet. On labelled scenarios: extraction accuracy per input format, landed costs exact to the rupee, savings against the best first quote, limit breaches and unsupported claims, against a plain frontier-model baseline given the same inputs. Tables will be generated into `bench/results/`.

# Molbhav (मोल-भाव)

Superlinked has permission to republish this project as an example.

> Status: work in progress. Every statement below that the code does not yet do is marked **TODO**.
> Numbers come from `bench/results/` via a script; none are typed by hand.

## Quickstart

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone <this repo> && cd <this repo>
uv sync
uv run pytest -q
uv run molbhav --help
```

Copy `.env.example` to `.env` for the keys. **TODO:** the command that runs a scenario and opens the
screen; none is documented yet.

## Prior art

See `docs/prior-art.md`.
