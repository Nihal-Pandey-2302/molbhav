# Publishing checklist

The checks we ran before publishing this repository: a secret scan over the tree and the whole history, the repo
description, and the brief checked item by item. It is kept in the repo so the checks can be repeated. Nothing in
this file publishes anything; publishing and submitting were done by hand.

## 1. Scan for secrets (run on the final tree)

```bash
uv run python docs/publish/scan_secrets.py     # exit 0 = clean; never prints secret values
```

It checks the working tree (tracked and untracked, not ignored) and the whole git history for key-shaped
strings (Anthropic, OpenAI-style, GitHub, AWS, Google, Slack, private-key blocks, bearer tokens,
`key = "..."` assignments), the exact values in your local `.env`, and `.env` ever being committed. It also
prints `warn:` lines for anything shaped like an Indian mobile number: these never fail the scan, but
the project rule is that no real number is in the repo, so check each one is a fake.
If it finds something in history, rotate that key first, then rewrite history before pushing.

Also look by hand at: `git ls-files | grep -iE 'env|secret|key|token|pem'`; `.env.example` (placeholders
only); `bench/spend.jsonl` and any run folder (transcripts must hold no real names or numbers); anything in
`demo/` that shows a terminal or browser (no keys, no paths outside the repo).
The demo suppliers, prices and people are simulated: say so in the README.

## 2. Repo description and topics (paste into GitHub)

**Description:**
Buying agent for small Indian businesses: reads supplier quotes from WhatsApp text, voice notes, photos and PDFs, compares true landed cost, and bargains inside the owner's limits.

**Topics:** `agentic-ai` `procurement` `negotiation` `whatsapp` `india` `multilingual` `hindi` `marathi` `superlinked` `sie` `llm-agents` `guardrails` `infer-a-thon`

**Website:** the demo video link, https://youtu.be/-5n5E1i2t0w

## 3. Checklist against the brief (Track 1 of the organisers' problem statements)

Mark each from the final tree, not from memory.

- [ ] Repo is public.
- [ ] `LICENSE` is Apache 2.0 (in the tree) and `pyproject.toml` says `Apache-2.0`.
- [ ] README starts with the title and then the four lines `Workflow:`, `Input:`, `Action:`, `Proof:`, one list item each.
- [ ] README contains the exact sentence "Superlinked has permission to republish this project as an example."
- [ ] README names the closest product in the world and what ours handles that it doesn't (`docs/prior-art.md`).
- [ ] Uses SIE, and the README says which capabilities and what happens without it (`no_sie` config).
- [ ] Reads at least three input formats and two languages (text, voice, photo, PDF; Hindi, Marathi, Hinglish).
- [ ] Pulls typed records (quote lines with spans), not paragraphs.
- [ ] Matches messy names to the catalogue with a score, and says so when it can't.
- [ ] Decides from rules and history, with the reason shown.
- [ ] Replies in the supplier's language; a guard checks every outgoing message; anything committing money waits for the owner.
- [ ] Produces structured JSON (`po.json`, `run.json`) alongside the messages.
- [ ] Demo shows five cases across three formats and two languages.
- [ ] Demo shows one messy reference matched, one unclear case where it asks, one case held by a rule, and the final output and messages.
- [ ] Every number in the README and docs came from a script under `bench/results/`; none typed by hand.
- [ ] Limitations section says what it got wrong, and that suppliers are simulated.
- [ ] Clean-clone reproduction: fresh clone, `uv sync`, the README's commands work.
- [ ] CI is green on the public repo.
- [ ] `docs/publish/scan_secrets.py` exits 0 and its `warn:` lines are reviewed.
- [ ] Video length, format and submission place and time confirmed with the organisers' instructions.
- [ ] Luma registration done; Kiro RSVP form filled in by Dec 5.
