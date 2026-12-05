# Demo

Under five minutes: intro, "SIE at work" (a recorded live SIE session), the five cases from `coord/PLAN.md`, the
measured comparison, outro.
The brief states no video length or format (open item in `coord/NEEDS-USER.md`); this pipeline makes a
1080p H.264 mp4 with burned-in captions, and the `.vtt`/`.srt` stay separate.

## Files

- `storyboard.json`: scene order, seconds, caption templates, and per-case `expect` checks and brief `tags`.
  Fill the `TODO-*` run folder, summary path and scenario ids when real runs exist.
- `export.sh`: raw recording plus captions to mp4 (ffmpeg; checked on a generated clip, not yet on a real recording).
- `out/` (git-ignored): generated `captions.vtt`, `captions.srt`, `plan.md`, `problems.txt`.

## Steps

1. Run the five demo scenarios and the final comparison so `bench/results/<run>/<scenario>/` holds
   `run.json`, `transcript.jsonl`, `audit.jsonl`, `po.json`, `run.db`, and eval's `summary.json` exists.
2. Set `run_dir`, `summary` and the scenario ids in `storyboard.json`.
3. `uv run molbhav ui demo`. Captions quote only those files. It exits 1 and writes the reason into the caption
   if a run folder is missing, a scene's `expect` check fails (e.g. a case captioned "asks instead of guessing"
   with no ask in its transcript), or the brief isn't covered: five cases, three input formats, two languages,
   and scenes tagged matched, asks, held and final. `problems.txt` lists everything unmet.
4. Capture: `plan.md` gives the screen command for each scene (`molbhav ui serve --db <folder>/run.db --run <id>`).
   Record with GNOME's screen recorder (Ctrl+Shift+Alt+R) or OBS, following the scene seconds.
   TODO: rehearse once real runs exist; the live "play a supplier" moment is not in the storyboard yet.
5. Export: `demo/export.sh raw.webm demo/out/captions.srt demo/final.mp4`.

## Dry-run recorder

`uv run python demo/record.py` replays one run folder (default `bench/results/final-demo1`, scene `case1`) on the screen in one
headless Chrome at 5 frames a second, burns in the storyboard's captions with ffmpeg, and writes `demo/out/demo1-dryrun.mp4`
(about 45 s, git-ignored). It copies the run first, so the Approve click never touches the original, and no agent is running,
so approving releases nothing (the video says so). It replays a finished run: threads are not shown arriving live.
Final recordings follow the frozen runs.

## SIE in the video

- `sie_console.py` turns `bench/results/sie-live-2026-12-05/console.txt` (real calls to the local SIE container,
  recorded by `molbhav.sie.live_demo`) into a terminal page revealed step by step, with a side list of the calls and
  their real latencies. The text is not reworded; a GSTIN and phone number are boxed. Preview: `uv run python
  demo/sie_console.py --all`.
- Each case scene has `sie_captions`: a green line at the bottom of the caption bar naming the SIE model at each step,
  with counts from the run's transcript (`n_read_whisper`, `n_read_ocr`, `n_read_docling`, `n_intent`, `n_match`,
  `n_guard`); `expect` checks such as `n_guard>=1` fail the build if the run did not do it.
- Redaction: `record_all.py` adds a script to every page that boxes phone-number and GSTIN shapes before each frame
  is captured, refuses to encode if any frame's page text still shows one, and lists the frames with a box on screen
  in `demo/out/demo-final.redactions.txt`.

## Full recording

`uv run python demo/record_all.py` records the whole storyboard to `demo/out/demo-final.mp4`: title cards, each case on
the screen, the hold-out table, captions in a bar below. It captures exactly the planned frames per scene (5 a second), so
the length is exactly the storyboard's seconds and captions stay aligned; it refuses to start if a run folder lacks
`run.json`. Run it niced when someone is using the machine: `nice -n 19 uv run python demo/record_all.py`.
