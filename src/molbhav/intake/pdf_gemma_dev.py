"""FS22: the Gemma reader on labelled PDFs (dev fixtures only), from the docling text already cached by fs19_check.
Per field: correct / wrong / missing, and the failures listed. Output: bench/results/pdf-gemma-<date>[-tag]/results.json.
Run: uv run python -m molbhav.intake.pdf_gemma_dev [--tag t] [--src bench/results/fs19-.../results.json]"""

from __future__ import annotations

import json
import os
import sys
from datetime import date
from pathlib import Path

F = ("rate", "rate_unit", "gst_included", "freight", "qty")


def main(argv: list[str]) -> int:
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    from molbhav.intake.gemma_extract import extract_text

    src = argv[argv.index("--src") + 1] if "--src" in argv else "bench/results/fs19-2026-12-13-afterfull/results.json"
    tag = f"-{argv[argv.index('--tag') + 1]}" if "--tag" in argv else ""
    rows = [r for r in json.loads(Path(src).read_text()) if r["file"].endswith(".pdf") and r.get("label") and r.get("text")]
    out, ok, tot = [], 0, 0
    for r in rows:
        lines, dropped = extract_text(r["text"])  # noqa: RUF059 CI lint: behaviour-neutral, 2026-12-19
        for L in r["label"]:
            g = next((x for x in lines if x.get("rate") == L["rate"]), lines[0] if lines else {})
            for f in F:
                tot += 1
                v, want = g.get(f), L.get(f)
                good = v == want or (f == "qty" and want is None)
                ok += good
                if not good:
                    out.append({"file": r["file"].split("/")[-1], "field": f, "want": want, "got": v})
        print(r["file"].split("/")[-1], flush=True)
    d = Path(f"bench/results/pdf-gemma-{date.today().isoformat()}{tag}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps({"pdfs": len(rows), "fields": tot, "correct": ok, "failures": out}, indent=1, ensure_ascii=False))
    print(f"{ok}/{tot}", len(out), "failures")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
