"""One dedicated pass that reads every voice, photo and PDF input under world/scenarios into the
read cache, so run and eval never call whisper, OCR or docling themselves.

It holds the SIE lock exclusively for the whole pass (other clients wait), restarts the
precedent-sie container first so no other model is resident (whisper alone is ~10 GB of the
14 GB cap), then reads voice, then photos, then PDFs. Writes bench/results/read-cache-<date>.json.
Run: uv run python -m molbhav.intake.fill_cache [--no-restart] [--root world/scenarios]
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

from molbhav.contracts import InboundMessage
from molbhav.intake.read import cache_key, read_ex
from molbhav.sie import Sie
from molbhav.sie.client import exclusive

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


def restart_server(container: str = "precedent-sie") -> None:
    subprocess.run(["docker", "restart", container], check=True, capture_output=True)
    s = Sie()
    for _ in range(60):
        try:
            s.list_models()
            return
        except Exception:  # noqa: BLE001 - server still starting
            time.sleep(5)
    raise RuntimeError("SIE server did not come back after restart")


def main(argv: list[str]) -> None:
    root = Path(argv[argv.index("--root") + 1]) if "--root" in argv else Path("world/scenarios")
    files = collect(root)
    todo = [(k, p) for k, p in files if not _cached(p, k)]
    print(f"{len(files)} inputs, {len(todo)} not cached", flush=True)
    report = {"date": date.today().isoformat(), "total": len(files), "reads": []}
    out = Path(f"bench/results/read-cache-{date.today().isoformat()}.json")
    if todo:
        with exclusive():
            if "--no-restart" not in argv:
                restart_server()
            s = Sie(timeout_s=1800)
            for kind, path in todo:
                msg = InboundMessage(
                    msg_id=path.stem, thread_id="fill", supplier_id="-", ts="", kind=kind,
                    raw_path=str(path),
                )  # fmt: skip
                t = time.time()
                try:
                    m, flags = read_ex(msg, s)
                    rec = {"file": str(path), "kind": kind, "ok": True, "read_by": m.read_by,
                           "lang": m.lang, "chars": len(m.text or ""), "n_numbers": len(flags),
                           "s": round(time.time() - t, 1)}  # fmt: skip
                except Exception as e:  # noqa: BLE001 - record and carry on
                    rec = {"file": str(path), "kind": kind, "ok": False, "error": str(e)[:200],
                           "s": round(time.time() - t, 1)}  # fmt: skip
                report["reads"].append(rec)
                out.write_text(json.dumps(report, ensure_ascii=False, indent=1))
                print(rec, flush=True)
    failed = [r for r in report["reads"] if not r["ok"]]
    print(f"done: {len(report['reads'])} read, {len(failed)} failed -> {out}", flush=True)
    sys.exit(1 if failed else 0)


def _cached(path: Path, kind: str) -> bool:
    from molbhav.intake.read import _cache_dir

    d = _cache_dir()
    return bool(d and (d / f"{cache_key(path, kind)}.json").exists())


if __name__ == "__main__":
    main(sys.argv[1:])
