"""FH25 plan B, rehearsed and timed: a live session fails mid-demo, R switches the console to the recorded replay
of the same beat, the arrows walk the rest of the demo, R comes back to live.

    uv run python demo/plan_b.py          # two rounds; timings to demo/rehearsals/plan-b-<date>.json

Each round stages a "live" session cut from rehearsal run 10 at the beat where it is made to fail (round 1: after
the voice note, so the photo beat failed; round 2: after the flagged instruction, so the owner's beat failed). Times are measured in the page, from the key
press to the moment the replay's offers are on screen (or the live controls are back), so they leave out the
presenter's own reaction. Nothing reaches SIE or a model; the replay is built from the recording's rows.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "demo"))
from record_all import Cdp

from molbhav.ui import replay

SRC = ROOT / "demo" / "out" / "rehearsal-2026-12-13" / "run10"
# wait in the page until a condition holds, then return the milliseconds since the key was pressed
PRESS = """(async()=>{const t=performance.now();
document.dispatchEvent(new KeyboardEvent('keydown',{key:%s}));
const ok=()=>{%s};
while(!ok()){if(performance.now()-t>15000)return -1;await new Promise(r=>setTimeout(r,20))}
return Math.round(performance.now()-t)})()"""
IN_REPLAY = ("const b=document.querySelector('#replaybar .banner');return !!(b&&b.textContent.includes('step %d of')"
             "&&VIEW&&VIEW.run&&VIEW.run.run_id===RUN&&document.querySelectorAll('#strip .offer').length)")
BACK_LIVE = ("return !document.querySelector('#replaybar .banner')&&RUN===%s&&VIEW&&VIEW.run&&VIEW.run.run_id===RUN"
             "&&getComputedStyle(document.querySelector('#runpick')).display!=='none'")


def stage(live: Path, info: dict, after: str) -> str:
    """A live session that stopped right after the beat `after`, as if the next one failed."""
    src = Path(info["source"])
    run = src.name[:-4] + "pb" + after[:2]
    replay._copy(src, live / run)
    at = next(b["at"] for b in info["beats"] if b["key"] == after)
    c = sqlite3.connect(live / run / "run.db")
    upto = c.execute("select max(id) from events where ts<=?", (at,)).fetchone()[0]
    c.close()
    replay.cut(live / run, upto, last=False)
    c = sqlite3.connect(live / run / "run.db")
    c.execute("update sessions set status='running', phase='reading'")
    c.commit()
    c.close()
    return run


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", type=Path, default=SRC)
    ap.add_argument("--port", type=int, default=8873)
    ap.add_argument("--log", type=Path, default=ROOT / "demo" / "rehearsals" / f"plan-b-{date.today().isoformat()}.json")
    ap.add_argument("--stills", type=Path, default=ROOT / "demo" / "out" / f"plan-b-{date.today().isoformat()}")
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="molbhav-planb-"))
    live, rdir = tmp / "live", tmp / "replay"
    live.mkdir()
    os.environ["MOLBHAV_REPLAY_DIR"] = str(rdir)
    info = replay.build(a.src, rdir)
    rounds = [("rehearsal 1: the photo beat fails", stage(live, info, "voice")),
              ("rehearsal 2: the owner's beat fails", stage(live, info, "flagged"))]
    shutil.rmtree(a.stills, ignore_errors=True)
    a.stills.mkdir(parents=True)
    env = dict(os.environ, MOLBHAV_LIVE_DIR=str(live), MOLBHAV_PARSER="rules", MOLBHAV_SIE_MODE="off", MOLBHAV_PUBLIC_URL="off")
    fx = tmp / "f.db"
    subprocess.run([sys.executable, "-c", f"from molbhav.ui import fixture; fixture.build({str(fx)!r})"], cwd=ROOT,
                   check=True, env=env)
    log = open(tmp / "ui.log", "w")  # noqa: SIM115  # held for the server's lifetime
    ui = subprocess.Popen([sys.executable, "-m", "molbhav.cli", "ui", "serve", "--db", str(fx), "--run", "fixture-run",
                           "--port", str(a.port)], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    cport = a.port + 600
    ch = subprocess.Popen(["nice", "google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                           f"--remote-debugging-port={cport}", f"--user-data-dir={tmp}/prof", "about:blank"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{a.port}"
    out: dict = {"source": str(Path(info["source"]).relative_to(ROOT)), "recorded": info["recorded"],
                 "beats": [b["label"] for b in info["beats"]], "screen": "1920x1080", "rounds": []}
    try:
        for _ in range(80):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{cport}/json"))
                page = next(t for t in tabs if t["type"] == "page")
                urllib.request.urlopen(base + "/api/console/config")
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.5)
        c = Cdp(page["webSocketDebuggerUrl"])
        c.call("Page.enable")
        c.call("Emulation.setDeviceMetricsOverride", width=1920, height=1080, deviceScaleFactor=1, mobile=False)

        def ev(js: str):
            return c.call("Runtime.evaluate", expression=js, returnByValue=True, awaitPromise=True)["result"].get("value")

        def shot(name: str) -> str:
            p = a.stills / f"{name}.png"
            p.write_bytes(base64.b64decode(c.call("Page.captureScreenshot", format="png")["data"]))
            return str(p.relative_to(ROOT))

        for n, (label, run) in enumerate(rounds, 1):
            c.call("Page.navigate", url=base + "/console?guide=0&run=" + run)
            time.sleep(4)
            r: dict = {"round": label, "live_run": run, "steps": []}
            want = json.loads(urllib.request.urlopen(
                base + "/api/console/replay?run=" + run).read())
            first = want["start"] + 1
            ms = ev(PRESS % ("'r'", IN_REPLAY % first))
            r["opens_at"] = info["beats"][want["start"]]["label"]
            r["steps"].append({"key": "R", "to": f"replay step {first}", "ms": ms, "still": shot(f"{n}-a-replay")})
            for k in range(first + 1, len(info["beats"]) + 1):
                ms = ev(PRESS % ("'ArrowRight'", IN_REPLAY % k))
                r["steps"].append({"key": "→", "to": f"replay step {k}", "ms": ms})
            r["steps"][-1]["still"] = shot(f"{n}-b-last")
            refused = ev("api('/api/decide',{run:RUN,ref:'x',kind:'po',decision:'approve'}).then(x=>x.error||'')")
            ms = ev(PRESS % ("'r'", BACK_LIVE % json.dumps(run)))
            r["steps"].append({"key": "R", "to": "live", "ms": ms,
                               "still": shot(f"{n}-c-back")})
            r["approve_in_replay"] = refused
            r["ok"] = all(s["ms"] >= 0 for s in r["steps"])
            out["rounds"].append(r)
            print(label, [(s["key"], s["ms"]) for s in r["steps"]], "ok" if r["ok"] else "FAILED", flush=True)
    finally:
        ch.terminate()
        ui.terminate()
        log.close()
        shutil.rmtree(tmp, ignore_errors=True)
    out["ok"] = all(r["ok"] for r in out["rounds"])
    a.log.parent.mkdir(parents=True, exist_ok=True)
    a.log.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print("wrote", a.log.relative_to(ROOT))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    os.environ.setdefault("MOLBHAV_NO_RESUME", "1")  # copied or staged sessions here: the console must not restart their workers
    raise SystemExit(main())
