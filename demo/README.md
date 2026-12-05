# Demo video

`demo/demo-final.mp4`: intro, "SIE at work" (a recorded live SIE session), the five cases, the measured comparison,
links. 2560x1440, 30 frames a second, under five minutes. The narration is the author's own voice; the captions are
in the picture and also in `demo/captions.srt`. What the build checked on the encoded file is in `demo/checks.md`.

## One command

```bash
nice -n 10 uv run python demo/build.py
```

It runs four steps, each a script that can be run on its own, and stops at the first that fails:

| step | script | what it does |
| --- | --- | --- |
| 0. lint | `uv run molbhav ui demo` | the storyboard against the run folders, the SIE session log and eval's summaries: a sentence may only say what those files show |
| 1. voice | `demo/narrate.py` | one clip per sentence, measured; from the audio: the timeline, the captions and the mastered track (-16 LUFS, peaks under -1 dBTP) |
| 2. picture | `demo/record_all.py` | every frame of the timeline rendered by frame index in one headless Chrome and captured as a lossless PNG; checked while recording; encoded with the voice |
| 3. checks | `demo/verify.py` | the encoded file: container, sharpness against the source frames, voice against captions, picture against voice |

If every check passes, the results are copied to where they are committed: `demo/demo-final.mp4`,
`demo/demo-final.redactions.txt`, `demo/captions.srt`, `demo/narration.md`, `demo/checks.md`, `demo/deck-still.png`
(the frame the pitch deck shows; then run `uv run molbhav ui deck`) and `docs/YOUTUBE.md` (title, description,
chapters and tags for an upload). Frames, clips and the speech recogniser's model are deleted afterwards unless
`--keep` is given. Everything else stays in `demo/out/` (git-ignored). About 10 minutes on this laptop.

## How it is built

Audio first. `storyboard.json` lists scenes, and in each scene *beats*: one spoken sentence (`say`) with its
*shots*, that is what the screen shows while it is spoken (which pane, what is revealed, what is ringed, what text
must be inside the ring). Numbers in a sentence are placeholders filled in code from the run folders
(`bench/results/final-demo1..5`), the SIE session log and eval's hold-out summaries.

The voice comes first and is measured. `demo/out/timeline.json` is computed from it: a beat starts when its
sentence starts and ends when it ends; a caption cue is the sentence being spoken; a shot tied to a word starts when
that word is heard. Nothing is stretched to fit a planned length. The picture is then rendered from that one file:
for frame *f* the recorder computes the state the page must be in and captures it (a 1280x720 CSS viewport at device
scale 2, so 2560x1440 with no scaling), and nothing in the page runs on a clock, so a slow capture cannot move the
picture against the voice. Captions, the scene header and the SIE tag are HTML in the page.

Run folders are copied before recording and no agent is running, so nothing on screen can change a recorded run.

## Voice engines

`voice.engine` in the storyboard, or `--engine` on `build.py` and `narrate.py`. Speech engines and the recogniser
run in isolated `uv` environments, so the project's dependencies don't change.

- **`recording`** (the committed video): a person's own reading. `uv run python demo/narrate.py --script` writes
  `demo/out/recording-script.md`, the lines to read. Put the audio in `demo/out/voice/` (one file or several, any
  format ffmpeg reads; the folder is git-ignored) and run the build. `demo/recording.py` cleans the audio gently
  (80 Hz high-pass, light noise reduction, soft gate, de-esser, 2:1 compression), listens to it with word times
  (faster-whisper `medium.en`) and finds every line by its words. When every line is there once and in order, the
  reading is kept as **one take**: nothing inside it is cut, moved or shortened, and the timeline follows the
  reader's own rhythm. Otherwise the last complete take of each line is cut out and the lines are laid end to end.
  `demo/out/voice/report.md` says what was heard for each line and which lines to look at; a line that was never
  said stops the build.
  - Captions are always the scripted sentence (`say`). Where the reader worded a sentence differently on purpose,
    the beat's `read` holds what was said; it is used only to find the sentence, so the timing is right.
  - The caption check then matches each cue to the speech as a whole sentence and reports the offset between the
    cue's start and the first word spoken; a few different words do not fail a cue.
- **`kokoro`**: Kokoro-82M through kokoro-onnx (weights Apache 2.0), voice and speed in `voice`. One-time model
  download (about 350 MB):

  ```bash
  mkdir -p ~/.cache/molbhav/tts/models && cd ~/.cache/molbhav/tts/models
  curl -LO https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx
  curl -LO https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
  ```

- **`piper`**, **`command`**: a Piper voice, or any program that turns text into a WAV (see `demo/tts.py`).

`pronounce.<engine>` in the storyboard respells words for a voice ("S-I-E"); captions are not affected.

## Checks

While recording (any failure aborts and nothing is encoded):

- **Redaction.** A script in every page boxes phone-number and GSTIN shapes before each frame is captured. The page
  text is scanned on every captured frame and a visible one stops the recording. Frames with a box on screen are
  listed in `demo/demo-final.redactions.txt`.
- **Picture against voice.** In the middle of every shot the ringed element must exist, lie fully inside the frame
  above the caption strip, be set in at least 15 px and contain the shot's `expect` strings; the caption on screen
  must be the sentence being spoken; the SIE tag must name a model the screen shows.

On the encoded file (`demo/verify.py`, results in `demo/checks.md`):

1. **Container**: 2560x1440, 30 fps, H.264 High, yuv420p, bt709, faststart; AAC 48 kHz stereo at -16 LUFS with true
   peaks at or under -1 dBTP; under 95 MB.
2. **Sharpness**: frames from every scene, still and moving, decoded and compared with the PNG they were encoded
   from; SSIM at least 0.98.
3. **Voice against captions**: the sound track is transcribed with word times; every cue's sentence must be heard
   inside the cue's window, starting within 0.6 s of the cue; every shot tied to a word must change within 0.6 s of
   the lead it was given.
4. **Picture against voice**: the recorder's table has no failure, and every frame of a cue's span was recorded
   with that caption.

`demo/out/review/` gets one decoded frame per beat for looking at.

## SIE in the video

- `sie_console.py` turns `bench/results/sie-live-2026-12-05/console.txt` (real calls to the local SIE container,
  recorded by `molbhav.sie.live_demo`) into a terminal page revealed step by step, with a side list of the calls and
  their real latencies. The text is not reworded; a GSTIN and a phone number are boxed.
- In the case scenes a green tag names the SIE model at work in each beat (`sie` in the storyboard); the counts a
  sentence quotes come from the run's transcript, and `run_checks` fail the build if a run did not do what its scene
  tells.

## Files

- `storyboard.json`: scenes, beats, shots, the voice, respellings, the deck frame, the YouTube text.
- `build.py`, `narrate.py`, `record_all.py`, `verify.py`: the build and its steps.
- `tts.py`, `recording.py`, `asr.py`: voice engines, a person's recording, the speech recogniser.
- `pages.py`, `stage.js`, `sie_console.py`: the pages that are recorded.
- `src/molbhav/ui/timeline.py`: filling the sentences, captions, the schedule, chapters (tests in `tests/ui/`).
- `out/` (git-ignored): everything generated; `out/voice/` holds the raw recording and is never deleted by a build.
