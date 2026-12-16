# Molbhav: reproduce

How to install, test and run Molbhav, and the commands behind every figure in [RESULTS.md](RESULTS.md). The
three-command quick start is in the [README](../README.md#run-it).

## Repository map

| folder | what is in it |
|---|---|
| `src/molbhav/` | the agent: `intake/` reads replies, `match/` matches item names, `ledger/` computes landed cost, `policy/` holds the owner's rules, `negotiate/` drafts and checks messages, `agent/` runs live sessions, `sie/` is the SIE client, `ui/` is the owner's console and the supplier page, `eval/` scores runs |
| `tests/` | the test suite, one folder per part of `src/molbhav/` |
| `world/` | the made-up market: catalogue, suppliers, scenarios, voice notes, photos and PDFs, and the supplier simulator's settings |
| `bench/` | every measured result (`bench/results/`), the hold-out sets and the read cache |
| `demo/` | the scripts that run, rehearse and record the demo, and the final-day runbook |
| `docs/` | architecture, the screen, prior art, the judge Q&A, the slides and the static replay site |
| `dev/` | one-off probes behind some results under `bench/results/`; not needed to run anything |

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/). uv reads the pinned version from `.python-version` and
fetches it if it is missing; the demo video build and one test use `pdftotext` (poppler-utils), and that test is
skipped without it.

## Install and test

```bash
uv sync --all-groups     # not plain `uv sync`: the `world` group holds piper-tts, which tests/sim and
                         # tests/world import to render demo voice notes
uv run pytest -q
uv run molbhav ui readme --check    # are the generated README blocks current, and are their inputs committed?
```

## See the owner's screen without running anything

The first command writes a fake run and prints the next command; the database is
`/tmp/molbhav-ui-fixture/fixture.db` and the run id is always `fixture-run`:

```bash
uv run molbhav ui fixture
uv run molbhav ui serve --db /tmp/molbhav-ui-fixture/fixture.db --run fixture-run     # http://127.0.0.1:8765/console?run=fixture-run
```

## See the screen on a recorded demo run

Each run folder keeps its own `run.db`, and the run id is the folder name under `bench/results/`. Copy it first: the
screen writes approvals into the database.

```bash
cp -r bench/results/final-demo1/demo1-hinglish-tmt-counter /tmp/demo1
uv run molbhav ui serve --db /tmp/demo1/run.db --run final-demo1     # http://127.0.0.1:8765/console?run=final-demo1
```

## Start the local SIE container

Molbhav uses a local Superlinked Inference Engine container for everything SIE serves (Whisper, OCR, docling,
embeddings, rerankers, classifiers). Start it once, before any live run.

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
  using. The code looks the container up by the name `precedent-sie`.
- The first use of each model downloads its weights into the `precedent-sie-hf-cache` volume (tens of gigabytes in
  total), and the first load of each heavy model is slow. Measured cold and warm times on the development laptop:
  [`bench/results/sie-smoke-2026-12-01/smoke-run1.json`](../bench/results/sie-smoke-2026-12-01/smoke-run1.json).
- `SIE_BASE_URL` in `.env` points the client at the container (default `http://localhost:8080`). An SIE Serverless
  key (`SIE_API_KEY`) routes the heavy readers and Gemma to SIE Serverless, as live sessions in the finals build
  do; `SIE_SERVERLESS=off` keeps everything local, which is how the round-1 results were measured.

## Run a demo scenario live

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
- **Time:** about 18 minutes on the development laptop (CPU only) for this one scenario; most of it is loading the
  heavy SIE models after the client restarts the container.

## Run the finals build live

The owner's console, with a phone page from which a person plays any supplier. Prerequisites: the SIE container
above, and `ANTHROPIC_API_KEY` and `SIE_API_KEY` in `.env`.

```bash
uv run python demo/final_day.py          # checks SIE, keeps it warm, serves the console on 127.0.0.1:8765
uv run python demo/final_day.py --lan    # the same, and reachable from phones on the same Wi-Fi
```

- **Owner:** type a request in the console (`/console`); the agent sends the enquiry to the suppliers.
- **Supplier:** open the judge page the script prints (`/judge?run=<run id>`) on a phone, pick a supplier and reply
  with text, a voice note, a photo of a rate slip or a PDF.
- **Settings:** the launch settings the script uses are `LAUNCH_ENV` in [`demo/final_day.py`](../demo/final_day.py).
- **Stop:** Ctrl-C stops the console and the warm loop. Nothing opens a tunnel or messages a real number.

## Benchmark commands

Method and configurations: [`bench/README.md`](../bench/README.md); full list: `uv run molbhav eval --help`. The live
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
