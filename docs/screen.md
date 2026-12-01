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
Real-run layout (checked on the agent's `g0-stub2` stub run, copied, not modified): the screen opens a run's
`run.db`, reads the purchase order from `po.json` beside it, and shows claim-check-blocked drafts from
`runs.state["blocked"]`. Approve/Reject write the `approvals` table; the agent's `--approve ask` approver must
poll it (proposed in `coord/inbox/agent/20261202-0100-ship-ui-read-api.md`, not yet confirmed by `agent`).
Catalogue and buyer come from `world/*.json` when present, else fixture data.
