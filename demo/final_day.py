"""One command for the final: checks, keeps SIE warm, serves the console, prints every link, stops cleanly.

    uv run python demo/final_day.py            # the day: preflight, warm, console on 127.0.0.1:8765
    uv run python demo/final_day.py --lan      # also reachable from judges' phones on the same Wi-Fi
    uv run python demo/final_day.py --dry      # rehearsal: no preflight, no warm, a throwaway live dir
    uv run python demo/final_day.py --public   # the final with the judges' public link (FH47; the user's yes, 12-14)

Ctrl-C stops the console, the guard and the warm loop (through warm's stop file). Nothing here opens a tunnel, sends
a message to a real number, or publishes anything. With --public it starts the guard (`molbhav ui public --follow`,
127.0.0.1 only) and PRINTS the cloudflared command; the user runs it in a second terminal. When the tunnel's log
shows its https name, this script hands the link to the console (QR on /try and the console) and prints the
teardown. See demo/final-runbook.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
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
LAUNCH_ENV = {"MOLBHAV_SIE_MODE": "live", "MOLBHAV_CASCADE": "on", "SIE_SERVERLESS_SUBSTITUTES": "ocr,rerank",
              "MOLBHAV_HEDGE_S": "6", "MOLBHAV_SERVERLESS_DEADLINE_S": "3", "SIE_STOP_USD": "60",
              "MOLBHAV_PREWARM": "1"}  # user, DECISIONS 21:05: post-freeze runs stop at $11, so the judges' days have about $4
JUDGES_RUN_S = 2700  # 45 min
ENGINE_ENV = "MOLBHAV_LAUNCH_ENGINE"  # coord 2026-12-19: world's all-sie shakedown; unset = LAUNCH_SETTINGS' engine


def launch_settings(env: dict) -> dict:
    """LAUNCH_SETTINGS with the engine from MOLBHAV_LAUNCH_ENGINE when set (real or all-sie). Raises on anything else."""
    e = (env.get(ENGINE_ENV) or "").strip()
    if not e:
        return dict(LAUNCH_SETTINGS)
    if e not in ("real", "all-sie"):
        raise ValueError(f"{ENGINE_ENV} must be real or all-sie, not {e!r}")
    return LAUNCH_SETTINGS | {"engine": e}
# coord 2026-12-16: the live round closes itself on stage (agent 236a8d0a): best complete offer inside the limits
# 3:30 after the first supplier reply (agent 831e9406; coord 2026-12-19: 210/90 for the WhatsApp seat), a judge silent 90 s no longer holds it back; the owner still decides. Public live round only.
STAGE_TIMEBOX_S, STAGE_QUIET_S = 210, 90  # coord 2026-12-19 15:27: the WhatsApp seat needs time to type; pitch block 1:20-4:50
DAY_SHEET = REPO / "bench/results/sie-sheet-2026-12-14/SIE-DAY-SHEET.md"
TUNNEL_NAME = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def tunnel_command(port: int, log: Path) -> str:
    """The quick tunnel the user runs by hand (never this script): its log is where the https name is read back, and
    cloudflared writes its own PID next to it (tunnel.pid), so the teardown kills that one process, never a pattern."""
    return (f"cloudflared tunnel --no-autoupdate --pidfile {log.with_name('tunnel.pid')} "
            f"--url http://127.0.0.1:{port} 2>&1 | tee {log}")


def tunnel_pid(log: Path) -> int | None:
    """cloudflared's PID from tunnel.pid, only while that PID is still a cloudflared process (a stale file is None)."""
    try:
        pid = int(log.with_name("tunnel.pid").read_text().strip())
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes()
    except (OSError, ValueError):
        return None
    return pid if b"cloudflared" in cmd else None


def teardown(log: Path) -> str:
    """The line to close the link: kill one PID (pkill -f on the command line also matches the shell that runs it)."""
    pid = tunnel_pid(log)
    if pid:
        return f"kill {pid}   (cloudflared; the link dies at once), then Ctrl-C here"
    return (f"kill $(cat {log.with_name('tunnel.pid')})   (or Ctrl-C in the cloudflared terminal), then Ctrl-C here; "
            "never pkill -f")


