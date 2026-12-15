# The owner's screen

`uv run molbhav ui fixture` writes a fake run (clearly fixture data) under the system temp directory;
`uv run molbhav ui serve --db <db> --run <run_id>` serves it at http://127.0.0.1:8765/console?run=<run_id>
(localhost only). Without `--db` it reads the agent's store (`MOLBHAV_DB`, default `bench/molbhav.db`).

The owner's console (`/console`) has four tabs:

- **New request:** what to buy, how much, by when and where, in the owner's own words and language, plus the
  suppliers to ask and the limits for this purchase.
- **Negotiation:** the deal waiting for approval at the top (Approve or Reject), the offers ranked by landed
  cost per unit with "See the formula" for each one's receipt, then one thread per supplier. Every incoming message
  shows how it was read (text, voice, photo or PDF; language; the quote lines taken from it). Holds, questions
  the agent asked, and blocked drafts appear as notices with the rule that fired. Landed cost is recomputed by
  `molbhav.ledger` from the stored quote lines; an offer the ledger can't compute says what is missing.
- **Purchases:** approved orders, and questions about past orders answered from the records with citations.
- **Settings:** the owner's standing limits and, on the final day, "Reset for the next judge".

Other pages: `/supplier` is the supplier's phone page, where a person plays a supplier; `/judge` is the judges'
one-minute card; `/try` explains how to join. The old single-page screen at `/` is kept only for the recording
tools.

Built from the agent's store only (plus the buyer and catalogue JSON); the page escapes all text and
files are served only from `world/`, `bench/` or the fixture's own media folder.
Real-run layout (the agent's runner, `negotiate/run.py`, and `store.py`): the screen opens a run's `run.db`,
reads the PO from `runs.state["pos"]` (or `po.json` beside it), and shows claim-check-blocked drafts from
`runs.state["blocked"]`. The agent gates on the PO ref only, so the owner sees one card per PO, including the
accept message it will release. Approve or Reject writes `approvals(ref=<po_id>)`, which `--approve ask` polls:
approve sends the held message with `approved_by="human"`, reject leaves it unsent (status "rejected").
A judge's typed reply goes to `human_inbound` and replaces the simulator for that thread.
Proved by `tests/ui/test_gate_e2e.py`, which runs the agent's runner in ask mode while the screen's API decides.
Catalogue and buyer come from `world/*.json` when present, else fixture data.
