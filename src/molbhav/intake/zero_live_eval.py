"""Stated-zero grounding on the supplier texts of FW30's simulated live sessions (the style the judge driver
produces; dev data, no reads). One Gemma pass per distinct text, `ground_lines` with the rule off, then on.
Output bench/results/zero-grounding-live-<date>/results.json (and the texts of every turn the rule changes)."""

from __future__ import annotations

import glob
import json
import os
from datetime import date
from pathlib import Path


def main() -> int:
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    from molbhav.intake import gemma_extract as G
    from molbhav.sie.llm import GEMMA, chat_text

    texts = sorted({t["text"] for f in glob.glob("world/cache/fw30/*/live/*/sim-*.json")
                    for t in json.load(open(f))["thread"] if t["role"] == "supplier"})  # fmt: skip  # noqa: SIM115 CI lint: behaviour-neutral, 2026-12-19
    cache = Path("bench/cache/zero-live-raw.json")
    raw = json.loads(cache.read_text()) if cache.exists() else {}
    for t in texts:
        if t not in raw:
            raw[t] = chat_text(
                f"{G.PROMPT.read_text()}\n\nSupplier message (read to text):\n{t}\n\nReturn the JSON array only.",
                model=GEMMA, max_tokens=1500, timeout=60, tag="extract", call="extract",
            )  # fmt: skip
            cache.write_text(json.dumps(raw))
    orig = G.zero_in_words
    res: dict = {"texts": len(texts)}
    per = {}
    for arm, fn in (("before", lambda f, t: False), ("after", orig)):
        G.zero_in_words = fn
        for t in texts:
            _, dropped = G.ground_lines(G.parse_lines(raw[t]), t)
            per.setdefault(t, {})[arm] = sorted({d["field"] for d in dropped})
        res[arm] = {"texts_with_ungrounded": sum(bool(per[t][arm]) for t in texts)}
    G.zero_in_words = orig
    res["changed"] = [{"text": t, **v} for t, v in per.items() if v["before"] != v["after"]]
    res["still_ungrounded_after"] = [{"text": t, "fields": v["after"]} for t, v in per.items() if v["after"]]
    d = Path(f"bench/results/zero-grounding-live-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print({k: v for k, v in res.items() if k not in ("changed", "still_ungrounded_after")}, len(res["changed"]), len(res["still_ungrounded_after"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