def tunnel_name(log: Path) -> str | None:
    try:
        m = TUNNEL_NAME.search(log.read_text(errors="replace"))
    except OSError:
        return None
    return m.group(0) if m else None


def public_link(name: str, token: str) -> str:
    """What the console's QR is built from: the tunnel's name and the guard's code (judge_link adds /judge and run)."""
    return f"{name}/?t={token}"


FUNNEL_PORT = 8443  # world's Funnel port (DECISIONS 2026-12-16 22:05); 443 serve is the user's, never touched


def funnel_on(guard_port: int, log: Path) -> bool:
    """Tailscale Funnel :8443 to the guard only, via pkexec (the user authorises it). Its output names the host, so it
    goes to the day's log, never to the screen."""
    with open(log, "a") as f:
        r = subprocess.run(["pkexec", "tailscale", "funnel", "--bg", f"--https={FUNNEL_PORT}", str(guard_port)],
                           stdout=f, stderr=subprocess.STDOUT, check=False, timeout=120)
    return r.returncode == 0


def funnel_off(log: Path) -> bool:
    """Only :8443, never `reset` and never the 443 serve."""
    with open(log, "a") as f:
        r = subprocess.run(["pkexec", "tailscale", "funnel", f"--https={FUNNEL_PORT}", "off"], stdout=f,
                           stderr=subprocess.STDOUT, check=False, timeout=120)
    return r.returncode == 0


