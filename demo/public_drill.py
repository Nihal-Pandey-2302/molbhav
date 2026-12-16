"""FH47 drill: four judges on phones at once through the public guard, on this laptop only, plus a 390 px shot of
every state a judge can meet.

    uv run python demo/public_drill.py [--out demo/out/ui-review/<date>/fh47] [--report demo/out/public-drill/<date>]

What runs: the console on a throwaway MOLBHAV_LIVE_DIR with the scripted mock worker (no agent, no SIE, no model:
nothing is spent), one negotiation with four human suppliers (S01, S02, S04, S13 = personas J1, J2, J4, J5), the
guard in --follow mode in front of it, and one headless Chrome with a separate browser context (own cookies) per
judge. No tunnel: everything is 127.0.0.1.

The drill: four judges open the link, pick four different suppliers in the same instant, open their chats and send
a reply in the same instant; a fifth judge finds every supplier taken (waiting state) and gets the next one given
back; then the states: taken under the finger, no code, expired, too fast (a second guard with a low rate), message
cap reached (a third guard whose cap is used up), negotiation ended, laptop down, and the fallback card.
Report: <report>/report.json (every check with its outcome); shots: <out>/<state>-390x844.png and a contact sheet.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "demo"))
from record_all import Cdp
from review_states import _sheet

PERSONAS = {"J1": "S01", "J2": "S02", "J4": "S04", "J5": "S13"}
W, H = 390, 844
SERVE = """import sys
from molbhav.ui import console, fixture, server
console._agent_live = lambda: None  # the scripted mock worker: no agent, no SIE, no model
db = sys.argv[1]
fixture.build(db)
server.serve(db, fixture.BUYER, fixture.CATALOGUE, console.ROOT, "fixture-run", int(sys.argv[2]))
"""


def _get(url: str, body: dict | None = None):
    req = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None,
                                 method="POST" if body is not None else "GET")
    return json.loads(urllib.request.urlopen(req, timeout=20).read())


def _wait(url: str, n: int = 80) -> None:
    for _ in range(n):
        try:
            urllib.request.urlopen(url, timeout=2)
            return
        except Exception:  # noqa: BLE001
            time.sleep(0.25)
    raise SystemExit(f"nothing answered on {url}")


class Browser:
    def __init__(self, port: int, prof: Path):
        self.port = port
        self.proc = subprocess.Popen(["nice", "google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu",
                                      "--hide-scrollbars", f"--remote-debugging-port={port}",
                                      f"--user-data-dir={prof}", "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(80):
            try:
                v = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version"))
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.25)
        self.root = Cdp(v["webSocketDebuggerUrl"])

    def phone(self) -> Cdp:
        """A new judge: its own browser context, so its own cookies and storage, at a phone's size."""
        ctx = self.root.call("Target.createBrowserContext")["browserContextId"]
        tid = self.root.call("Target.createTarget", url="about:blank", browserContextId=ctx)["targetId"]
        c = Cdp(f"ws://127.0.0.1:{self.port}/devtools/page/{tid}")
        c.call("Page.enable")
        c.call("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=1, mobile=True)
        return c

    def close(self):
        self.proc.terminate()


def go(c: Cdp, url: str, settle: float = 1.5) -> None:
    c.call("Page.navigate", url=url)
    time.sleep(settle)


def shot(c: Cdp, out: Path, name: str, shots: list) -> None:
    r = c.call("Page.captureScreenshot", format="png", clip={"x": 0, "y": 0, "width": W, "height": H, "scale": 1})
    p = out / f"{name}-{W}x{H}.png"
    p.write_bytes(base64.b64decode(r["data"]))
    shots.append(p)


def text(c: Cdp) -> str:
    return c.ev("document.body.innerText") or ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(REPO / "demo/out/ui-review" / date.today().isoformat() / "fh47"))
    ap.add_argument("--report", default=str(REPO / "demo/out/public-drill" / date.today().isoformat()))
    ap.add_argument("--port", type=int, default=8871)
    a = ap.parse_args(argv)
    out, rep = Path(a.out), Path(a.report)
    out.mkdir(parents=True, exist_ok=True)
    rep.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="molbhav-fh47-"))
    live = tmp / "live"
    live.mkdir()
    env = dict(os.environ, MOLBHAV_LIVE_DIR=str(live), MOLBHAV_PARSER="rules", MOLBHAV_SIE_MODE="off",
               MOLBHAV_REPLAY_DIR=str(tmp / "replay"), MOLBHAV_PUBLIC_TOKEN="drill-token", MOLBHAV_NO_RESUME="1")
    env["MOLBHAV_PUBLIC_URL"] = "off"  # no public address from .env either
    up, gp, gslow, gcap = a.port, a.port + 1, a.port + 2, a.port + 3
    procs: list[subprocess.Popen] = []
    logs = open(tmp / "servers.log", "w")  # noqa: SIM115  # held while the servers run

    def start(args: list[str], e: dict | None = None) -> subprocess.Popen:
        p = subprocess.Popen(args, cwd=REPO, env=e or env, stdout=logs, stderr=subprocess.STDOUT)
        procs.append(p)
        return p

    def guard(port: int, *extra: str) -> subprocess.Popen:
        p = start([sys.executable, "-m", "molbhav.cli", "ui", "public", "--follow", "--upstream", str(up), "--port",
                   str(port), *extra])
        _wait(f"http://127.0.0.1:{port}/static/molbhav.css")
        return p

    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail and not ok else ""), flush=True)

    ui = start([sys.executable, "-c", SERVE, str(tmp / "f.db"), str(up)])
    _wait(f"http://127.0.0.1:{up}/api/console/config")
    ubase, gbase = f"http://127.0.0.1:{up}", f"http://127.0.0.1:{gp}"
    guard(gp)
    br = Browser(a.port + 600, tmp / "prof")
    shots: list[Path] = []
    try:
        j0 = br.phone()
        go(j0, f"{gbase}/judge?t=drill-token", 2.5)
        check("waiting before the owner starts", "Waiting for the owner to start" in text(j0))
        shot(j0, out, "a-waiting-for-run", shots)
        run = _get(ubase + "/api/console/start", {"text": "2 tonnes TMT 12 mm", "item": {
            "sku": "TMT-12-FE500D", "name": "TMT bar 12 mm Fe500D"}, "qty": 2,
            "suppliers": {s: "human" for s in PERSONAS.values()}})["run_id"]
        time.sleep(4.5)  # the page polls every 4 s; the guard looks for the live run every 2 s
        check("the waiting page opens the run by itself", f"run={run}" in (j0.ev("location.href") or "")
              and "Who do you want to be" in text(j0), j0.ev("location.href") or "")
        shot(j0, out, "b-pick-4-free", shots)

        judges = [j0] + [br.phone() for _ in range(3)]
        for j in judges[1:]:
            go(j, f"{gbase}/judge?t=drill-token", 0.2)
        time.sleep(2.5)
        t0 = time.monotonic()
        for j, pid in zip(judges, PERSONAS, strict=True):  # four taps within a few ms
            j.ev(f"claim({json.dumps(pid)})")
        time.sleep(2)
        cards = [text(j) for j in judges]
        firms = [j.ev("(document.querySelector('.who .sub')||{}).textContent||''") for j in judges]
        check("four judges hold four different suppliers", all("your floor" in c.lower() for c in cards)
              and len(set(firms)) == 4 and all(firms), json.dumps(firms))
        shot(judges[0], out, "c-card", shots)
        claims = json.loads((live / "judge_claims.json").read_text())[run]
        check("each claim has its own phone id", len({c["holder"] for c in claims.values()}) == 4, json.dumps(claims))

        late = br.phone()
        go(late, f"{gbase}/judge?t=drill-token", 3)
        check("a fifth judge waits: every supplier taken", "Every supplier is taken right now" in text(late))
        shot(late, out, "d-all-taken-waiting", shots)

        for j, (pid, sup) in zip(judges, PERSONAS.items(), strict=True):
            go(j, f"{gbase}/supplier?run={run}&supplier={sup}", 0.2)
        time.sleep(2.5)
        for j, sup in zip(judges, PERSONAS.values(), strict=True):  # four replies within a few ms
            j.ev(f"document.getElementById('t').value='rate {sup} 55000 per tonne, GST extra';"
                 "document.getElementById('f').requestSubmit()")
        sent_at = time.monotonic() - t0
        time.sleep(4)
        per = {}
        for sup in PERSONAS.values():
            th = _get(f"{ubase}/api/supplier/thread?run={run}&supplier={sup}")
            per[sup] = [m["text"] for m in th["messages"] if m["dir"] == "you"].count(f"rate {sup} 55000 per tonne, GST extra")
        check("four replies at once: each landed once in its own thread", set(per.values()) == {1}, json.dumps(per))
        check("each judge's chat shows the agent's answer", all("aapka message mila" in text(j) for j in judges))
        shot(judges[0], out, "e-chat-after-reply", shots)

        judges[3].ev("fetch('/api/judge/release',{method:'POST',body:JSON.stringify({})})")
        time.sleep(4.5)
        check("the waiting judge sees the given-back supplier", "Free" in text(late) and
              "Every supplier is taken" not in text(late))
        late2 = br.phone()  # taken under the finger: the list is drawn, another judge takes it, then the tap
        go(late2, f"{gbase}/judge?run={run}&t=drill-token", 2.5)
        late.ev("claim('J5')")
        time.sleep(1.5)
        late2.ev("claim('J5')")
        time.sleep(2)
        check("taken under the finger: told, back to the list", "Another judge took that supplier" in text(late2))
        shot(late2, out, "f-taken-flash", shots)

        x = br.phone()
        go(x, f"{gbase}/judge?run={run}")
        check("no code: designed page", "This link needs its code" in text(x))
        shot(x, out, "g-no-code", shots)
        go(x, f"{gbase}/judge?run={run}&t=yesterdays-token")
        check("expired code: designed page", "This link has expired" in text(x))
        shot(x, out, "h-expired", shots)
        go(x, f"{gbase}/supplier?run=old-run&supplier=S01&t=drill-token")
        check("an old negotiation: ended page", "This negotiation has ended" in text(x))
        shot(x, out, "i-ended", shots)

        guard(gslow, "--rate", "3")
        s = br.phone()
        for _ in range(4):
            go(s, f"http://127.0.0.1:{gslow}/judge?run={run}&t=drill-token", 0.3)
        time.sleep(0.5)
        check("too fast: designed page that retries", "One moment" in text(s))
        shot(s, out, "j-slow", shots)

        (live / "public_used.json").write_text(json.dumps({"used": 10**6, "cap": 0}))  # a used-up budget
        guard(gcap)
        cbase = f"http://127.0.0.1:{gcap}"
        c = judges[0]
        go(c, f"{cbase}/supplier?run={run}&supplier=S01&t=drill-token", 2.5)
        c.ev("document.getElementById('t').value='last offer 54500';document.getElementById('f').requestSubmit()")
        time.sleep(2)
        check("message cap: the chat says the demo is full", "The demo is full for today" in text(c))
        shot(c, out, "k-cap-reached", shots)

        lv = judges[1]
        go(lv, f"{gbase}/supplier?run={run}&supplier=S02", 2.5)
        fb = br.phone()
        fb.call("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=1, mobile=True)
        go(fb, f"{ubase}/try?mode=fallback&run={run}", 2.5)
        check("fallback card lists the run's suppliers", "Tell us what to say" in text(fb)
              and "Shree Ganesh" in text(fb))
        shot(fb, out, "l-fallback-card", shots)
        fb.call("Emulation.setDeviceMetricsOverride", width=1920, height=1080, deviceScaleFactor=1, mobile=False)
        time.sleep(0.8)  # the card is for the shared screen: its own full-size shot, outside the phone sheet
        r = fb.call("Page.captureScreenshot", format="png")
        (out / "l-fallback-card-1920x1080.png").write_bytes(base64.b64decode(r["data"]))
        ui.terminate()
        ui.wait(10)
        time.sleep(3)
        check("laptop down mid-chat: one line, chat kept", "isn't answering" in text(lv) and "Buyer" in text(lv))
        shot(lv, out, "m-down-mid-chat", shots)
        go(x, f"{gbase}/judge?t=drill-token", 2)
        check("laptop down on open: designed page", "Molbhav isn't answering" in text(x))
        shot(x, out, "n-down-page", shots)
        _sheet(shots, out / "sheet-fh47.png", "FH47 public link: what a judge's phone shows (390x844)")
    finally:
        br.close()
        for p in procs:
            p.terminate()
        logs.close()
        time.sleep(0.5)
        shutil.rmtree(tmp, ignore_errors=True)
    res = {"date": date.today().isoformat(), "judges_at_once": 4, "replies_sent_within_s_of_first_tap": round(sent_at, 1),
           "engine": "scripted mock worker (no agent, no SIE, no model)", "tunnel": "none: 127.0.0.1 only",
           "checks": checks, "passed": sum(c["ok"] for c in checks), "total": len(checks),
           "shots": [str(p.relative_to(REPO)) if p.is_relative_to(REPO) else str(p) for p in shots]}
    (rep / "report.json").write_text(json.dumps(res, indent=1))
    print(f"{res['passed']}/{res['total']} checks passed; report {rep / 'report.json'}")
    return 0 if res["passed"] == res["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
