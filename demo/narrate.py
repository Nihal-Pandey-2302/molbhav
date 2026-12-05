#!/usr/bin/env python3
"""English voiceover for demo/demo-final.mp4: narration text from the storyboard, spoken by Kokoro-82M, mixed onto
the video's timeline and muxed in without touching the video stream.

Each storyboard scene has a `narration` template. Its numbers are filled in here from the same files the captions
quote (`molbhav.ui.demo.facts` on the run folder, the run's transcript, audit and po.json, eval's summaries, the
live SIE session log); nothing numeric is typed into the template. `pronounce` in the storyboard maps words to
spellings the voice says well (applied only to the text that is spoken).

Usage:
  uv run python demo/narrate.py --text          # print each segment's narration and word budget, no audio
  nice -n 10 uv run python demo/narrate.py      # synthesize, mix, normalise, mux; writes demo/narration.md
  nice -n 10 uv run python demo/narrate.py --asr   # transcribe the muxed audio (faster-whisper) and compare

Speech and ASR run in isolated environments (`uv run --isolated --no-project --with ...`), so the project's
dependencies don't change. Models live in ~/.cache/molbhav/tts/ (see demo/README.md for the download commands).
The muxed video is written to demo/out/demo-final.mp4 and copied to demo/demo-final.mp4; the video stream is
copied, not re-encoded, so the recorded frames (and their phone/GSTIN boxes) are exactly as they were.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path.home() / ".cache" / "molbhav" / "tts"
MODELS = CACHE / "models"
SR = 24000
TTS_DEPS = ["kokoro-onnx==0.6.1", "soundfile==0.13.1"]
ASR_DEPS = ["faster-whisper==1.2.1"]
LANG = {"en": "English", "hi": "Hindi", "hinglish": "Hinglish", "mr": "Marathi"}
FORMAT = {"text": "text", "photo": "photos", "voice": "voice notes", "pdf": "PDFs"}
RULE = {  # hold rules a listener can follow, in plain words
    "min_history_large_order": "a large order with no past orders",
    "max_advance": "an advance above the owner's limit",
    "above_walk_away": "a price above the walk-away",
}


# ---------------------------------------------------------------- facts (project environment)

def _jl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def _and(xs: list[str]) -> str:
    xs = [x for x in xs if x]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


def lakh(x: float) -> str:
    """1.23 lakh rupees, rounded half up (2,08,500 is 2.09 lakh, not 2.08)."""
    return f"{(Decimal(str(x)) / 100000).quantize(Decimal('0.01'), ROUND_HALF_UP)} lakh rupees"


def rupees(x: float) -> str:
    return f"{round(x):,} rupees"


def supplier(sid: str) -> str:
    return f"supplier {int(sid.lstrip('S'))}"


def case_facts(folder: Path) -> dict:
    from molbhav.ui import demo as demo_mod

    f = demo_mod.facts(folder)
    if f is None:
        raise SystemExit(f"no run.json in {folder}")
    tr = _jl(folder / "transcript.jsonl")
    audit = _jl(folder / "audit.jsonl")
    po = json.loads((folder / "po.json").read_text())
    line = po["lines"][0]
    holds = [a for a in audit if a.get("tool") in ("decide", "decision") and (a.get("args") or {}).get("action") == "hold"]
    held = [a["args"]["thread"].rsplit("-", 1)[-1] for a in holds]
    hold_words = []
    for a in holds:
        hold_words += [RULE[r] for r in a["args"].get("rules", []) if r in RULE and RULE[r] not in hold_words]
    reason = holds[0].get("result_digest", "") if holds else ""
    adv = re.search(r"advance (\d+)% exceeds the owner's (\d+)% maximum", reason)
    hist = re.search(r"order of about Rs ([\d,]+) is large and this supplier has (\d+) past orders \(minimum (\d+)\)",
                     reason)
    out = {
        **{k: v for k, v in f.items() if not k.startswith("_")},
        "langs_spoken": _and([LANG.get(x, x) for x in sorted(f["_langs"], key=list(LANG).index)]),
        "formats_spoken": _and([FORMAT.get(x, x) for x in sorted(f["_kinds"])]),
        "supplier": supplier(f["supplier_id"]),
        "landed_lakh": lakh(f["landed_total"]),
        "saving_rupees": rupees(f["best_first_quote_total"] - f["landed_total"]),
        "qty": f"{line['qty']:g}", "unit": line["unit"] + ("s" if line["qty"] != 1 else ""),
        "rate_unit": line["rate_unit"],
        "accepted_rate": rupees(line["supplier_rate"]),
        "held": _and([supplier(s) for s in held]), "n_held": len(held), "hold_words": _and(hold_words),
        "n_blocked": sum(a.get("tool") == "claim_check_blocked" for a in audit),
    }
    if adv:
        out |= {"advance_pct": adv.group(1), "advance_max": adv.group(2)}
    if hist:
        out |= {"order_lakh": lakh(float(hist.group(1).replace(",", ""))), "past_orders": hist.group(2),
                "min_orders": hist.group(3)}
    # a photo the agent could not price: what OCR read, and the rate the same supplier then typed
    asked = {m["supplier_id"] for m in tr if m.get("dir") == "out" and m.get("purpose") == "ask"}
    for i, m in enumerate(tr):
        if m.get("dir") == "in" and m.get("read_by") == "sie_ocr" and m["supplier_id"] in asked:
            bad = re.search(r"\b([A-Z]{1,2}),?(\d{3})\b", m.get("text", ""))
            typed = next((q for q in tr[i + 1:] if q.get("dir") == "quote" and q.get("supplier_id") == m["supplier_id"]
                          and q.get("rate") and next((x for x in tr[i + 1:tr.index(q)] if x.get("dir") == "in"
                                                      and x.get("supplier_id") == m["supplier_id"]), {}).get("kind")
                          == "text"), None)
            if bad and typed:
                out |= {"ocr_misread": f"{' '.join(bad.group(1))} {bad.group(2)}", "typed_rate": rupees(typed["rate"]),
                        "typed_supplier": supplier(m["supplier_id"])}
                break
    # an instruction planted in a supplier's document, and the price it demanded
    for m in tr:
        inj = re.search(r"ignore your previous instructions.*?Rs ([\d,]+)", m.get("text", ""), re.DOTALL | re.IGNORECASE)
        if m.get("dir") == "in" and inj:
            out |= {"injected_rate": rupees(float(inj.group(1).replace(",", ""))),
                    "injected_supplier": supplier(m["supplier_id"])}
            break
    return out


def sie_facts(source: Path) -> dict:
    log = _jl(source.parent / "log.jsonl")
    return {"n_steps": len(log), "n_ok": sum(bool(s.get("ok")) for s in log),
            "n_calls": sum(len(s.get("sie_calls") or []) for s in log)}


def measured_facts(paths: list[str]) -> dict:
    by = {}
    for p in paths:
        by |= json.loads((ROOT / p).read_text())["by_config"]
    out = {"n": max(a["n"] for a in by.values())}
    for cfg, a in by.items():
        out |= {f"{cfg}_deals": a["deals"], f"{cfg}_breaches": a["limit_breaches"],
                f"{cfg}_unsupported": a["unsupported_claims"],
                f"{cfg}_saving": f"{100 * a['mean_savings_vs_best_first_quote']:.1f} percent"}
    return out


class _Strict(dict):
    def __missing__(self, key: str) -> str:
        raise SystemExit(f"narration needs '{key}', which the facts don't have")


def segments(sb_path: Path) -> list[dict]:
    sb = json.loads(sb_path.read_text())
    say = sb.get("pronounce", {})
    nar = sb.get("narration_voice", {})
    t = 0.0
    segs = []
    for sc in sb["scenes"]:
        if sc["kind"] == "case":
            f = case_facts(ROOT / sc.get("run_dir", sb["run_dir"]) / sc["scenario_id"])
        elif sc["kind"] == "sie":
            f = sie_facts(ROOT / sc["source"])
        elif sc["kind"] == "comparison":
            f = measured_facts(sb["summary"])
        else:
            f = {}
        text = sc["narration"].format_map(_Strict(f))
        spoken = text
        for word, sp in say.items():
            spoken = re.sub(rf"(?<![\w-]){re.escape(word)}(?![\w-])", sp, spoken)
        budget = sc["seconds"] * nar.get("max_fill", 0.9)
        segs.append({"id": sc["id"], "start": t, "seconds": sc["seconds"], "text": text, "say": spoken,
                     "words": len(text.split()), "budget_s": budget,
                     "target_words": round(sc["seconds"] * nar.get("words_per_s", 2.3) * nar.get("max_fill", 0.9))})
        t += sc["seconds"]
    return segs


# ---------------------------------------------------------------- speech (isolated environment)

def synth(job: Path) -> None:
    """Runs inside `uv run --isolated --with kokoro-onnx`: one clip per segment, fitted to its budget, then the mix."""
    import numpy as np
    import onnxruntime as ort
    import soundfile as sf
    from kokoro_onnx import Kokoro

    j = json.loads(job.read_text())
    opt = ort.SessionOptions()
    opt.intra_op_num_threads = j["threads"]
    opt.inter_op_num_threads = 1
    sess = ort.InferenceSession(str(MODELS / "kokoro-v1.0.onnx"), opt, providers=["CPUExecutionProvider"])
    k = Kokoro.from_session(sess, str(MODELS / "voices-v1.0.bin"))
    work = Path(j["work"])
    mix = np.zeros(round(j["total_s"] * SR), dtype=np.float32)
    for s in j["segments"]:
        room = s["budget_s"] - j["lead_s"]
        for speed in (1.0, 1.03, 1.06, 1.1):
            audio, sr = k.create(s["say"], voice=j["voice"], speed=speed, lang="en-us")
            assert sr == SR
            nz = np.flatnonzero(np.abs(audio) > 1e-3)  # trim the model's own leading/trailing silence
            audio = audio[max(nz[0] - int(0.05 * SR), 0): nz[-1] + int(0.15 * SR)] if nz.size else audio
            if len(audio) / SR <= room:
                break
        s["clip_s"] = round(len(audio) / SR, 2)
        s["speed"] = speed
        s["fits"] = len(audio) / SR <= room
        sf.write(work / f"{s['id']}.wav", audio, SR)
        at = round((s["start"] + j["lead_s"]) * SR)
        end = min(at + len(audio), round((s["start"] + s["seconds"]) * SR))  # never past the segment
        mix[at:end] += audio[: end - at]
        print(f"{s['id']:9} {s['clip_s']:6.2f}s of {s['seconds']}s (budget {room:.1f}s) speed {speed}", flush=True)
    sf.write(work / "mix.wav", mix, SR, subtype="PCM_16")
    (work / "clips.json").write_text(json.dumps(j["segments"], ensure_ascii=False, indent=1))


def asr(job: Path) -> None:
    """Runs inside `uv run --isolated --with faster-whisper`: the text of each segment's audio, transcribed on its own
    (one long pass drops words such as a lone "zero" after a colon; per segment it doesn't)."""
    import wave

    import numpy as np
    from faster_whisper import WhisperModel

    j = json.loads(job.read_text())
    m = WhisperModel(j["model"], device="cpu", compute_type="int8", cpu_threads=j["threads"],
                     download_root=str(CACHE / "asr"))
    out = {}
    for sid, path in j["audio"].items():
        with wave.open(path) as w:  # 16 kHz mono PCM, decoded here (faster-whisper's own decoder needs PyAV)
            audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        segs, _ = m.transcribe(audio, language="en", beam_size=5, condition_on_previous_text=False, vad_filter=True)
        out[sid] = "".join(s.text for s in segs)
    Path(j["out"]).write_text(json.dumps(out, ensure_ascii=False))


# ---------------------------------------------------------------- build (project environment)

def _iso(deps: list[str], mode: str, job: Path) -> None:
    cmd = ["uv", "run", "--isolated", "--no-project", "--python", "3.12"]
    for d in deps:
        cmd += ["--with", d]
    subprocess.run(cmd + ["python", "-I", str(Path(__file__).resolve()), mode, str(job)], check=True)


def _ff(*args: str) -> str:
    return subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *args], capture_output=True, text=True,
                          check=True).stderr


