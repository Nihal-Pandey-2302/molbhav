#!/usr/bin/env python3
"""Make the synthetic recording that tests/ui/test_recording.py is checked against, and try the `recording`
voice engine on it end to end.

A speech engine reads the lines of two scenes (Kokoro, see demo/tts.py). The clips are strung together the way
a person reading aloud might produce them:

- uneven gaps between the lines, room noise under everything, a click in one gap, the whole thing quiet;
- one line fumbled: its first part, a pause, then the whole line again;
- one line said twice in full (the second take is the one to keep);
- one line with a pause of 1.6 s in the middle of it;
- one line of the script never said (it is asked for, to see it reported as missing).

The result is given to demo/recording.py as if it were demo/out/voice/all.wav (in a scratch folder, not there).
What the recogniser heard goes to tests/ui/fixtures/recording/heard.json and what was done to each line to
lines.json; the tests replay the alignment on those without any audio or model.

With --all, instead: the whole script as one such recording (nothing left unsaid), through demo/narrate.py with
the `recording` engine and then verify.py's voice-against-captions check on the mixed track. Nothing is written
outside --work.

Usage: nice -n 10 uv run python tests/ui/fixtures/make_recording_fixture.py [--model medium.en] [--work DIR] [--all]
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "demo"))
import asr
import recording
import tts

from molbhav.ui import timeline as T

OUT = Path(__file__).resolve().parent / "recording"
SB = ROOT / "demo" / "storyboard.json"
SCENES = ("intro", "sie")
FUMBLE, TWICE, PAUSE, UNSAID = "intro-03", "sie-02", "intro-06", "sie-05"
TTS = {"engine": "kokoro", "voice": "af_heart", "speed": 1.0, "lang": "en-us"}


def _wav(path: str):
    with wave.open(path) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def _silence(seconds: float):
    return np.zeros(int(seconds * tts.SR), dtype=np.float32)


def render(lines: list[dict], clips: dict[str, dict], unsaid: str | None, path: Path) -> dict:
    """String the clips together as a person's reading (see the module text) and write it to `path`.
    Returns, per line, what was done to it and where its kept take is."""
    rng = np.random.default_rng(7)
    parts, did, t = [_silence(1.1)], {}, 1.1
    for b in lines:
        if b["id"] == unsaid:
            did[b["id"]] = {"what": "never said"}
            continue
        x, c = _wav(clips[b["id"]]["path"]), clips[b["id"]]
        middle = min(c["pauses"], key=lambda p: abs(p[0] - 0.5 * c["dur"]), default=[0.5 * c["dur"]])[0]
        if b["id"] == FUMBLE:  # the first part, up to a pause near the middle, then the whole line again
            parts += [x[:int(middle * tts.SR)], _silence(1.3)]
            did[b["id"]] = {"what": "fumbled, then said again", "first_try": [round(t, 2), round(t + middle, 2)]}
            t += middle + 1.3
        if b["id"] == TWICE:
            parts += [x, _silence(0.9)]
            did[b["id"]] = {"what": "said twice", "first_take": [round(t, 2), round(t + c["dur"], 2)]}
            t += c["dur"] + 0.9
        if b["id"] == PAUSE:  # 1.6 s of nothing at a pause inside the line
            x = np.concatenate([x[:int(middle * tts.SR)], _silence(1.6), x[int(middle * tts.SR):]])
            did[b["id"]] = {"what": "a pause of 1.6 s inside", "pause_at": round(t + middle, 2)}
        gap = float(rng.uniform(0.5, 1.6))
        did.setdefault(b["id"], {"what": "said once"})["kept_take"] = [round(t, 2), round(t + len(x) / tts.SR, 2)]
        parts += [x, _silence(gap)]
        t += len(x) / tts.SR + gap
    y = np.concatenate(parts) * 0.35                                 # a quiet recording
    y += rng.normal(0, 0.0012, len(y)).astype(np.float32)           # room noise
    k = int(did[lines[1]["id"]]["kept_take"][1] * tts.SR) + 9000     # a click in the gap after the second line
    y[k:k + 40] += 0.5
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(tts.SR)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())
    return did


def fixture(work: Path, model: str) -> int:
    sb = json.loads(SB.read_text())
    bd = T.board(SB, engine="recording")  # `say` is the line as a person reads it
    spoken = [b for b in T.board(SB, engine=TTS["engine"])["beats"] if b["scene"] in SCENES]
    lines = [b for b in bd["beats"] if b["scene"] in SCENES]
    clips = tts.synth([{"id": b["id"], "say": b["say"]} for b in spoken], work / "tts", TTS)
    voice_dir = work / "voice"
    did = render(lines, clips, UNSAID, voice_dir / "all.wav")
    voice = {"engine": "recording", "dir": str(voice_dir), "asr_model": model, "asr_prompt": bd["asr_prompt"],
             "asr_names": sb["voice"].get("asr_names", [])}
    items = [{"id": b["id"], "say": b["say"], "text": b["text"]} for b in lines]
    try:
        recording.synth(items, work / "clips", voice)
        raise RuntimeError("the unsaid line was not reported as missing")
    except SystemExit as e:
        print(f"as expected, the engine stopped:\n{e}\n")
    got = recording.synth([it for it in items if it["id"] != UNSAID], work / "clips", voice)
    heard = next(iter(asr.words([voice_dir / "work" / "all-wav.wav"], prompt=voice["asr_prompt"], model=model,
                                cache_dir=voice_dir / "work").values()))
    rep = json.loads((voice_dir / "report.json").read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "heard.json").write_text(json.dumps({"model": model, "words": heard}, ensure_ascii=False))
    (OUT / "lines.json").write_text(json.dumps({
        "made_by": "tests/ui/fixtures/make_recording_fixture.py", "asr_names": voice["asr_names"],
        "lines": [{"id": b["id"], "say": b["say"], "text": b["text"]} | did[b["id"]]
                  | ({"cut": [got[b["id"]]["cut_from"], got[b["id"]]["cut_to"]], "clip_s": got[b["id"]]["dur"],
                      "pauses_shortened": got[b["id"]]["pauses_shortened"]} if b["id"] in got else {}) for b in lines]},
        ensure_ascii=False, indent=1))
    shutil.copyfile(voice_dir / "report.md", OUT / "report.md")
    print((voice_dir / "report.md").read_text())
    for b in lines:
        if b["id"] in got:
            d = did[b["id"]]
            print(f"{b['id']}: {d['what']}; said at {d['kept_take']}, cut at [{got[b['id']]['cut_from']}, {got[b['id']]['cut_to']}], "
                  f"clip {got[b['id']]['dur']} s, pauses shortened {got[b['id']]['pauses_shortened']}")
    return 1 if [r for r in rep["lines"] if r["verdict"] in ("misread", "missing")] else 0


def whole(work: Path, model: str) -> int:
    import narrate
    import verify

    spoken = T.board(SB, engine=TTS["engine"])["beats"]
    clips = tts.synth([{"id": b["id"], "say": b["say"]} for b in spoken], work / "tts", TTS)
    did = render(spoken, clips, None, work / "voice-all" / "all.wav")
    tl = narrate.build(SB, work / "out-all", voice={"engine": "recording", "dir": str(work / "voice-all"), "asr_model": model})
    res = verify.check_voice(work / "out-all" / "narration.wav", tl, tl["asr_prompt"])
    rep = json.loads((work / "voice-all" / "report.json").read_text())
    (work / "out-all" / "voice-check.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print((work / "voice-all" / "report.md").read_text().split("## All lines")[0])
    for r in rep["lines"]:
        d = did[r["id"]]
        off = (round(r["at"][0] - d["kept_take"][0], 2), round(r["at"][1] - d["kept_take"][1], 2))
        if d["what"] != "said once" or r["verdict"] != "ok" or abs(off[0]) > 0.15 or abs(off[1]) > 0.2:
            print(f"line {r['line']} {r['id']}: {d['what']}; verdict {r['verdict']}; cut against where it was put: {off[0]:+} s, {off[1]:+} s")
    print(f"timeline {T.clock(tl['total_s'])}; {tl['speech']}; audio {tl['audio']}")
    print(f"voice against captions ({res['model']}): {len(res['cues'])} cues, failed {res['failed_cues']}, worst offset {res['worst_offset']} s "
          f"at {res['worst_offset_at']}; shots tied to a word: {len(res['shots'])}, failed {res['failed_shots']}, worst error "
          f"{res['worst_shot_error']} s at {res['worst_shot_at']}")
    return 0 if res["ok"] else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="medium.en")
    ap.add_argument("--work", help="a folder to build in and keep (what was heard is cached there); default: a temporary one")
    ap.add_argument("--all", action="store_true", help="the whole script as one recording, through narrate.py and the "
                    "voice-against-captions check, instead of the fixture")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="rec-fixture-") as scratch:
        work = Path(a.work or scratch)
        work.mkdir(parents=True, exist_ok=True)
        return whole(work, a.model) if a.all else fixture(work, a.model)


if __name__ == "__main__":
    raise SystemExit(main())
