"""FS18 dev measurement on world/scenarios/guard-labelled: each good message must pass on a thread of its own
language; each good message on a thread of another language must be blocked. `python -m molbhav.sie.lang_check_eval`."""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

os.environ.setdefault("MOLBHAV_SIE_MODE", "live")


def main() -> int:
    from molbhav.sie.lang_check import language_check

    msgs = [m for m in json.loads(Path("world/scenarios/guard-labelled/labels.json").read_text()) if m["label"] == "good"]
    same, other = [], []
    for m in msgs:
        for lang in ("en", "hinglish", "hi", "mr"):
            ok, got, how = language_check(m["text"], lang)
            (same if lang == m["lang"] else other).append({"id": m["msg_id"], "text_lang": m["lang"], "thread": lang, "ok": ok, "detected": got, "how": how, "text": m["text"][:90]})
    res = {"own_language_passed": f"{sum(r['ok'] for r in same)}/{len(same)}", "other_language_blocked": f"{sum(not r['ok'] for r in other)}/{len(other)}",
           "false_blocks": [r for r in same if not r["ok"]], "missed": [r for r in other if r["ok"]][:12]}  # fmt: skip
    out = Path(f"bench/results/lang-check-{date.today().isoformat()}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps({"summary": res, "same": same, "other": other}, ensure_ascii=False, indent=1))
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
