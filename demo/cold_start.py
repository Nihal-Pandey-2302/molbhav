"""FH23: a judge's first minute, cold, recorded locally (never uploaded).

A judge who has never seen Molbhav is played at reading pace, from the moment the link reaches them to their first
message sent: on a phone (the shared screen shows the /try card beside it, then the owner console), or on a laptop
(the judge opens the link there). Every screen is also saved as a still, for the hesitation list.

    uv run python demo/cold_start.py --mode phone
    uv run python demo/cold_start.py --mode laptop

The session is a recorded live run (rehearsal 4's copy, set running), served from a throwaway live dir, so nothing
spends: no agent runs and the first message stays "sent". Output: demo/out/cold-start-<date>/<mode>/.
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "demo"))
import review_states as RS
from record_all import Cdp
from rehearse import Recorder

from molbhav.ui import draft_video as V

# what a judge types first, by the persona's language (they choose their own words; this is a typical opener)
FIRST = {"hi": "नमस्ते, 12 mm TMT का रेट 58,500 टन, GST अलग, भाड़ा अलग। 50% एडवांस चाहिए।",
         "mr": "नमस्कार, 12 mm TMT चा दर 58,500 टन, GST वेगळा, भाडे वेगळे. 50% आगाऊ.",
         "hinglish": "Rate 58,500 per tonne, GST extra, freight extra. 50% advance chahiye.",
         "en": "Rate 58,500 per tonne, GST extra, freight extra. 50% advance please."}


def fresh(c) -> None:
    """Run 10 as a judge finds it: enquiries sent to the three suppliers, no reply yet, the agent waiting."""
    dst = Path(c.execute("pragma database_list").fetchone()[2]).parent
    cut = c.execute("select min(id) from events where kind='message_in'").fetchone()[0]
    c.execute("delete from events where id>=?", (cut,))
    c.execute("delete from messages where direction='in'")
    outs = {json.loads(b).get("out_id") for (b,) in c.execute("select body from events where kind='message_out'")}
    for (o,) in c.execute("select out_id from outbound").fetchall():
        if o not in outs:
            c.execute("delete from outbound where out_id=?", (o,))
    c.execute(f"delete from messages where direction='out' and msg_id not in ({','.join('?' * len(outs))})", tuple(outs))
    for t in ("quote_lines", "decisions", "approvals", "owner_questions", "owner_actions", "human_inbound", "audit"):
        c.execute(f"delete from {t}")
    c.execute("update threads set status='enquired'")
    for (rid, stj) in c.execute("select run_id, state from runs").fetchall():
        st = json.loads(stj or "{}")
        for th in (st.get("threads") or {}).values():
            th["status"] = "enquired"
        c.execute("update runs set state=? where run_id=?", (json.dumps(st | {"pos": []}), rid))
    c.execute("update sessions set status='running', phase='waiting', since=?, round=0, messages=3, elapsed_s=8,"
              " limit_fired=null, error=null", (time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),))
    for f in ("po.json", "po.html", "po-doc.json", "summary.json"):
        (dst / f).unlink(missing_ok=True)
    (dst / "spend.jsonl").write_text("")
    (dst / "sie_usage.jsonl").write_text("")


def ev(c: Cdp, js: str):
    return c.call("Runtime.evaluate", expression=js, returnByValue=True, awaitPromise=True).get("result", {}).get("value")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mode", choices=("phone", "laptop"), default="phone")
    ap.add_argument("--out", default=str(ROOT / "demo" / "out" / f"cold-start-{date.today().isoformat()}"))
    ap.add_argument("--port", type=int, default=8871)
    ap.add_argument("--fps", type=float, default=4.0)
    ap.add_argument("--keep-frames", action="store_true")
    ap.add_argument("--persona", default="", help="persona id to pick (default: the first free one that is not tricky)")
    a = ap.parse_args()
    out = Path(a.out) / a.mode
    shutil.rmtree(out, ignore_errors=True)
    (out / "stills").mkdir(parents=True)
    tmp = Path(tempfile.mkdtemp(prefix="molbhav-cold-"))
    live = tmp / "live"
    live.mkdir()
    RS.SUFFIX["cold"] = "0c11"
    src = next((ROOT / "demo/out/rehearsal-2026-12-13").glob("run10/live-*"))
    run = RS._session(src, live, "cold", fresh)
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
    t0 = time.time()
    beats: list[tuple[float, str]] = []
    recs: list[Recorder] = []
    steps: list[dict] = []

    def beat(text: str) -> None:
        beats.append((time.time(), text))
        print(round(time.time() - t0, 1), text, flush=True)

    def still(c: Cdp, name: str) -> None:
        p = out / "stills" / f"{len(steps):02d}-{name}.png"
        p.write_bytes(base64.b64decode(c.call("Page.captureScreenshot", format="png")["data"]))
        steps.append({"t": round(time.time() - t0, 1), "step": name, "still": str(p.relative_to(ROOT))})

    def tab(w: int, h: int, mobile: bool, url: str, rec_as: str) -> Cdp:
        tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{cport}/json"))
        page = next(t for t in tabs if t["type"] == "page")
        c0 = Cdp(page["webSocketDebuggerUrl"])
        tid = c0.call("Target.createTarget", url="about:blank")["targetId"]
        pt = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{cport}/json")) if t.get("id") == tid)
        c = Cdp(pt["webSocketDebuggerUrl"])
        c.call("Page.enable")
        c.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=2 if mobile else 1, mobile=mobile)
        if mobile:
            c.call("Emulation.setTouchEmulationEnabled", enabled=True)
        c.call("Page.navigate", url=base + url)
        recs.append(Recorder(pt["webSocketDebuggerUrl"], out / "frames" / rec_as, t0, a.fps if not mobile else a.fps / 2))
        recs[-1].start()
        return c

    try:
        for _ in range(80):
            try:
                json.load(urllib.request.urlopen(f"http://127.0.0.1:{cport}/json"))
                urllib.request.urlopen(base + "/api/console/config")
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.5)
        if a.mode == "phone":
            shared = tab(1920, 1080, False, f"/try?run={run}", "console")
            beat("The shared screen shows how to try it; the judge scans the code")
            time.sleep(3)
            still(shared, "try-card")
            time.sleep(4)
            me = tab(390, 844, True, f"/judge?run={run}", "phone")
        else:
            me = tab(1440, 810, False, f"/judge?run={run}", "console")  # the video's 16:9 frame
        beat("The link opens: pick a supplier to play")
        time.sleep(3)
        still(me, "judge-pick")
        time.sleep(3)
        pick = ev(me, "(()=>{const b=[...document.querySelectorAll('button.pick:not([disabled])')];"
                      f"const want={json.dumps(a.persona)};const x=b.find(e=>want?e.textContent.includes(want):!e.querySelector('.badge.red'))||b[0];"
                      "if(!x)return null;const n=x.querySelector('.nm').textContent;x.click();return n})()")
        beat(f"Picks {pick}: the card says who they are, their first quote and their secret floor")
        time.sleep(3)
        still(me, "card-top")
        time.sleep(9)  # reading the card
        ev(me, "document.querySelector('#body').scrollBy({top:400,behavior:'smooth'})")
        time.sleep(4)
        still(me, "card-bottom")
        time.sleep(4)
        lang = ev(me, "(JSON.parse(localStorage.getItem(Object.keys(localStorage).find(k=>k.startsWith('molbhav-judge-')))||'{}').card||{}).language") or "hinglish"
        ev(me, "document.querySelector('#foot a.btn.primary').click()")
        beat("Opens the chat: the buyer's agent has already asked for a quote")
        time.sleep(3)
        still(me, "chat-open")
        time.sleep(4)
        text = FIRST.get(lang, FIRST["hinglish"])
        ev(me, "document.querySelector('#t').focus()")
        for i in range(0, len(text), 3):  # typing at a person's pace
            me.call("Input.insertText", text=text[i:i + 3])
            time.sleep(0.35)
        still(me, "typed")
        beat("Sends a first quote in their own words")
        ev(me, "document.querySelector('#f').requestSubmit()")
        time.sleep(3)
        still(me, "sent")
        if a.mode == "phone":
            ev(shared, f"location.href='/console?guide=0&run={run}'")
            beat("The owner screen shows the negotiation the judge just joined")
            time.sleep(4)
            still(shared, "owner-screen")
        time.sleep(4)
    finally:
        for r in recs:
            r.stop.set()
        for r in recs:
            r.join(timeout=5)
        ui.terminate()
        ch.terminate()
        log.close()
        time.sleep(0.5)
        shutil.rmtree(tmp, ignore_errors=True)
    end = time.time() - t0
    caps = [(b - t0, (beats[i + 1][0] if i + 1 < len(beats) else time.time()) - t0, s) for i, (b, s) in enumerate(beats)]
    (out / "captions.srt").write_text(V.srt(caps))
    (out / "steps.json").write_text(json.dumps({"mode": a.mode, "run": run, "seconds": round(end, 1), "steps": steps},
                                               indent=1, ensure_ascii=False))
    mp4 = V.compose(out / "frames", caps, out / "cold-start.mp4", title=f"Cold start, {a.mode}",
                    phone_label="The judge's phone", phone_wait="", footer="local recording, no narration")
    if not a.keep_frames:
        shutil.rmtree(out / "frames", ignore_errors=True)  # the video and the stills are what anyone reads
    print(mp4, round(end, 1), "s")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("MOLBHAV_NO_RESUME", "1")  # copied or staged sessions here: the console must not restart their workers
    raise SystemExit(main())