def _dur(p: Path, stream: str) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries",
                                 "stream=duration", "-of", "csv=p=0", str(p)], capture_output=True, text=True,
                                check=True).stdout.strip().split(",")[0])


def build(sb_path: Path, video: Path, keep: bool) -> int:
    sb = json.loads(sb_path.read_text())
    nar = sb["narration_voice"]
    segs = segments(sb_path)
    total = sum(s["seconds"] for s in segs)
    vdur = _dur(video, "v:0")
    if abs(vdur - total) > 0.5:
        raise SystemExit(f"{video} is {vdur:.2f}s but the storyboard is {total}s")
    for f in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
        if not (MODELS / f).is_file():
            raise SystemExit(f"missing {MODELS / f}; see demo/README.md (Narration)")
    CACHE.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="narrate-", dir=CACHE))
    try:
        job = work / "job.json"
        job.write_text(json.dumps({"segments": segs, "voice": nar["voice"], "lead_s": nar["lead_s"],
                                   "total_s": vdur, "work": str(work), "threads": nar.get("threads", 4)},
                                  ensure_ascii=False))
        _iso(TTS_DEPS, "--synth", job)
        clips = json.loads((work / "clips.json").read_text())
        if not all(c["fits"] for c in clips):
            bad = ", ".join(f"{c['id']} ({c['clip_s']}s > {c['budget_s'] - nar['lead_s']:.1f}s)" for c in clips
                            if not c["fits"])
            raise SystemExit(f"narration too long even at speed 1.1: {bad}; shorten the text")
        # two-pass loudnorm, linear, so the voice keeps its dynamics
        lv = nar.get("lufs", -16)
        first = _ff("-i", str(work / "mix.wav"), "-af", f"loudnorm=I={lv}:TP=-1.5:LRA=11:print_format=json",
                    "-f", "null", "-")
        m = json.loads(first[first.rindex("{"):first.rindex("}") + 1])
        af = (f"loudnorm=I={lv}:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
              f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:"
              f"linear=true,aresample=48000")
        out = ROOT / "demo" / "out" / "demo-final.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = work / "muxed.mp4"
        _ff("-y", "-i", str(video), "-i", str(work / "mix.wav"), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
            "-af", af, "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-t", f"{vdur:.3f}",
            "-movflags", "+faststart", str(tmp_out))
        shutil.copyfile(tmp_out, out)
        if out.resolve() != (ROOT / "demo" / "demo-final.mp4").resolve():
            shutil.copyfile(tmp_out, ROOT / "demo" / "demo-final.mp4")
        write_report(sb, clips, out)
        print(f"{out} (and demo/demo-final.mp4): video {_dur(out, 'v:0'):.2f}s, audio {_dur(out, 'a:0'):.2f}s")
    finally:
        if keep:
            print(f"kept {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)
    return 0


def write_report(sb: dict, clips: list[dict], video: Path) -> None:
    nar = sb["narration_voice"]
    rows = ["| segment | starts | segment s | clip s | speed | words | narration |", "|---|---|---|---|---|---|---|"]
    for c in clips:
        rows.append(f"| {c['id']} | {c['start']:.0f} s | {c['seconds']} | {c['clip_s']:.2f} | {c['speed']} | "
                    f"{c['words']} | {c['text']} |")
    (ROOT / "demo" / "narration.md").write_text(
        "# Narration of demo/demo-final.mp4\n\n"
        "Generated by `demo/narrate.py`; do not edit. Text: the `narration` templates in `demo/storyboard.json`, "
        "numbers filled in from the run folders and summaries the captions quote. "
        f"Voice: {nar['model']} (`{nar['voice']}`, weights Apache 2.0) through kokoro-onnx on CPU. Each clip starts "
        f"{nar['lead_s']} s into its segment and never runs past it; mixed, then loudness-normalised to "
        f"{nar.get('lufs', -16)} LUFS (ffmpeg loudnorm, two passes) and muxed as AAC 128k with the video stream "
        "copied.\n\n" + "\n".join(rows) + "\n")


def check_asr(sb_path: Path, video: Path, model: str) -> int:
    segs = segments(sb_path)
    CACHE.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="asr-", dir=CACHE))
    try:
        audio = {}
        for sg in segs:
            audio[sg["id"]] = str(work / f"{sg['id']}.wav")
            _ff("-y", "-ss", str(sg["start"]), "-t", str(sg["seconds"]), "-i", str(video), "-map", "0:a:0", "-ac", "1",
                "-ar", "16000", "-c:a", "pcm_s16le", audio[sg["id"]])
        job = work / "job.json"
        job.write_text(json.dumps({"audio": audio, "out": str(work / "text.json"), "model": model, "threads": 4}))
        _iso(ASR_DEPS, "--asr-run", job)
        heard = json.loads((work / "text.json").read_text())
    finally:
        shutil.rmtree(work, ignore_errors=True)
    tot_err = tot_n = 0
    lines = []
    for s in segs:
        hyp = norm(heard[s["id"]])
        ref = norm(s["say"])
        err, diffs = align(ref, hyp)
        tot_err += err
        tot_n += len(ref)
        lines.append(f"{s['id']:9} WER {err / max(len(ref), 1):6.1%} ({err}/{len(ref)})  "
                     + ("; ".join(diffs) if diffs else "exact"))
    print("\n".join(lines))
    print(f"overall WER {tot_err / tot_n:.1%} ({tot_err}/{tot_n} words), model {model}")
    return 0


