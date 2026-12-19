"""FS45 follow-up (report only, nothing adopted): would a language hint or a vocabulary prompt fix the whisper mishearings?
Re-reads the stored audio of the dev voice inputs that had a whisper-class wrong number, on the local SIE container, with
  base    the production options (language only for hint "mr")
  lang    language set to the supplier language (hi for Hindi/Hinglish, mr for Marathi)
  (a vocabulary prompt is not an SIE option; see VARIANTS)
and counts how many of the labelled numbers are then written in the transcript (`digits.grounds`).
`python -m molbhav.intake.whisper_hints [--probe]` -> bench/results/whisper-hints-<date>/results.json. Books the SIE job lock."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

from molbhav.intake.read import WHISPER

PROMPT = "सरिया, TMT, 12 mm, 16 mm, 500D, सीमेंट, OPC, PPC, प्रति टन, हजार, सौ, पचास, लाख, साढ़े, सवा, रुपये प्रति किलो, जीएसटी, भाड़ा, उधार, एडवांस"
# the SIE Whisper adapter accepts only language, temperature and timestamp_granularities (no initial prompt: probed 2026-12-14,
# "unsupported Whisper options: initial_prompt"), so a vocabulary prompt cannot be tried through SIE at all
VARIANTS = {"base": {}, "lang": {"language": "?"}}


def run(audio: Path, fmt: str, opts: dict) -> str:
    from molbhav.sie import Sie

    res = Sie().extract_item(
        WHISPER, {"audio": {"data": audio.read_bytes(), "format": fmt}},
        options={"timestamp_granularities": ["segment"], **opts}, tag="audio")
    return ((res.get("data") or {}).get("text") or "").strip()


def main(argv: list[str]) -> None:
    from molbhav.eval.extraction import load_labels, to_message
    from molbhav.intake.digits import grounds
    from molbhav.sie.book import book

    rows = json.load(open("bench/results/voice-numbers-2026-12-14/results.json"))["rows"]  # noqa: SIM115 CI lint: behaviour-neutral, 2026-12-19
    want: dict[str, list[dict]] = {}
    for r in rows:
        if r["class"] == "whisper":
            want.setdefault(r["input"], []).append(r)
    labels = {i.input_id: i for i in load_labels()}
    ids = list(want)[:1] if "--probe" in argv else list(want)
    out = []
    with book("sie whisper-hints (local, 19 clips x 2)", role="sie"):
        for iid in ids:
            it = labels[iid]
            m = to_message(it)
            path = Path(m.raw_path)
            lang = "mr" if it.lang == "mr" else "hi"
            for name, o in VARIANTS.items():
                opts = {k: (lang if v == "?" else v) for k, v in o.items()}
                try:
                    t = run(path, path.suffix.lstrip(".") or "ogg", opts)
                except Exception as e:  # noqa: BLE001
                    t = f"ERROR {type(e).__name__}: {str(e)[:120]}"
                ok = [grounds(float(r["label"]), t)[0] for r in want[iid]]
                out.append({"input": iid, "variant": name, "opts": opts, "fields": len(ok), "grounded": sum(ok), "text": t})
                print(iid[-22:], name, f"{sum(ok)}/{len(ok)}", t[:90].replace("\n", " "), flush=True)
    d = Path(f"bench/results/whisper-hints-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
