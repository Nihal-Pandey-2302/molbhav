"""`molbhav world audio-licences`: write world/AUDIO-LICENCES.md, one row per audio file in git.

Origin of each file, in this order (the first that applies wins):
0. a symlink is resolved and described by its target (a broken link is reported, never raised);
1. byte-identical to a voice made by bench/sie-fixtures/make_fixtures.py: Piper, model and speaker
   from that script's PIPER_VOICES table;
1a. world/owner_voice/owner_<lang>.wav, made by molbhav.world.make_owner_voice with Piper: engine, model,
   speaker and licence come from world/owner_voice/manifest.json (Hindi is CC BY-NC-SA: dev only);
1b. bench/sie-fixtures/files/owner_<lang>.wav, made by bench/sie-fixtures/make_owner_voice.py with
   edge-tts (Microsoft's online neural voices): the voice name is read from that script; the licence
   is "not cleared" because no redistribution terms were verified (dev measurement only);
2. its row in the scenario's labels.json has a `tts` record (engine, model, speaker);
3. its labels.json row is synthetic with no `tts` record (molbhav.world.generate writes none):
   render.render_voice's default engine, Piper, with render.PIPER_MODELS[lang];
4. no labels.json row, but a script world/voice_scripts/<stem>.<lang>.txt exists (a leftover of
   an earlier build_more layout): the same Piper default for that language;
5. a media copy in the static replay (docs/site/media/<name>): the message whose `media_url` is
   media/<name> in docs/site/data/view/*.json; a simulator reply (raw_path under sim_out/) is
   render.render_voice's default Piper voice for the supplier's language (molbhav.sim renders
   voice replies that way); a copy of a tracked input is caught by rule 6;
6. byte-identical to another tracked audio file whose origin is known: that file's origin;
7. otherwise "unknown".
From bench/holdout labels only `file`, `lang`, `synthetic` and `tts` are read.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from molbhav.world.render import PIPER_MODELS

ROOT = Path(__file__).resolve().parents[3]
AUDIO_EXT = (".wav", ".ogg", ".mp3", ".opus")
OUT = "world/AUDIO-LICENCES.md"
FIXTURE_SCRIPT = "bench/sie-fixtures/make_fixtures.py"
SITE = "docs/site"

# Dataset licence of each Piper voice (sources in world/SOURCES.md).
PIPER_LICENCE = {
    "hi_IN-pratham-medium": "CC BY-NC-SA 4.0",
    "hi_IN-priyamvada-medium": "CC BY-NC-SA 4.0",
    "mr_IN-google-medium": "CC BY-SA 4.0",
    "en_US-libritts_r-medium": "CC BY 4.0",
}
UNKNOWN = "unknown"
OWNER_SCRIPT = "bench/sie-fixtures/make_owner_voice.py"
NOT_CLEARED = ("NOT CLEARED: Microsoft online TTS output (edge-tts); redistribution terms not verified, "
               "dev measurement only, do not ship")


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


def _fixtures(root: Path) -> dict[str, tuple[str, str, int | None, str]]:
    """sha256 -> (lang, model, speaker, source path) for the Piper voices make_fixtures.py writes."""
    script = root / FIXTURE_SCRIPT
    if not script.exists():
        return {}
    voices: dict[str, tuple[str, int | None]] = {}
    for node in ast.parse(script.read_text()).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "PIPER_VOICES" for t in node.targets):
            voices = ast.literal_eval(node.value)
    found = {}
    for lang, (model, speaker) in voices.items():
        f = script.parent / "files" / f"voice_{lang}.wav"
        if f.is_file():
            found[_sha(f)] = (lang, model, speaker, str(f.relative_to(root)))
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


def resolve(rel: str, root: Path = ROOT, fixtures: dict | None = None) -> Clip:
    fixtures = _fixtures(root) if fixtures is None else fixtures
    p = root / rel
    if p.is_symlink():
        link = os.readlink(p)
        target = (p.parent / link).resolve()
        try:
            trel = str(target.relative_to(root.resolve()))
        except ValueError:
            trel = None
        if trel is None or not target.is_file():  # e.g. an absolute link made in another checkout
            parts = Path(link).parts
            hit = next((root.joinpath(*parts[i:]) for i in range(1, len(parts))
                        if root.joinpath(*parts[i:]).is_file()), None)
            if hit is not None:
                trel = str(hit.relative_to(root))
                target = hit
        if trel is None or not target.is_file():
            return Clip(rel, "-" * 12, UNKNOWN, UNKNOWN, UNKNOWN, UNKNOWN,
                        f"symlink to {link}, target missing or outside the repo")
        c = resolve(trel, root, fixtures)
        c.path, c.evidence = rel, f"symlink to {trel}; " + c.evidence
        return c
    sha = _sha(p)
    if sha in fixtures:
        lang, model, speaker, src = fixtures[sha]
        how = FIXTURE_SCRIPT + " `PIPER_VOICES`" + ("" if src == rel else f" (byte-identical to {src})")
        return _piper(lang, speaker, how, sha, rel, model)
    if rel.startswith("world/owner_voice/") and (root / "world/owner_voice/manifest.json").exists():
        mf = json.loads((root / "world/owner_voice/manifest.json").read_text()).get(Path(rel).name)
        if mf:
            lic = mf["licence"] + (" (dev only)" if mf.get("dev_only") else "")
            voice = mf["model"] + (f", speaker {mf['speaker_id']}" if mf.get("speaker_id") is not None else "")
            return Clip(rel, sha, mf["lang"], "Piper", voice, lic,
                        "world/owner_voice/manifest.json (molbhav.world.make_owner_voice)")
    owner = root / OWNER_SCRIPT
    stem = Path(rel).stem
    if rel.startswith("bench/sie-fixtures/files/owner_") and owner.exists() and stem.startswith("owner_"):
        lang = stem.removeprefix("owner_")
        m = re.search(rf'"{lang}":\s*\(\s*"([\w-]+)"', owner.read_text())
        return Clip(rel, sha, lang, "edge-tts", m.group(1) if m else UNKNOWN, NOT_CLEARED,
                    f"made by {OWNER_SCRIPT}")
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
    if (m := _replay_message(root, rel)) is not None and "sim_out/" in str(m.get("raw_path")):
        lang = _supplier_lang(root, m.get("supplier_id")) or m.get("lang") or ""
        if lang in PIPER_MODELS:
            return _piper(lang, None, f"replay copy of simulator reply {m['raw_path']} "
                          f"(supplier {m.get('supplier_id')}); molbhav.sim -> render.py default engine",
                          sha, rel)
    scripts = sorted((root / "world/voice_scripts").glob(f"{Path(rel).stem}.*.txt"))
    if row is None and len(scripts) == 1:
        lang = scripts[0].name.split(".")[-2]
        if lang in PIPER_MODELS or lang == "hinglish":
            return _piper("hi" if lang == "hinglish" else lang, None,
                          f"no labels.json row (stale file); script {scripts[0].relative_to(root)}; "
                          "render.py default engine", sha, rel)
    return Clip(rel, sha, (row or {}).get("lang") or UNKNOWN, UNKNOWN, UNKNOWN, UNKNOWN,
                "no labels.json `tts`, no fixture match, no single voice script")


def _replay_message(root: Path, rel: str) -> dict | None:
    """The replay message that shows docs/site/media/<name>, or None."""
    p = Path(rel)
    if p.parent != Path(SITE) / "media":
        return None
    for view in sorted((root / SITE / "data/view").glob("*.json")):
        for t in json.loads(view.read_text()).get("threads", []):
            for m in t.get("messages", []):
                if m.get("media_url") == f"media/{p.name}":
                    return m
    return None


def _supplier_lang(root: Path, sid) -> str | None:
    f = root / "world/suppliers.json"
    if not sid or not f.exists():
        return None
    data = json.loads(f.read_text())
    rows = data if isinstance(data, list) else data.get("suppliers", list(data.values()))
    return next((r.get("lang") for r in rows if isinstance(r, dict) and sid in (r.get("supplier_id"), r.get("id"))), None)


def collect(root: Path = ROOT) -> list[Clip]:
    fixtures = _fixtures(root)
    clips = [resolve(p, root, fixtures) for p in tracked_audio(root)]
    known = {c.sha: c for c in clips if c.licence != UNKNOWN}
    for i, c in enumerate(clips):
        if c.licence == UNKNOWN and (src := known.get(c.sha)) is not None:
            clips[i] = Clip(c.path, c.sha, src.lang, src.engine, src.voice, src.licence,
                            f"byte-identical to {src.path} ({src.evidence})")
    return clips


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
- The clips are **not regenerated** under a more permissive voice because frozen measured runs
  (hold-out and demo) read them through a cache keyed by file hash; new audio would invalidate
  those results (decision of 2026-12-03).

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
