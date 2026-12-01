# The owner's screen

`uv run molbhav ui fixture` writes a fake run (clearly fixture data) under the system temp directory;
`uv run molbhav ui serve --db <db> --run <run_id>` serves it at http://127.0.0.1:8765/ (localhost only).
Without `--db` it reads the agent's store (`MOLBHAV_DB`, default `bench/molbhav.db`).

- Left: one WhatsApp-style thread per supplier. Voice notes play, photos and PDFs show inline, and each
  inbound message shows how it was read (model, confidence, language, intent) and the quote lines taken
  from it. A box under each thread inserts a row into `human_inbound` so a judge can play that supplier.
- Middle: landed cost per unit for each item and supplier, recomputed by `molbhav.ledger` from the stored
  quote lines. Click a cell for the formula trail. Cells the ledger can't compute say what is missing.
- Right: the owner's inbox. Approve or Reject writes a row to `approvals`; the agent only proceeds when it
  reads "approve". Blocked messages and denied tool calls are listed.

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
