"""`molbhav world audio-licences`: write world/AUDIO-LICENCES.md, one row per audio file in git.

Origin of each file, in this order (the first that applies wins):
1. byte-identical to a voice made by bench/sie-fixtures/make_fixtures.py: edge-tts, voice from
   that script's VOICES table;
2. its row in the scenario's labels.json has a `tts` record (engine, model, speaker);
3. its labels.json row is synthetic with no `tts` record (molbhav.world.generate writes none):
   render.render_voice's default engine, Piper, with render.PIPER_MODELS[lang];
4. no labels.json row, but a script world/voice_scripts/<stem>.<lang>.txt exists (a leftover of
   an earlier build_more layout): the same Piper default for that language;
5. otherwise "unknown".
From bench/holdout labels only `file`, `lang`, `synthetic` and `tts` are read.
"""

from __future__ import annotations

import ast
import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from molbhav.world.render import PIPER_MODELS

ROOT = Path(__file__).resolve().parents[3]
AUDIO_EXT = (".wav", ".ogg", ".mp3", ".opus")
OUT = "world/AUDIO-LICENCES.md"
FIXTURE_SCRIPT = "bench/sie-fixtures/make_fixtures.py"

# Dataset licence of each Piper voice (sources in world/SOURCES.md).
PIPER_LICENCE = {
    "hi_IN-pratham-medium": "CC BY-NC-SA 4.0",
    "mr_IN-google-medium": "CC BY-SA 4.0",
    "en_US-libritts_r-medium": "CC BY 4.0",
}
EDGE_LICENCE = "no open licence (Microsoft online TTS output)"
UNKNOWN = "unknown"


@dataclass
class Clip:
    path: str
    sha: str
    lang: str
    engine: str
    voice: str
    licence: str
    evidence: str


def tracked_audio(root: Path = ROOT) -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True)
    return sorted(p for p in out.stdout.splitlines() if p.lower().endswith(AUDIO_EXT))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _edge_fixtures(root: Path) -> dict[str, tuple[str, str, str]]:
    """sha256 -> (lang, voice, source path) for the edge-tts voices make_fixtures.py writes."""
    script = root / FIXTURE_SCRIPT
    if not script.exists():
        return {}
    voices: dict[str, str] = {}
    for node in ast.parse(script.read_text()).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "VOICES" for t in node.targets):
            voices = ast.literal_eval(node.value)
    found = {}
    for lang, voice in voices.items():
        f = script.parent / "files" / f"voice_{lang}.wav"
        if f.exists():
            found[_sha(f)] = (lang, voice, str(f.relative_to(root)))
    return found


def _label_row(root: Path, rel: str) -> dict | None:
    p = root / rel
    labels = p.parent.parent / "labels.json"
    if not labels.exists():
        return None
    data = json.loads(labels.read_text())
    row = data.get(p.name) if isinstance(data, dict) else next(
        (r for r in data if isinstance(r, dict) and r.get("file") == p.name), None)
    if not isinstance(row, dict):
        return None
    return {k: row.get(k) for k in ("lang", "synthetic", "tts")}


def _piper(lang: str, speaker, evidence: str, sha: str, rel: str, model: str | None = None) -> Clip:
    model = model or PIPER_MODELS[lang]
    voice = model + (f", speaker {speaker}" if speaker is not None else "")
    return Clip(rel, sha, lang, "Piper", voice, PIPER_LICENCE.get(model, UNKNOWN), evidence)


