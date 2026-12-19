#!/usr/bin/env python3
"""F5 rehearsal (coord 2026-12-19): the judges' round as Sunday runs it, recorded. Owner side, the judge bots, and the
screen recording, against a running `demo/final_day.py --public --whatsapp --wa-label rehearsal`.

1. Starts a fresh request on the console with the day's settings and the finals cast. The suppliers that the bots
   play are set to "A person answers" (added if not in the cast). The WhatsApp seat is set the same way by the
   console itself (wa.as_human), so the bots never claim it.
2. Records /stage at 1920x1080 and the owner console at 1440x900 (demo/screen_record.py). This is the video's raw take.
   The public address is blurred in every frame.
3. world's judge bots (molbhav.world.judge_bots: the same scripts, gaps and stalled bot as the stage drill) claim
   their suppliers through the real guard and play their lines. The person on the WhatsApp seat plays along from
   their phone.
4. Once the bots are done (or the round has closed) and the order card is waiting, the owner approves it as shown.
   Then the run is followed to its end.
5. Writes <out>/round.json with timings, the beats, the approval, spend since the start (as smoke_round counts it),
   and the recording. If spend passes --stop-usd, the session is stopped.

    uv run python demo/rehearsal_round.py --token <code> --live-dir <MOLBHAV_LIVE_DIR> [--out demo/out/f5-<date>]
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "demo"))
import screen_record
from smoke_round import LIMITS, api, spend_since

BOTS = "J1,J3,J4,J7"  # judge_bots' personas minus J2, whose S02 is the WhatsApp seat on the night


def order_card(v: dict) -> dict | None:
    return next((i for i in v.get("inbox") or [] if i.get("kind") == "po" and i.get("status") == "awaiting_approval"
                 and not i.get("decision") and not i.get("superseded") and not i.get("blocked")), None)


def main(argv: list[str] | None = None) -> int:
    from molbhav.world import judge_bots as jb

    ap = argparse.ArgumentParser()
    ap.add_argument("--console", default="http://127.0.0.1:8765")
    ap.add_argument("--guard", default="http://127.0.0.1:8780")
    ap.add_argument("--token", required=True)
    ap.add_argument("--live-dir", required=True)
    ap.add_argument("--bots", default=BOTS, help="judge_bots personas to play (comma-separated)")
    ap.add_argument("--stall", default="J4", help="the persona that claims, says one line and goes quiet ('' = none)")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--minutes", type=float, default=9.0, help="give up after this long")
    ap.add_argument("--stop-usd", type=float, default=2.0)
    ap.add_argument("--no-record", action="store_true")
    ap.add_argument("--offline", action="store_true", help="checking this script: stub engine, scripted sims, no spend")
    ap.add_argument("--out", default=str(ROOT / "demo/out" / f"f5-{date.today().isoformat()}"))
    a = ap.parse_args(argv)
    out, live = Path(a.out), Path(a.live_dir).expanduser()
    if out.exists() and any(out.iterdir()):
        out = out.with_name(out.name + datetime.now().strftime("-%H%M%S"))
    out.mkdir(parents=True, exist_ok=True)
    bots = [b.strip() for b in a.bots.split(",") if b.strip()]
    unknown = [b for b in bots if b not in jb.SUPPLIERS]
    if unknown:
        print("unknown bot personas:", unknown, "known:", sorted(jb.SUPPLIERS))
        return 2
    tl = jb.Timeline()
    rec: dict = {"t0": datetime.now().isoformat(timespec="seconds"), "bots": bots, "stall": a.stall or None}

    settings = api(a.console, "/api/console/settings")
    tl.add("owner", "settings", stage_timebox_s=settings.get("stage_timebox_s"), stage_quiet_s=settings.get("stage_quiet_s"),
           engine=settings.get("engine"))
    cfg = api(a.console, "/api/console/config")
    cast = (cfg.get("cast") or {}).get("request") or {}
    humans = {jb.SUPPLIERS[b]: "human" for b in bots}
    req = {**cast, "need_by": cast.get("need_by"), "limits": LIMITS,
           "suppliers": {**(cast.get("suppliers") or {}), **humans},
           "settings": {**settings, **(cast.get("settings") or {}),
                        **({"engine": "stub", "sim": "scripted", "sim_mix": 0.0} if a.offline else {})}}
    req["item"] = {"sku": cast["item"]["sku"], "name": next((c.get("name") for c in cfg.get("catalogue") or []
                                                             if c.get("sku") == cast["item"]["sku"]), cast["item"]["sku"])}
    run = api(a.console, "/api/console/start", req)["run_id"]
    ses = api(a.console, f"/api/console/session?run={run}")
    rec["run"] = run
    tl.add("owner", "started", run=run, wa=(cfg.get("wa") or {}).get("slots"))

    recording = None
    if not a.no_record:
        recording = screen_record.Recording(out / "video", [
            ("stage", f"{a.console}/stage?run={run}", (1920, 1080), 2.0),
            ("console", f"{a.console}/console?run={run}", (1440, 900), 1.0)])
        recording.start()
        tl.add("rec", "recording", pages=["stage", "console"])

    stop = threading.Event()
    state: dict = {}
    watcher = threading.Thread(target=jb.watch, args=(run, tl, stop, state), daemon=True)
    watcher.start()
    time.sleep(3)
    phones = [threading.Thread(target=jb.bot, args=(b, a.guard, a.token, run, tl, a.speed, a.stall or None, stop), daemon=True)
              for b in bots]
    for p in phones:
        p.start()

    t0, approved = time.time(), None
    end = t0 + a.minutes * 60
    try:
        while time.time() < end:
            ses = api(a.console, f"/api/console/session?run={run}")
            if ses.get("stage_closes_at") and not state.get("clock"):
                state["clock"] = True
                tl.add("owner", "round clock started", closes_at=ses.get("stage_closes_at"))
            sp = spend_since(t0, live)
            if sp["total_usd"] > a.stop_usd:
                tl.add("owner", "STOP: spend over the limit", **sp)
                api(a.console, "/api/console/stop", {"run": run})
                break
            bots_done = not any(p.is_alive() for p in phones)
            if approved is None and (bots_done or ses.get("status") == "waiting_owner"):
                card = order_card(api(a.console, f"/api/view?run={run}"))
                if card:
                    tl.add("owner", "order card", ref=card["ref"], supplier=(card.get("po") or {}).get("supplier_id"),
                           total=(card.get("po") or {}).get("total"))
                    time.sleep(4)  # the card on screen for a beat, as a presenter would read it before tapping
                    card = order_card(api(a.console, f"/api/view?run={run}")) or card
                    try:
                        approved = api(a.console, "/api/decide", {"run": run, "ref": card["ref"], "kind": "po",
                                                                  "decision": "approve"})
                        tl.add("owner", "approved", result=approved)
                    except Exception as e:  # noqa: BLE001 - a replaced card (HTTP 400): wait for the new one
                        tl.add("owner", "card replaced before approval", error=str(e)[:120])
            if ses.get("status") in ("done", "error", "stopped"):
                tl.add("owner", "session ended", status=ses.get("status"), ended=ses.get("ended"))
                break
            time.sleep(2)
        else:
            tl.add("owner", "gave up: time")
        time.sleep(6)  # the end state on screen
    finally:
        stop.set()
        if recording:
            rec["recording"] = recording.stop()
            tl.add("rec", "saved", **{k: v.get("ok") for k, v in rec["recording"].items()})
        rec["spend"] = spend_since(t0, live)
        tl.add("owner", "spend", **rec["spend"])
        rec["approved"] = approved
        rec["beats"] = tl.rows
        (out / "round.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2))
        print(f"saved {out / 'round.json'}")
    return 0 if approved and approved.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