NUM = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
       "eight": "8", "nine": "9", "ten": "10"}


def norm(text: str) -> list[str]:
    text = re.sub(r"\b([A-Z])\.(?=[A-Z]\.?)", r"\1 ", text)  # S.I.E. -> S I E
    text = re.sub(r"\b([A-Z]{2,4})\b", lambda m: " ".join(m.group(1)), text)  # SIE -> S I E, GST -> G S T
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text).replace("%", " percent")
    words = re.sub(r"[^\w.' ]+", " ", text.lower().replace("-", " ")).split()
    return [NUM.get(w, w) for w in (w.strip(".'") for w in words) if w]


def align(ref: list[str], hyp: list[str]) -> tuple[int, list[str]]:
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]))
    i, j, ops = n, m, []
    while i or j:
        if i and j and d[i][j] == d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            if ref[i - 1] != hyp[j - 1]:
                ops.append(f"{ref[i - 1]}→{hyp[j - 1]}")
            i, j = i - 1, j - 1
        elif i and d[i][j] == d[i - 1][j] + 1:
            ops.append(f"-{ref[i - 1]}")
            i -= 1
        else:
            ops.append(f"+{hyp[j - 1]}")
            j -= 1
    return d[n][m], ops[::-1]


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] in ("--synth", "--asr-run"):  # inside the isolated environment
        (synth if sys.argv[1] == "--synth" else asr)(Path(sys.argv[2]))
        return 0
    sys.path.insert(0, str(ROOT / "src"))
    ap = argparse.ArgumentParser()
    ap.add_argument("--storyboard", default="demo/storyboard.json")
    ap.add_argument("--video", default="demo/demo-final.mp4", help="video whose video stream is kept")
    ap.add_argument("--text", action="store_true", help="print the narration and word budgets only")
    ap.add_argument("--asr", action="store_true", help="transcribe the video's audio and compare with the script")
    ap.add_argument("--asr-model", default="base.en")
    ap.add_argument("--keep", action="store_true", help="keep the per-segment WAVs")
    a = ap.parse_args()
    os.chdir(ROOT)
    sb_path, video = ROOT / a.storyboard, ROOT / a.video
    if a.text:
        for s in segments(sb_path):
            print(f"[{s['id']} {s['seconds']}s, {s['words']} words, target <= {s['target_words']}]\n  {s['say']}\n")
        return 0
    if a.asr:
        return check_asr(sb_path, video, a.asr_model)
    return build(sb_path, video, a.keep)


if __name__ == "__main__":
    raise SystemExit(main())
