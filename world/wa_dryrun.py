"""Model-free WhatsApp dry run helper (docs/whatsapp-setup.md, "Dry run"). Makes a throwaway live folder with one
session that has a human supplier and two scripted outbound messages, and shows what came back from the phone.
No model, no SIE; it never contacts Meta (the bridge does, only when the user runs it).

    MOLBHAV_LIVE_DIR=/tmp/wa-dry uv run python world/wa_dryrun.py seed S02
    MOLBHAV_LIVE_DIR=/tmp/wa-dry uv run python world/wa_dryrun.py show
"""
from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from molbhav.contracts import OutboundMessage
from molbhav.store.store import Store

RUN = "live-wa-dry"
SCRIPT = ["Namaste, 12 mm TMT bar chahiye, 2 tonne, Hadapsar site, Friday tak. Aapka rate kya hai?",
          "Dhanyavaad. Rate per tonne, GST aur transport ke saath bataiye."]


def live() -> Path:
    d = os.environ.get("MOLBHAV_LIVE_DIR")
    if not d or d.rstrip("/") == str(Path.home() / ".cache" / "molbhav" / "live"):
        raise SystemExit("set MOLBHAV_LIVE_DIR to a throwaway folder (e.g. /tmp/wa-dry), never the real live dir")
    return Path(d).expanduser()


def seed(sid: str) -> None:
    d = live() / RUN
    d.mkdir(parents=True, exist_ok=True)
    (d / "request.json").write_text(json.dumps({"suppliers": {sid: "human"}, "text": "wa dry run"}))
    st = Store(d / "run.db", run_id=RUN, live=True)
    st.set_session(status="running")
    now = datetime.now(UTC).isoformat(timespec="seconds")
    for i, text in enumerate(SCRIPT, 1):
        st.add_outbound(OutboundMessage(out_id=f"dry-{i}", thread_id=f"{RUN}-{sid}", supplier_id=sid, lang="en",
                                        text=text, purpose="enquiry" if i == 1 else "ask"), "sent", now)
    print(f"seeded {d} ({sid} is a person; 2 scripted messages marked sent)")
    print(f"next: uv run molbhav wa-bridge --run {RUN} --interval 2.5")


def show() -> None:
    d = live() / RUN
    st = Store(d / "run.db", run_id=RUN, live=True)
    rows = st.db.execute("select id, kind, text, ts, raw_path, consumed from human_inbound order by id").fetchall()
    print(f"{len(rows)} reply row(s) from the phone:")
    for r in rows:
        print(" ", r)
    up = sorted((d / "uploads").glob("*")) if (d / "uploads").is_dir() else []
    print("uploads:", [p.name for p in up])
    led = d / "wa_bridge.db"
    if led.exists():
        import sqlite3

        for r in sqlite3.connect(str(led)).execute("select out_id, state, external_id, reason from wa_out"):
            print("bridge:", r)
    print("routes:", (live() / "wa-routes.json").read_text() if (live() / "wa-routes.json").exists() else "none")


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "seed":
        seed(sys.argv[2] if len(sys.argv) > 2 else "S02")
    elif len(sys.argv) >= 2 and sys.argv[1] == "show":
        show()
    else:
        raise SystemExit(__doc__)