def resolve(rel: str, root: Path = ROOT, edge: dict | None = None) -> Clip:
    edge = _edge_fixtures(root) if edge is None else edge
    sha = _sha(root / rel)
    if sha in edge:
        lang, voice, src = edge[sha]
        how = FIXTURE_SCRIPT + ("" if src == rel else f" (byte-identical copy of {src})")
        return Clip(rel, sha, lang, "edge-tts (Microsoft online TTS)", voice, EDGE_LICENCE, how)
    row = _label_row(root, rel)
    if row is not None:
        lang, tts = row.get("lang") or "", row.get("tts")
        if isinstance(tts, dict) and tts.get("engine") == "piper" and tts.get("model"):
            return _piper(lang, tts.get("speaker_id"), "labels.json `tts`", sha, rel, tts["model"])
        if isinstance(tts, dict) and tts.get("engine"):
            return Clip(rel, sha, lang, str(tts["engine"]), str(tts.get("model") or UNKNOWN),
                        str(tts.get("licence") or UNKNOWN), "labels.json `tts`")
        if row.get("synthetic") and lang in PIPER_MODELS:
            return _piper(lang, None, "labels.json row without `tts` (molbhav.world.generate); "
                          "render.py default engine", sha, rel)
    scripts = sorted((root / "world/voice_scripts").glob(f"{Path(rel).stem}.*.txt"))
    if row is None and len(scripts) == 1:
        lang = scripts[0].name.split(".")[-2]
        if lang in PIPER_MODELS or lang == "hinglish":
            return _piper("hi" if lang == "hinglish" else lang, None,
                          f"no labels.json row (stale file); script {scripts[0].relative_to(root)}; "
                          "render.py default engine", sha, rel)
    return Clip(rel, sha, (row or {}).get("lang") or UNKNOWN, UNKNOWN, UNKNOWN, UNKNOWN,
                "no labels.json `tts`, no fixture match, no single voice script")


def collect(root: Path = ROOT) -> list[Clip]:
    edge = _edge_fixtures(root)
    return [resolve(p, root, edge) for p in tracked_audio(root)]


HEADER = """# Audio licences

Generated by `uv run molbhav world audio-licences` from the files tracked in git; do not edit by
hand. All audio here is synthetic speech made for testing (no real person's voice). The code in
this repository is Apache 2.0; these audio files are **not** covered by that licence and carry
their own, listed file by file below.

- **Hindi** clips from Piper `hi_IN-pratham-medium` are **CC BY-NC-SA 4.0**: non-commercial;
  not covered by the repository's Apache 2.0 licence; synthetic test fixtures only.
- **Marathi** clips from Piper `mr_IN-google-medium` are **CC BY-SA 4.0**. Attribution:
  "Marathi TTS: Google/OpenSLR 64 voice via Piper, CC BY-SA 4.0" (https://openslr.org/64/).
- **English** clips from Piper `en_US-libritts_r-medium` are **CC BY 4.0**. Attribution:
  "English TTS: LibriTTS-R via Piper, CC BY 4.0" (https://www.openslr.org/141/).
- Clips made with **edge-tts** (Microsoft's online text-to-speech, used by
  `bench/sie-fixtures/make_fixtures.py`) carry no open licence; their use is governed by
  Microsoft's terms for that service. They are smoke-test fixtures only.
- The clips are **not regenerated** under a more permissive voice because frozen measured runs
  (hold-out and demo) read them through a cache keyed by file hash; new audio would invalidate
  those results (decision of 2026-12-03 22:30, `coord/DECISIONS.md`).

"Hinglish" clips are the Hindi voice reading Hinglish written in Devanagari. "sha256" is the
first 12 hex digits of the file's hash.
"""


def render_md(clips: list[Clip]) -> str:
    counts: dict[str, int] = {}
    for c in clips:
        counts[c.licence] = counts.get(c.licence, 0) + 1
    lines = [HEADER, f"## Summary: {len(clips)} audio files\n", "| Licence | Files |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
    lines += ["", "## Files\n",
              "| Path | Language | Engine | Voice | Licence | sha256 | Origin evidence |",
              "|---|---|---|---|---|---|---|"]
    lines += [f"| `{c.path}` | {c.lang} | {c.engine} | {c.voice} | {c.licence} | {c.sha[:12]} | "
              f"{c.evidence} |" for c in clips]
    return "\n".join(lines) + "\n"


def main(args=None) -> int:
    clips = collect(ROOT)
    out = ROOT / (getattr(args, "out", None) or OUT)
    out.write_text(render_md(clips))
    unknown = [c.path for c in clips if c.licence == UNKNOWN]
    print(f"wrote {out.relative_to(ROOT)}: {len(clips)} files; unknown origin: {len(unknown)}")
    for p in unknown:
        print("  unknown:", p)
    return 1 if unknown else 0
