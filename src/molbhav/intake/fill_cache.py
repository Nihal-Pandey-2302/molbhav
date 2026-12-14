"""One dedicated pass that reads every voice, photo and PDF input under world/scenarios into the
read cache, so run and eval never call whisper, OCR or docling themselves.

It holds the SIE lock exclusively for the whole pass (other clients wait), restarts the
precedent-sie container first so no other model is resident (whisper alone is ~10 GB of the
14 GB cap), then reads voice, then photos, then PDFs. Writes bench/results/read-cache-<date>.json.
Voice inputs the frozen code reads with language=mr (supplier or message language Marathi) are also read
with the hint, into the hinted cache key. Run: uv run python -m molbhav.intake.fill_cache
[--no-restart] [--root world/scenarios] [--root bench/holdout]
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import time
from datetime import date
from pathlib import Path

from molbhav.contracts import InboundMessage
from molbhav.intake.read import (
    _pdf_page_ocr,
    _photo_on_serverless,
    cache_key,
    read_ex,
    read_variant,
)
from molbhav.sie import Sie
from molbhav.sie.client import exclusive, restart_server

KIND_OF = {
    ".ogg": "voice", ".wav": "voice", ".mp3": "voice", ".opus": "voice", ".m4a": "voice",
    ".jpg": "photo", ".jpeg": "photo", ".png": "photo", ".pdf": "pdf",
}  # fmt: skip
ORDER = {"voice": 0, "photo": 1, "pdf": 2}


def collect(root: Path) -> list[tuple[str, Path]]:
    files = [
        (KIND_OF[p.suffix.lower()], p)
        for p in sorted(root.rglob("*"))
        if p.is_file() and "inputs" in p.parts and p.suffix.lower() in KIND_OF
    ]
    return sorted(files, key=lambda kp: ORDER[kp[0]])


_SUPPLIER_IN_NAME = re.compile(r"-?(S\d\d)\.[A-Za-z0-9]+$")


def hinted_languages(path: Path, suppliers: dict[str, str]) -> set[str]:
    """Languages that make the frozen code read this voice file with a language hint: the
    supplier's language (negotiate passes `suppliers.json`'s lang) and, for world's labelled inputs,
    the message's own lang label (eval's extraction passes `msg.lang`). Holdout labels are not read
    (rule 5); holdout files get the supplier suffix of their name only."""
    langs: set[str] = set()
    m = _SUPPLIER_IN_NAME.search(path.name)
    if m and m.group(1) in suppliers:
        langs.add(suppliers[m.group(1)])
    if "holdout" in path.parts:
        return langs
    scen = path.parent.parent
    for name in ("labels.json",):
        f = scen / name
        if f.exists():
            raw = json.loads(f.read_text())
            # world's labels.json is a list of dicts; eval's dry-run one is a dict keyed by file name
            labs = [{"file": k, **v} for k, v in raw.items() if isinstance(v, dict)] if isinstance(raw, dict) else raw
            for lab in labs:
                if lab.get("file") == path.name or lab.get("msg_id") == path.stem:
                    langs.add(lab.get("lang", ""))
                    if lab.get("supplier_id") in suppliers:
                        langs.add(suppliers[lab["supplier_id"]])
    man = path.parent / "manifest.json"
    if man.exists():
        for rec in json.loads(man.read_text()):
            if Path(rec.get("raw_path") or "").name == path.name or rec.get("msg_id") == path.stem:
                langs.add(rec.get("lang") or "")
                if rec.get("supplier_id") in suppliers:
                    langs.add(suppliers[rec["supplier_id"]])
    return langs


MODES = ("live", "local")


@contextlib.contextmanager
def mode_env(mode: str | None):
    """Run with the routing of `mode` (live: MOLBHAV_SIE_MODE=live; local: not live); None keeps the environment as it is."""
    if mode is None:
        yield
        return
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}, got {mode!r}")
    old = os.environ.get("MOLBHAV_SIE_MODE")
    os.environ["MOLBHAV_SIE_MODE"] = "live" if mode == "live" else "local"
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("MOLBHAV_SIE_MODE", None)
        else:
            os.environ["MOLBHAV_SIE_MODE"] = old


def route_variant(kind: str, hint: str | None = None) -> str:
    """The cache variant read_ex builds for this input under the current routing (same predicates, so the two cannot drift):
    a live photo read is keyed 'ocr-serverless', a live image-PDF read 'pdf-page-ocr'."""
    v = read_variant(kind, hint)
    if kind == "pdf" and _pdf_page_ocr():
        v = (v + "|pdf-page-ocr").lstrip("|")
    if kind == "photo" and _photo_on_serverless():
        v = (v + "|ocr-serverless").lstrip("|")
    return v


def wanted_jobs(roots: list[Path]) -> list[tuple[str, Path, str | None]]:
    """(kind, path, hint) for every read a fill of these roots makes: the plain read of everything, plus the Marathi-hinted
    read of every voice input the frozen code would read with language=mr (its cache key differs, see read_variant)."""
    files = [kp for r in roots for kp in collect(r)]
    suppliers = {
        s["supplier_id"]: s["lang"] for s in json.loads(Path("world/suppliers.json").read_text())
    }
    jobs = [(k, p, None) for k, p in files]
    jobs += [
        (k, p, "mr") for k, p in files if k == "voice" and "mr" in hinted_languages(p, suppliers)
    ]
    jobs.sort(key=lambda j: ORDER[j[0]])
    return jobs


def missing_jobs(roots: list[Path], mode: str | None = None) -> list[tuple[str, Path, str | None]]:
    """The reads of these roots that have no new-key cache file for `mode` (default: the routing the environment gives)."""
    with mode_env(mode):
        return [(k, p, h) for k, p, h in wanted_jobs(roots) if not _cached(p, k, route_variant(k, h))]


def main(argv: list[str]) -> None:
    # a fill must make NEW-key files: an old-version entry served by the legacy fallback would end a job in 0.0 s with nothing written
    os.environ["MOLBHAV_READ_LEGACY"] = "off"
    if "--mode" in argv:
        mode = argv[argv.index("--mode") + 1]
        if mode not in MODES:
            sys.exit(f"--mode must be live or local, got {mode!r}")
        os.environ["MOLBHAV_SIE_MODE"] = "live" if mode == "live" else "local"
    roots = [Path(argv[i + 1]) for i, a in enumerate(argv) if a == "--root"] or [
        Path("world/scenarios")
    ]
    jobs = wanted_jobs(roots)
    todo = [(k, p, h) for k, p, h in jobs if not _cached(p, k, route_variant(k, h))]
    print(
        f"{len(jobs)} reads wanted ({sum(1 for j in jobs if j[2])} hinted), {len(todo)} not cached",
        flush=True,
    )
    report = {"date": date.today().isoformat(), "total": len(jobs), "reads": []}
    out = Path(f"bench/results/read-cache-{date.today().isoformat()}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    if todo:
        with exclusive():
            if "--no-restart" not in argv:
                restart_server()
            s = Sie(timeout_s=1800)
            for kind, path, hint in todo:
                msg = InboundMessage(
                    msg_id=path.stem, thread_id="fill", supplier_id="-", ts="", kind=kind,
                    raw_path=str(path),
                )  # fmt: skip
                t = time.time()
                try:
                    m, flags = read_ex(msg, s, lang_hint=hint)
                    rec = {"file": str(path), "kind": kind, "hint": hint, "ok": True, "read_by": m.read_by,
                           "lang": m.lang, "chars": len(m.text or ""), "n_numbers": len(flags),
                           "s": round(time.time() - t, 1)}  # fmt: skip
                except Exception as e:  # noqa: BLE001 - record and carry on
                    rec = {"file": str(path), "kind": kind, "hint": hint, "ok": False, "error": str(e)[:200],
                           "s": round(time.time() - t, 1)}  # fmt: skip
                rec["written"] = bool(rec["ok"]) and _cached(path, kind, route_variant(kind, hint))
                report["reads"].append(rec)
                out.write_text(json.dumps(report, ensure_ascii=False, indent=1))
                print(rec, flush=True)
    failed = [r for r in report["reads"] if not r["ok"]]
    served = [r for r in report["reads"] if r["ok"] and not r["written"]]  # read fine, but no new-key file appeared
    report["written"] = sum(1 for r in report["reads"] if r["written"])
    report["served_not_written"] = len(served)
    if todo:
        out.write_text(json.dumps(report, ensure_ascii=False, indent=1))
    if not failed and not served:
        from molbhav.sie.cache_audit import write_stamp

        print("version stamp:", write_stamp(len(jobs)), flush=True)
    print(
        f"done: {len(report['reads'])} jobs, {report['written']} written, {len(served)} served without a new-key file, "
        f"{len(failed)} failed -> {out}",
        flush=True,
    )
    sys.exit(1 if failed or served else 0)


def _cached(path: Path, kind: str, variant: str = "") -> bool:
    from molbhav.intake.read import _cache_dir

    d = _cache_dir()
    return bool(d and (d / f"{cache_key(path, kind, variant)}.json").exists())


if __name__ == "__main__":
    main(sys.argv[1:])
