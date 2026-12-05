#!/usr/bin/env python3
"""The demo's voice: text in, WAV out. The one place a speech engine is named.

`demo/storyboard.json` picks the engine and voice (`voice.engine`, `voice.voice`, and any options the engine
takes). `synth()` turns a list of sentences into one WAV per sentence, trimmed of leading and trailing silence,
at 48 kHz mono, and reports each clip's length and the pauses inside it. Everything downstream (timeline,
captions, recording, checks) is computed from those lengths, so switching the voice is: change `voice` in the
storyboard, add its respellings under `pronounce.<engine>`, run `demo/build.py`.

Engines (add one by adding a function to ENGINES):

- `kokoro`: Kokoro-82M through kokoro-onnx (weights Apache 2.0). Options: `voice` (af_heart), `speed`, `lang`.
  Models in ~/.cache/molbhav/tts/models/ (download commands in demo/README.md).
- `piper`: a Piper voice. Options: `model` (path to the .onnx; its .json beside it), `speed`.
- `command`: any program. Options: `cmd`, a list of arguments in which `{text}`, `{text_file}` and `{out}` are
  replaced (the text is also given on stdin), and optionally `with`, a list of packages for an isolated uv
  environment to run it in.

- `recording`: no speech engine at all, but a person's own reading, cut into the same per-sentence clips from
  the audio files in demo/out/voice/ (see recording.py). Options: `asr_model` (medium.en), `asr_names`, `dir`.

Speech engines run in an isolated uv environment (`uv run --isolated --no-project --with ...`), so the project's
dependencies don't change. Raw clips are cached by engine, options and text in ~/.cache/molbhav/tts/clips/
(a clip does not depend on the timeline; nothing that does is cached).
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CACHE = Path.home() / ".cache" / "molbhav" / "tts"
MODELS = CACHE / "models"
SR = 48000
# options that do not change what a speech engine says (a clip is cached by the others)
TIMING_KEYS = {"gap_s", "scene_gap_s", "scene_in_s", "lead_s", "tail_s", "cue_lead_s", "lufs", "threads", "align",
               "asr_model", "asr_names", "asr_prompt", "dir"}


# ---------------------------------------------------------------- engines (each runs inside its own environment)

def _kokoro(job: dict) -> None:
    import onnxruntime as ort
    import soundfile as sf
    from kokoro_onnx import Kokoro

    v = job["voice"]
    opt = ort.SessionOptions()
    opt.intra_op_num_threads = v.get("threads", 4)
    opt.inter_op_num_threads = 1
    sess = ort.InferenceSession(str(MODELS / "kokoro-v1.0.onnx"), opt, providers=["CPUExecutionProvider"])
    k = Kokoro.from_session(sess, str(MODELS / "voices-v1.0.bin"))
    for it in job["items"]:
        audio, sr = k.create(it["say"], voice=v.get("voice", "af_heart"), speed=v.get("speed", 1.0),
                             lang=v.get("lang", "en-us"))
        sf.write(it["out"], audio, sr)
        print(f"  {it['id']}: {len(audio) / sr:.2f}s", flush=True)


def _piper(job: dict) -> None:
    import wave

    from piper import PiperVoice

    v = job["voice"]
    voice = PiperVoice.load(str(Path(v["model"]).expanduser()))
    for it in job["items"]:
        with wave.open(it["out"], "wb") as w:
            try:  # piper-tts 1.3 and later
                from piper import SynthesisConfig

                voice.synthesize_wav(it["say"], w, syn_config=SynthesisConfig(length_scale=1 / v.get("speed", 1.0)))
            except ImportError:
                voice.synthesize(it["say"], w, length_scale=1 / v.get("speed", 1.0))
        print(f"  {it['id']}", flush=True)


def _command(job: dict) -> None:
    v = job["voice"]
    for it in job["items"]:
        tf = Path(it["out"]).with_suffix(".txt")
        tf.write_text(it["say"])
        cmd = [a.replace("{text}", it["say"]).replace("{text_file}", str(tf)).replace("{out}", it["out"])
               for a in v["cmd"]]
        subprocess.run(cmd, input=it["say"], text=True, check=True)
        tf.unlink()
        print(f"  {it['id']}", flush=True)


ENGINES = {
    "kokoro": {"run": _kokoro, "with": ["kokoro-onnx==0.6.1", "soundfile==0.13.1"],
               "needs": [MODELS / "kokoro-v1.0.onnx", MODELS / "voices-v1.0.bin"]},
    "piper": {"run": _piper, "with": ["piper-tts"], "needs": []},
    "command": {"run": _command, "with": [], "needs": []},
}


# ---------------------------------------------------------------- the interface

def synth(items: list[dict], out_dir: Path, voice: dict) -> dict[str, dict]:
    """Speak `items` ([{"id", "say"}]) with the engine named in `voice`. Writes `<out_dir>/<id>.wav` (48 kHz mono,
    silence trimmed) and returns `{id: {"dur": seconds, "pauses": [[start, end], ...], "path": str}}` (the
    `recording` engine adds `"words"`: when each word of the clip is said)."""
    name = voice["engine"]
    if name == "recording":  # a person's own voice: the clips are cut from their audio files (recording.py)
        import recording

        return recording.synth(items, out_dir, voice)
    if name not in ENGINES:
        raise SystemExit(f"unknown voice engine '{name}'; known: {', '.join(ENGINES)}, recording")
    eng = ENGINES[name]
    for f in eng["needs"]:
        if not Path(f).is_file():
            raise SystemExit(f"missing {f}; see demo/README.md (Voice)")
    out_dir.mkdir(parents=True, exist_ok=True)
    clips = CACHE / "clips"
    clips.mkdir(parents=True, exist_ok=True)
    opts = {k: v for k, v in voice.items() if k not in TIMING_KEYS}
    key = lambda it: hashlib.sha1(json.dumps([opts, eng["with"], it["say"]], sort_keys=True).encode()).hexdigest()
    todo = [it for it in items if not (clips / f"{key(it)}.wav").is_file()]
    if todo:
        with tempfile.TemporaryDirectory(prefix="tts-", dir=CACHE) as tmp:
            job = Path(tmp) / "job.json"
            job.write_text(json.dumps({"voice": voice, "items": [
                {"id": it["id"], "say": it["say"], "out": str(Path(tmp) / f"{key(it)}.wav")} for it in todo]},
                ensure_ascii=False))
            deps = [*eng["with"], *voice.get("with", [])]
            cmd = ["uv", "run", "--isolated", "--no-project", "--python", "3.12"]
            for d in deps:
                cmd += ["--with", d]
            print(f"speaking {len(todo)} of {len(items)} sentences with {name} ({len(items) - len(todo)} cached)", flush=True)
            subprocess.run([*cmd, "python", "-I", str(Path(__file__).resolve()), "--run", name, str(job)], check=True)
            for it in todo:
                shutil.move(str(Path(tmp) / f"{key(it)}.wav"), clips / f"{key(it)}.wav")
    out = {}
    for it in items:
        dst = out_dir / f"{it['id']}.wav"
        dur, pauses = finish(clips / f"{key(it)}.wav", dst)
        out[it["id"]] = {"dur": dur, "pauses": pauses, "path": str(dst)}
    return out


def finish(raw: Path, dst: Path) -> tuple[float, list[list[float]]]:
    """Resample an engine's clip to 48 kHz mono, trim the silence around the speech (keeping 30 ms before and
    120 ms after), write it, and return its length and the pauses inside it (seconds from its start)."""
    import wave

    import numpy as np

    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(raw), "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(pcm, dtype=np.int16)
    hop = SR // 100  # 10 ms
    n = len(x) // hop
    env = np.sqrt((x[:n * hop].astype(np.float64).reshape(n, hop) ** 2).mean(axis=1)) / 32768
    loud = env > max(0.004, 0.02 * float(env.max() if n else 0))
    idx = np.flatnonzero(loud)
    if not idx.size:
        raise SystemExit(f"{raw}: the engine produced silence")
    a = max(int(idx[0]) * hop - int(0.03 * SR), 0)
    b = min((int(idx[-1]) + 1) * hop + int(0.12 * SR), len(x))
    y = x[a:b]
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(y.tobytes())
    # pauses: runs of at least 90 ms below the threshold, strictly inside the speech
    pauses, run = [], None
    for i in range(int(idx[0]), int(idx[-1]) + 1):
        if not loud[i]:
            run = i if run is None else run
        elif run is not None:
            if i - run >= 9:
                pauses.append([round((run * hop - a) / SR, 3), round((i * hop - a) / SR, 3)])
            run = None
    return round(len(y) / SR, 3), pauses


def main() -> int:
    if len(sys.argv) == 4 and sys.argv[1] == "--run":  # inside the engine's environment
        ENGINES[sys.argv[2]]["run"](json.loads(Path(sys.argv[3]).read_text()))
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