def stop_warm(live: Path) -> bool:
    """Stop the warm loop by the PID final_day wrote (warm.pid): its process group, only while that PID is still the
    `sie warm` loop (a stale file stops nothing). True when it signalled."""
    try:
        pid = int((live / "warm.pid").read_text().strip())
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes()
    except (OSError, ValueError):
        return False
    if b"warm" not in cmd:
        return False
    try:
        os.killpg(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        return False
    (live / "warm.pid").unlink(missing_ok=True)
    return True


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


def running_sessions(live: Path) -> list[str]:
    """Sessions under the day's live dir whose worker is still running. Workers outlive Ctrl-C on purpose: a restart
    of this script picks them up again (resume_all), so the runbook's 'Ctrl-C, run it again' loses nothing."""
    from molbhav.agent import live as agent_live

    return [d.name for d in sorted(live.glob("live-*")) if d.is_dir() and agent_live._alive(d)]


def end_day(live: Path) -> list[str]:
    """--end: ask every running session in the day's live dir to stop (agent's own stop flag; the worker finishes its
    turn and exits). For the end of the day, after the console is stopped."""
    from molbhav.agent import live as agent_live

    runs = running_sessions(live)
    for r in runs:
        agent_live.stop(r, live)
    return runs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--lan", action="store_true", help="bind 0.0.0.0 so phones on the same Wi-Fi can open /judge")
    ap.add_argument("--dry", action="store_true", help="rehearsal: skip preflight and warm, use a throwaway live dir")
    ap.add_argument("--force", action="store_true", help="start the console even if preflight says NO-GO")
    ap.add_argument("--public", action="store_true", help="start the judges' guard and print the tunnel command")
    ap.add_argument("--public-port", type=int, default=8780)
    ap.add_argument("--budget-usd", type=float, default=10.0, help="frontier spend public use may cause (sets the cap)")
    ap.add_argument("--whatsapp", action="store_true",
                    help="WhatsApp bridge on (DECISIONS 2026-12-16 22:05): wiring check first, a bridge per new negotiation, "
                         "and world's count-only record at the end")
    ap.add_argument("--no-funnel", action="store_true",
                    help="with --public and the fixed address: start the guard but leave Tailscale Funnel off (smoke checks)")
    ap.add_argument("--timebox", type=int, default=STAGE_TIMEBOX_S,
                    help="with --public: the live round closes this many seconds after the first supplier reply (0 = off)")
    ap.add_argument("--quiet", type=int, default=STAGE_QUIET_S,
                    help="with the timebox on: a supplier silent this long no longer holds the round back")
    ap.add_argument("--wa-label", default="final", help="label of the WhatsApp record: final or rehearsal")
    ap.add_argument("--cloudflared", action="store_true",
                    help="fallback: a cloudflared quick tunnel (you run it) instead of the Tailscale Funnel to the fixed address")
    ap.add_argument("--tunnel-url", help="the tunnel's https name, if you'd rather paste it than have it read back")
    ap.add_argument("--end", action="store_true", help="end of day: stop the negotiations still running in today's "
                                                       "live dir (Ctrl-C leaves them running for a restart)")
    a = ap.parse_args(argv)

    env = dict(os.environ)
    if a.dry:
        env["MOLBHAV_LIVE_DIR"] = tempfile.mkdtemp(prefix="molbhav-dry-")
    # one live dir per day: empty at the first start, the same one on a restart that day, never an old rehearsal's
    live = Path(env.get("MOLBHAV_LIVE_DIR") or Path.home() / f".cache/molbhav/live-{date.today().isoformat()}")
    env["MOLBHAV_LIVE_DIR"] = str(live)
    live.mkdir(parents=True, exist_ok=True)
    if a.end:
        runs = end_day(live)
        say("stop", f"asked {len(runs)} running negotiation(s) to stop: {', '.join(runs) or 'none'} ({live})")
        return 0
    say("live", f"session folders in {live}")
    try:
        settings = launch_settings(env)
    except ValueError as e:
        say("NO-GO", str(e))
        return 1
    say("config", f"engine {settings['engine']}" + (f" (from {ENGINE_ENV})" if env.get(ENGINE_ENV) else " (default)"))
    for k, v in LAUNCH_ENV.items():  # coord's launch config (DECISIONS 04:30); an env already set by hand wins
        env.setdefault(k, v)
        say("config", f"{k}={env[k]}")
    os.environ["MOLBHAV_LIVE_DIR"] = str(live)
    from molbhav.ui import console

    # the day's baseline, kept through "Reset for the next judge"; with the public link the judges' negotiation runs
    # JUDGES_RUN_S (coord: it must outlive the Q&A; the session's message cap bounds the spend)
    box = {"stage_timebox_s": a.timebox, "stage_quiet_s": a.quiet} if a.public and a.timebox > 0 else {}
    cur = console.put_day_settings(settings | ({"run_s": JUDGES_RUN_S} if a.public else {}) | box)
    say("config", "settings " + ", ".join(f"{k} {'on' if cur[k] is True else 'off' if cur[k] is False else cur[k]}"
                                          for k in LAUNCH_SETTINGS)
        + (f", run limit {cur['run_s'] // 60} min" if a.public else "")
        + (f", round closes {a.timebox // 60}:{a.timebox % 60:02d} after the first reply (quiet {a.quiet} s)" if box else ""))

    if a.cloudflared:  # the fallback tunnel's own name is the judges' link: the fixed address in .env is set aside
        if a.whatsapp:
            say("NO-GO", "--whatsapp needs the fixed address (Meta's webhook points at it): drop --cloudflared or --whatsapp")
            return 1
        env["MOLBHAV_PUBLIC_URL"] = "off"
        os.environ["MOLBHAV_PUBLIC_URL"] = "off"
    if a.whatsapp:  # coord 2026-12-16: read-only GETs to Meta before anything starts; a FAIL stops the day here
        env["MOLBHAV_WA_ENABLED"] = "1"
        wc = subprocess.run([sys.executable, "-m", "molbhav.world.wa_check"], cwd=REPO, env=env, capture_output=True,
                            text=True, check=False, timeout=90)
        for ln in (wc.stdout or "").splitlines():  # world's check prints PASS/FAIL lines, never an id, token or URL
            say("whatsapp", ln)
        if wc.returncode != 0:
            say("NO-GO", "WhatsApp wiring check " + ("not configured" if wc.returncode == 2 else "FAILED")
                + " (lines above). Nothing was started.")
            say("fallback", "run again without --whatsapp: every supplier on the web phone page, and the pitch's "
                            "WhatsApp line falls back; or fix the line above (docs/whatsapp-setup.md) and run again")
            return 1
        say("GO", "whatsapp     wiring check passed; a bridge starts for each new negotiation")
        say("USER", "T-30 min: from the presenter's phone, send any message (e.g. 'hi') to the test number. That opens "
                    "WhatsApp's 24-hour window, so the agent's messages go out at once on stage")
    problems = headroom()
    try:  # sie: was the read cache filled by the reader we run now? WARN for the demo: replies may be read afresh
        from molbhav.sie.cache_audit import read_version_status

        rv = read_version_status(mode="live")  # sie FS40: the day reads through the live route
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
        # rehearsal 2026-12-15: preflight ran before the warm loop's first tick, so it always warned that the local
        # fallbacks (gliclass, bge-m3, reranker) were not loaded; one warm tick first loads them, then preflight checks
        say("sie", "warming once before preflight ...")
        w1 = subprocess.run(["nice", "-n", "10", *PY, "sie", "warm", "--final", "--once"], cwd=REPO, env=env,
                            capture_output=True, text=True, check=False)
        for ln in (w1.stdout or "").splitlines()[-2:]:
            say("sie", ln)
        say("sie", "preflight ...")
        pf = subprocess.run([*PY, "sie", "preflight"], cwd=REPO, env=env, capture_output=True, text=True, check=False)
        for ln in (pf.stdout or "").splitlines():
            say("sie", ln)
        if pf.returncode != 0:
            problems.append("SIE preflight said NO-GO (lines above)")
        stop_file.unlink(missing_ok=True)
        warm_log = open(live / "warm.log", "a")  # noqa: SIM115  # held while the warm loop runs
        # DECISIONS 22:45: the warm loop runs the whole final (every 240 s); its own process group, its PID in
        # warm.pid, stopped by that PID (the stop file first, then the group), never by a pattern
        warm = subprocess.Popen(["nice", "-n", "10", *PY, "sie", "warm", "--final", "--every", "240",
                                 "--stop-file", str(stop_file)], cwd=REPO, env=env, stdout=warm_log,
                                stderr=subprocess.STDOUT, start_new_session=True)
        procs.append(warm)
        (live / "warm.pid").write_text(str(warm.pid))
        say("sie", f"warm loop started, every 240 s (PID {warm.pid}, log {live / 'warm.log'})")

    if problems and not a.force and not a.dry:
        for p in problems:
            say("NO-GO", p)
        say("fallback", "play the recorded replay instead: open docs/site/index.html, or demo/demo-final.mp4")
        say("fallback", "or fix the line above and run this again; --force starts the console anyway")
        stop_file.touch()
        stop_warm(live)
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
        stop_file.touch()
        stop_warm(live)
        for p in procs:
            p.terminate()
        return 1
    say("GO", f"console      {base}/console")
    wa_runs: list[str] = []  # negotiations a WhatsApp bridge served today: each gets world's record at the end

    def bridge_target() -> str | None:
        """The newest negotiation that is going and has its session row (world: the bridge's first pass needs one)."""
        for d in sorted(live.glob("live-*"), key=lambda d: d.name, reverse=True):  # names sort by start time
            if (d / "run.db").exists():
                st = console.live_status(d.name) or {}
                if st.get("status") and st["status"] not in ("done", "stopped", "error"):
                    return d.name
        return None

    def follow_bridge() -> None:
        """world 2026-12-16: one bridge at a time, bound to one run id. A newer negotiation stops the previous bridge by
        its own process (waited for) before the next starts; a bridge that exits (no session row yet) is retried.
        Restarting is safe: the bridge's ledger never resends."""
        cur, cur_run = None, None
        while True:
            try:
                run = bridge_target()
            except Exception:  # noqa: BLE001 - a run.db mid-write: look again next tick
                run = None
            if cur is not None and cur.poll() is not None:  # exited: forget it, so the same run is retried
                procs.remove(cur) if cur in procs else None
                cur, cur_run = None, None
            if run and run != cur_run:
                if cur is not None:
                    cur.terminate()
                    try:
                        cur.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        cur.kill()
                        cur.wait(timeout=5)
                    if cur in procs:
                        procs.remove(cur)
                    say("whatsapp", f"bridge for {cur_run} stopped")
                blog = open(live / "wa-bridge.log", "a")  # noqa: SIM115  # held while that bridge runs
                cur = subprocess.Popen([*PY, "wa-bridge", "--interval", "2.5", "--run", run], cwd=REPO, env=env,
                                       stdout=blog, stderr=subprocess.STDOUT)
                procs.append(cur)
                cur_run = run
                wa_runs.append(run)
                say("whatsapp", f"bridge on for {run} (log {live / 'wa-bridge.log'}); if the phone gets a hello "
                                "template, reply to it once (no T-30 message, or more than 24 h ago)")
            time.sleep(2)

    if a.whatsapp:
        threading.Thread(target=follow_bridge, daemon=True).start()
    phone = f"http://{lan_ip()}:{a.port}" if a.lan else base
    say("GO", f"judge page   {phone}/judge?run=<run id>   (for your own check; judges only ever see the public link)")
    from molbhav.ui.console import public_base

    pub = public_base()  # the environment, else .env (DECISIONS 2026-12-16 22:05: Tailscale Funnel to the guard)
    say("GO" if pub else "info", "judges' QR   from the fixed address in MOLBHAV_PUBLIC_URL (not printed here)" if pub else
        "judges' QR   appears once the tunnel's name is read back (below)" if a.public else
        "judges' QR   hidden: MOLBHAV_PUBLIC_URL is not set, so the pages say \"We'll share the link in the call\"")
    say("GO", f"60-s card    {phone}/try?run=<run id>   (show it in the call before handing out the link)")
    say("GO", "reset between judges: Settings > Between judges > Reset for the next judge")
    say("GO", "plan B       press R in the console: the recorded replay of the same step; R again: back to live")
    say("GO", "fallback     docs/site/index.html (recorded replay), demo/demo-final.mp4")
    link_file = live / "public_url.txt"
    funnel_used: list[bool] = []  # turned on by this run: turned off at Ctrl-C
    if a.public:
        from molbhav.ui.public import cap_from_cost

        link_file.unlink(missing_ok=True)  # a link from an earlier start is dead: no QR until today's tunnel is up
        # a restart keeps the link judges already hold when the code is given (MOLBHAV_PUBLIC_TOKEN, never on argv)
        token = os.environ.get("MOLBHAV_PUBLIC_TOKEN") or secrets.token_urlsafe(16)
        genv = env | {"MOLBHAV_PUBLIC_TOKEN": token}  # not on the command line, where `ps` would show it
        guard_log = open(live / "guard.log", "a")  # noqa: SIM115  # held while the guard runs
        procs.append(subprocess.Popen([*PY, "ui", "public", "--follow", "--upstream", str(a.port), "--port",
                                       str(a.public_port), "--budget-usd", str(a.budget_usd)], cwd=REPO, env=genv,
                                      stdout=guard_log, stderr=subprocess.STDOUT))
        gbase = f"http://127.0.0.1:{a.public_port}"
        for _ in range(40):
            try:
                urllib.request.urlopen(gbase + "/static/molbhav.css", timeout=2)
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.5)
        else:
            say("NO-GO", f"the judges' guard did not answer on {gbase} (log {live / 'guard.log'}); no public link today")
        sized = cap_from_cost(a.budget_usd)
        say("public", f"guard        {gbase} (this laptop only): judge + supplier pages of the live negotiation, "
                      "nothing else")
        say("public", f"message cap  {sized['cap']} supplier messages for the session, all judges together "
                      f"({sized['trail']}; {sized['source']})")
        say("public", f"try it first {gbase}/judge?t={token}")
        tlog = live / "tunnel.log"  # kept on a restart: a running cloudflared still writes to it
        if pub and a.no_funnel:  # the smoke check: the guard and the QR's address, no public tunnel
            say("public", "--no-funnel: Funnel stays off; the guard answers on this laptop only (the QR still shows "
                          "the fixed address, which reaches nothing until Funnel is on)")
        elif pub:
            say("public", f"turning on Tailscale Funnel :{FUNNEL_PORT} -> this guard only (pkexec asks you to authorise)")
            if funnel_on(a.public_port, live / "funnel.log"):
                funnel_used.append(True)
                say("GO", f"funnel       on: the fixed address MOLBHAV_PUBLIC_URL reaches this guard (log {live / 'funnel.log'})")
            else:
                say("NO-GO", f"the Tailscale Funnel did not start (log {live / 'funnel.log'}): judges can't reach the "
                             "guard. Ctrl-C and run again with --cloudflared (no --whatsapp), or use the /try fallback")
        elif tunnel_name(tlog):
            say("public", f"a tunnel name is already in {tlog}: handed over below; if that tunnel is no longer "
                          "running, start it again with the command below")
        if not pub:
            say("USER", "to open the public link, run this in a second terminal (this script never runs it):")
            print("    " + tunnel_command(a.public_port, tlog), flush=True)
        say("public", f"fallback     {base}/try?mode=fallback   (if the tunnel fails: judges say it, you type it)")

        def hand_over(name: str) -> None:
            link_file.write_text(public_link(name, token))
            if pub:  # the fixed address is not printed; the console merges it with this file's code
                say("GO", f"public link  <MOLBHAV_PUBLIC_URL>/judge?t=…   (QR on {base}/try, /stage and in the console)")
                return
            say("GO", f"public link  {name}/judge?t={token}   (QR on {base}/try and in the console)")
            for _ in range(10):  # cloudflared writes its pidfile once connected, about when the name shows
                if tunnel_pid(tlog):
                    break
                time.sleep(0.5)
            say("GO", "teardown     " + teardown(tlog))

        def watch() -> None:
            name = pub.split("?")[0].rstrip("/") if pub else a.tunnel_url.rstrip("/") if a.tunnel_url else None
            while not name:
                time.sleep(1)
                name = tunnel_name(tlog)
            hand_over(name)

        threading.Thread(target=watch, daemon=True).start()
    say("GO", "Ctrl-C here stops the console" + (", the judges' guard" if a.public else "") + " and the warm loop")

    def stop(*_):
        stop_file.touch()
        link_file.unlink(missing_ok=True)  # the QR goes with the guard
        stop_warm(live)
        for p in reversed(procs):
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=30)
            except subprocess.TimeoutExpired:
                p.kill()
        if funnel_used:
            say("stop", f"Tailscale Funnel :{FUNNEL_PORT} " + ("off" if funnel_off(live / "funnel.log") else
                        f"did NOT turn off: run `pkexec tailscale funnel --https={FUNNEL_PORT} off`"))
        for run in dict.fromkeys(wa_runs):  # world's record, counts only: the file the README cites for WhatsApp
            rec = subprocess.run([sys.executable, "-m", "molbhav.world.wa_record", "--live", str(live), "--run", run,
                                  "--label", a.wa_label], cwd=REPO, env=env, capture_output=True, text=True,
                                 check=False, timeout=120)
            say("whatsapp", f"record for {run}: " + ((rec.stdout or "").strip() or "FAILED " + (rec.stderr or "").strip()[-200:]))
        if a.dry:
            end_day(live)  # a throwaway dir's workers would otherwise run on in a deleted folder
            shutil.rmtree(live, ignore_errors=True)  # the rehearsal's throwaway sessions
        say("stop", "console and warm loop stopped")
        left = running_sessions(live)
        if left:
            say("stop", f"{len(left)} negotiation(s) still running, kept for a restart: {', '.join(left)}. "
                        f"End of day: uv run python demo/final_day.py --end (live dir {live})")
        sys.exit(0)

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    while True:
        for p in list(procs):
            if p.poll() is not None:
                say("warn", f"{' '.join(p.args[-6:])} exited with {p.returncode}; see the logs in {live}")
                procs.remove(p)
        time.sleep(2)


if __name__ == "__main__":
    raise SystemExit(main())
