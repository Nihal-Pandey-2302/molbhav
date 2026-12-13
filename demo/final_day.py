"""One command for the final: checks, keeps SIE warm, serves the console, prints every link, stops cleanly.

    uv run python demo/final_day.py            # the day: preflight, warm, console on 127.0.0.1:8765
    uv run python demo/final_day.py --lan      # also reachable from judges' phones on the same Wi-Fi
    uv run python demo/final_day.py --dry      # rehearsal: no preflight, no warm, a throwaway live dir

Ctrl-C stops the console and the warm loop (through warm's stop file). Nothing here opens a tunnel, sends a
message to a real number, or publishes anything: the public judge proxy (`molbhav ui public`) and any tunnel
in front of it are the owner's call, started by hand (see demo/final-runbook.md).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PY = [sys.executable, "-m", "molbhav.cli"]
# coord's provisional final launch config (DECISIONS 2026-12-14 04:30), updated after agent's
# FA33 re-run at n=3 (p50 11.4 vs 6.7 s): combined_read off (coord, 2026-12-14).
LAUNCH_SETTINGS = {"cascade": True, "combined_read": False, "guard_skip": False, "engine": "real"}
# The env block of sie's day sheet (bench/results/sie-sheet-2026-12-14/SIE-DAY-SHEET.md, section 3), line for line;
# tests/ui/test_console.py checks the two agree. The live worker sets SIE mode live itself and the session's cascade
# setting decides the cascade; both are set here as well so the printed config reads exactly like the sheet.
LAUNCH_ENV = {"MOLBHAV_SIE_MODE": "live", "MOLBHAV_CASCADE": "on", "SIE_SERVERLESS_SUBSTITUTES": "rerank",
              "MOLBHAV_HEDGE_S": "6", "MOLBHAV_SERVERLESS_DEADLINE_S": "3", "SIE_STOP_USD": "10"}
DAY_SHEET = REPO / "bench/results/sie-sheet-2026-12-14/SIE-DAY-SHEET.md"


def say(tag: str, text: str) -> None:
    print(f"{time.strftime('%H:%M:%S')}  {tag:<8} {text}", flush=True)


def headroom() -> list[str]:
    """The project's resource rules: 12 GB free RAM before heavy work, 150 GB free disk."""
    bad = []
    mem = {k: int(v.split()[0]) for k, v in (ln.split(":", 1) for ln in Path("/proc/meminfo").read_text().splitlines())}
    avail = mem.get("MemAvailable", 0) / 1024 / 1024
    disk = shutil.disk_usage("/").free / 1e9
    say("check", f"RAM available {avail:.1f} GB, disk free {disk:.0f} GB")
    if avail < 12:
        bad.append(f"only {avail:.1f} GB RAM available (want 12)")
    if disk < 150:
        bad.append(f"only {disk:.0f} GB disk free (want 150)")
    return bad


def lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no packet is sent; this only picks the outward interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--lan", action="store_true", help="bind 0.0.0.0 so phones on the same Wi-Fi can open /judge")
    ap.add_argument("--dry", action="store_true", help="rehearsal: skip preflight and warm, use a throwaway live dir")
    ap.add_argument("--force", action="store_true", help="start the console even if preflight says NO-GO")
    a = ap.parse_args(argv)

    env = dict(os.environ)
    if a.dry:
        env["MOLBHAV_LIVE_DIR"] = tempfile.mkdtemp(prefix="molbhav-dry-")
    # one live dir per day: empty at the first start, the same one on a restart that day, never an old rehearsal's
    live = Path(env.get("MOLBHAV_LIVE_DIR") or Path.home() / f".cache/molbhav/live-{date.today().isoformat()}")
    env["MOLBHAV_LIVE_DIR"] = str(live)
    live.mkdir(parents=True, exist_ok=True)
    say("live", f"session folders in {live}")
    for k, v in LAUNCH_ENV.items():  # coord's launch config (DECISIONS 04:30); an env already set by hand wins
        env.setdefault(k, v)
        say("config", f"{k}={env[k]}")
    os.environ["MOLBHAV_LIVE_DIR"] = str(live)
    from molbhav.ui import console

    cur = console.put_settings(LAUNCH_SETTINGS)
    say("config", "settings " + ", ".join(f"{k} {'on' if cur[k] is True else 'off' if cur[k] is False else cur[k]}"
                                          for k in LAUNCH_SETTINGS))

    problems = headroom()
    try:  # sie: was the read cache filled by the reader we run now? WARN for the demo: replies may be read afresh
        from molbhav.sie.cache_audit import read_version_status

        rv = read_version_status()
        say("GO" if rv.get("level") == "OK" else "warn", "read cache   " + str(rv.get("line", "")))
    except Exception as e:  # noqa: BLE001 - a check that can't run is reported, never fatal on the day
        say("warn", f"read cache   version check could not run ({type(e).__name__})")
    rb = subprocess.run([*PY, "ui", "replay"], cwd=REPO, env=env, capture_output=True, text=True, check=False)
    try:  # plan B (FH25): the recorded beats the console switches to with R
        beats = json.loads(rb.stdout)["beats"]
        say("plan B", f"recorded replay ready: {len(beats)} steps; in the console R switches to it and back, ← → step")
    except (ValueError, KeyError):
        say("warn", "no recorded replay for plan B (" + (rb.stderr.strip().splitlines() or ["?"])[-1]
            + "); fallback stays docs/site/index.html")
    procs: list[subprocess.Popen] = []
    stop_file = live / "warm.stop"
    if not a.dry:
        say("sie", "preflight ...")
        pf = subprocess.run([*PY, "sie", "preflight"], cwd=REPO, env=env, capture_output=True, text=True, check=False)
        for ln in (pf.stdout or "").splitlines():
            say("sie", ln)
        if pf.returncode != 0:
            problems.append("SIE preflight said NO-GO (lines above)")
        stop_file.unlink(missing_ok=True)
        warm_log = open(live / "warm.log", "a")  # noqa: SIM115  # held while the warm loop runs
        procs.append(subprocess.Popen(["nice", "-n", "10", *PY, "sie", "warm", "--final", "--stop-file", str(stop_file)],
                                      cwd=REPO, env=env, stdout=warm_log, stderr=subprocess.STDOUT))
        say("sie", f"warm loop started (log {live / 'warm.log'})")

    if problems and not a.force and not a.dry:
        for p in problems:
            say("NO-GO", p)
        say("fallback", "play the recorded replay instead: open docs/site/index.html, or demo/demo-final.mp4")
        say("fallback", "or fix the line above and run this again; --force starts the console anyway")
        stop_file.touch()
        for p in procs:
            p.wait(timeout=30)
        return 1
    for p in problems:
        say("warn", p)

    host = "0.0.0.0" if a.lan else "127.0.0.1"
    ui_log = open(live / "console.log", "a")  # noqa: SIM115  # held while the console runs
    procs.append(subprocess.Popen([*PY, "ui", "serve", "--port", str(a.port), "--host", host], cwd=REPO, env=env,
                                  stdout=ui_log, stderr=subprocess.STDOUT))
    base = f"http://127.0.0.1:{a.port}"
    for _ in range(60):
        try:
            json.load(urllib.request.urlopen(base + "/api/console/config", timeout=2))
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    else:
        say("NO-GO", f"the console did not answer on {base} (log {live / 'console.log'})")
        say("fallback", "play the recorded replay: docs/site/index.html, or demo/demo-final.mp4")
        for p in procs:
            p.terminate()
        stop_file.touch()
        return 1
    say("GO", f"console      {base}/console")
    phone = f"http://{lan_ip()}:{a.port}" if a.lan else base
    say("GO", f"judge page   {phone}/judge?run=<run id>   (for your own check; judges only ever see the public link)")
    pub = os.environ.get("MOLBHAV_PUBLIC_URL", "").strip()
    say("GO" if pub else "info", f"judges' QR   from MOLBHAV_PUBLIC_URL={pub}" if pub else
        "judges' QR   hidden: MOLBHAV_PUBLIC_URL is not set, so the pages say \"We'll share the link in the call\"")
    say("GO", f"60-s card    {phone}/try?run=<run id>   (show it in the call before handing out the link)")
    say("GO", "reset between judges: Settings > Between judges > Reset for the next judge")
    say("GO", "plan B       press R in the console: the recorded replay of the same step; R again: back to live")
    say("GO", "fallback     docs/site/index.html (recorded replay), demo/demo-final.mp4")
    say("GO", "Ctrl-C here stops the console and the warm loop")

    def stop(*_):
        stop_file.touch()
        for p in reversed(procs):
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=30)
            except subprocess.TimeoutExpired:
                p.kill()
        if a.dry:
            shutil.rmtree(live, ignore_errors=True)  # the rehearsal's throwaway sessions
        say("stop", "console and warm loop stopped")
        sys.exit(0)

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    while True:
        for p in procs:
            if p.poll() is not None:
                say("warn", f"{' '.join(p.args[-6:])} exited with {p.returncode}; see the logs in {live}")
                procs.remove(p)
        time.sleep(2)


if __name__ == "__main__":
    raise SystemExit(main())
