"""Export the owner's screen as a static, read-only replay of recorded runs (for GitHub Pages).

Writes `<out>/index.html` (the same page as `molbhav ui serve`, switched to static mode), `<out>/data/runs.json`,
`<out>/data/view/<run>.json` (exactly what `/api/view` returns, built by `data.view`) and `<out>/media/` (the voice
notes and photos the threads play or show). Nothing is computed here: the views come from the runs' own stores.

On export, absolute paths become repo-relative ones, and phone-number and GSTIN shapes in the text are replaced
with a marker, as in the demo video (the frozen inputs themselves are unchanged). PDFs are not copied; the page shows
the text SIE read from them.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from molbhav.ui import assets, data

ROOT = Path(__file__).resolve().parents[3]
STATIC = Path(__file__).parent / "static" / "console.html"
CSS = Path(__file__).parent / "static" / "molbhav.css"
RUNS = [ROOT / "bench" / "results" / f"final-demo{n}" for n in range(1, 6)]
# a live rehearsal of the console (13 Dec 2026), shown first when its copy is on this machine
REHEARSAL = ROOT / "demo" / "out" / "rehearsal-2026-12-13" / "run6"
BANNER = ("Recorded runs: a live rehearsal of the console (13 Dec 2026) and five demo runs on the frozen commit "
          "d1aac41; simulated suppliers; the live agent runs locally (see README)")
PHONE = re.compile(r"\+91[ \d]{10,14}\d")
GSTIN = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d]\b")
HIDDEN = "[hidden in replay]"
WORKTREE = re.compile(r"^.*?/bench/cache/wt-[0-9a-f]+/")
MEDIA_KINDS = ("voice", "photo")


def _rel_path(p: str, root: Path) -> str:
    """An absolute path from a recorded run, as a path inside the repo (worktree prefix dropped)."""
    s = WORKTREE.sub("", p)
    r = str(root) + "/"
    return s.removeprefix(r)


def _clean(x, root: Path):
    if isinstance(x, dict):
        return {k: _clean(v, root) for k, v in x.items()}
    if isinstance(x, list):
        return [_clean(v, root) for v in x]
    if isinstance(x, str):
        s = x
        if "/" in s and (str(root) in s or "/bench/cache/wt-" in s):
            s = re.sub(r"/\S*?/bench/cache/wt-[0-9a-f]+/", "", s).replace(str(root) + "/", "")
        return GSTIN.sub(HIDDEN, PHONE.sub(HIDDEN, s))
    return x


def _media_source(raw: str, root: Path) -> Path | None:
    for cand in (Path(raw), root / _rel_path(raw, root)):
        if cand.is_file():
            return cand
    return None


def audio_licences(root: Path) -> dict[str, str]:
    """world/AUDIO-LICENCES.md as {sha256 prefix: licence}: the list of every tracked audio file and its licence."""
    p = root / "world" / "AUDIO-LICENCES.md"
    out: dict[str, str] = {}
    if not p.exists():
        return out
    for line in p.read_text().splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 6 and re.fullmatch(r"[0-9a-f]{12}", cells[5]):
            out[cells[5]] = cells[4]
    return out


def _audio_ok(src: Path, licences: dict[str, str]) -> tuple[bool, str | None]:
    """A clip goes into the public replay only if the licence list has it and its licence allows commercial use."""
    import hashlib

    lic = licences.get(hashlib.sha256(src.read_bytes()).hexdigest()[:12])
    return (lic is not None and "-NC" not in lic.upper()), lic


ATTRIBUTION = {  # from world/AUDIO-LICENCES.md
    "CC BY-SA 4.0": "Marathi TTS: Google/OpenSLR 64 voice via Piper, CC BY-SA 4.0 (https://openslr.org/64/)",
    "CC BY 4.0": "English TTS: LibriTTS-R via Piper, CC BY 4.0 (https://www.openslr.org/141/)",
}


def _home_free(text: str) -> bool:
    return "/home/" not in text and "/Users/" not in text


def default_runs() -> list[Path]:
    return ([REHEARSAL] if any(REHEARSAL.glob("*/run.db")) else []) + RUNS


def export(out: Path, runs: list[Path] | None = None, root: Path = ROOT, banner: str = BANNER,
           buyer: dict | None = None, catalogue: list[dict] | None = None) -> list[str]:
    """Write the replay into `out`; returns the run ids exported. The first run given opens by default."""
    runs = default_runs() if runs is None else runs
    if buyer is None:
        buyer = json.loads((root / "world" / "buyer.json").read_text())
    cat = catalogue
    if cat is None:
        cat = json.loads((root / "world" / "catalogue.json").read_text())
        cat = cat.get("items", []) if isinstance(cat, dict) else cat
    if out.exists():
        shutil.rmtree(out)
    (out / "data" / "view").mkdir(parents=True)
    (out / "data" / "sie").mkdir()
    (out / "media").mkdir()
    listing = []
    licences, credits = audio_licences(root), set()
    for r in runs:
        dbs = sorted(r.glob("*/run.db"))
        if not dbs:
            raise SystemExit(f"no run.db under {r}")
        db = dbs[0]
        c = data.connect(db)
        try:
            for meta in data.runs(c):
                v = data.view(c, meta["run_id"], buyer, cat, db.parent)
                for t in v.get("threads", []):
                    for m in t["messages"]:
                        raw = m.get("raw_path")
                        if not raw:
                            continue
                        src = _media_source(raw, root) if m.get("kind") in MEDIA_KINDS else None
                        if src is not None and m.get("kind") == "voice":
                            ok, lic = _audio_ok(src, licences)
                            if not ok:  # non-commercial or not on the list: transcript only
                                m["media_withheld"] = lic or "not on the licence list"
                                src = None
                            elif lic in ATTRIBUTION:
                                credits.add(ATTRIBUTION[lic])
                        if src is not None:
                            name = f"{meta['run_id']}-{src.name}"
                            shutil.copyfile(src, out / "media" / name)
                            m["media_url"] = f"media/{name}"
                        m["raw_path"] = _rel_path(raw, root)
                v = _clean(v, root)
                body = json.dumps(v, ensure_ascii=False)
                if not _home_free(body):
                    raise SystemExit(f"{meta['run_id']}: an absolute home path survived the export")
                (out / "data" / "view" / f"{meta['run_id']}.json").write_text(body)
                from molbhav.ui import (
                    console,  # the run's own SIE call log, as /api/console/sie serves it
                )

                feed = console.sie_feed(meta["run_id"], db.parent, limit=200)
                for d in (feed, feed.get("frontier") or {}):  # the run's own logs; no machine path in the replay
                    if d.get("source"):
                        d["source"] = Path(d["source"]).name
                sie = json.dumps(_clean(feed, root), ensure_ascii=False)
                if not _home_free(sie) or "~/" in sie:
                    raise SystemExit(f"{meta['run_id']}: an absolute home path survived in the SIE log")
                (out / "data" / "sie" / f"{meta['run_id']}.json").write_text(sie)
                card = json.dumps(_clean(console.sie_card(meta["run_id"], db.parent), root), ensure_ascii=False)
                (out / "data" / "siecard").mkdir(parents=True, exist_ok=True)
                (out / "data" / "siecard" / f"{meta['run_id']}.json").write_text(card)
                listing.append({k: meta[k] for k in ("run_id", "scenario_id", "config")})
        finally:
            c.close()
    first = listing[0]["run_id"] if listing else None
    listing.sort(key=lambda x: x["run_id"])
    (out / "data" / "runs.json").write_text(json.dumps({"runs": listing, "default": first, "credits": sorted(credits)},
                                                       ensure_ascii=False))
    from molbhav.ui import console

    cfg = console.config(root / "world") if (root / "world" / "buyer.json").exists() else {
        "buyer": {k: buyer.get(k) for k in ("name", "city", "site_address")}, "limits": [],
        "catalogue": [{"sku": i["sku"], "name": i["name"], "unit": i["unit"]} for i in cat], "suppliers": [],
        "examples": [], "recent": []}
    cfg = {k: cfg.get(k) for k in ("buyer", "catalogue", "suppliers", "limits", "examples", "recent")} | {
        "voice": False, "ask": False, "cast": None, "sellers": {}}
    (out / "data" / "config.json").write_text(json.dumps(_clean(cfg, root), ensure_ascii=False))
    page = STATIC.read_text().replace('href="/static/molbhav.css"', 'href="molbhav.css"').replace(
        "<script>\nconst $=",
        "<script>window.MOLBHAV_STATIC=" + json.dumps(banner, ensure_ascii=False) + "</script>\n<script>\nconst $=", 1)
    if "MOLBHAV_STATIC=" not in page or 'href="molbhav.css"' not in page:
        raise SystemExit("could not switch the page to static mode")
    (out / "index.html").write_text(page)
    shutil.copyfile(CSS, out / "molbhav.css")
    for f in assets.fonts():  # FH54: the stylesheet loads them as url("fonts/…"), relative to itself
        (out / "fonts").mkdir(exist_ok=True)
        shutil.copyfile(f, out / "fonts" / f.name)
    return [x["run_id"] for x in listing]
