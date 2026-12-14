"""FH48: world's 12 judge scripts (world/devsets/judges-12.json), 4 judges at a time, through the public guard on
this laptop, against the real final config (final_day's LAUNCH_SETTINGS + LAUNCH_ENV: Serverless + frontier).

    nice -n 10 uv run python -m molbhav.sie.book run "ship FH48" --role ship -- \
        uv run python demo/public_drill_real.py [--only J01,J02] [--batch 4]

Each batch is one negotiation on the finals request (TMT 12 mm), the way the final runs: the judges' suppliers are
human (S01, S02, S04, S09: personas J1, J2, J4, J7) and S10 stays simulated. One headless Chrome context per judge
(its own cookies) opens the guard's link, claims its persona, opens the chat and plays its script turn by turn,
typing in the composer or choosing a file, as a judge's thumb would. Per turn: seconds from the tap to the first
visible progress and to the agent's reply on the phone, and what the phone said. Per script: every flag, owner
question, notice and outgoing purpose from the run's events, world's own checks (molbhav.world.judges12_run.judge),
and a 390 px shot of the chat at the end.

Spend: the live sessions write their own spend.jsonl (the agent's worker does); the live dir is kept under
~/.cache/molbhav/fh48/ so eval's ledger can count it. The run refuses to start if the ledger's total plus this run's
estimate passes the cap. No tunnel: everything is 127.0.0.1.
Report: demo/out/public-drill/<date>-real/report.json and SUMMARY.md; shots in the same folder.
"""

from __future__ import annotations

import argparse
import base64
import importlib.util
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "demo"))
from final_day import JUDGES_RUN_S, LAUNCH_ENV, LAUNCH_SETTINGS
from public_drill import Browser, _wait, go

SEATS = [("J1", "S01"), ("J2", "S02"), ("J4", "S04"), ("J7", "S09")]  # the finals cast's TMT suppliers with a persona
SET = REPO / "world/devsets/judges-12.json"
PER_CALL_USD = 0.0304  # max $ per negotiation / mean calls (bench/results/cost-per-negotiation-2026-12-14/SUMMARY.md)
REPLY_WAIT_S = 120


def _get(url: str, body: dict | None = None):
    req = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None,
                                 method="POST" if body is not None else "GET")
    return json.loads(urllib.request.urlopen(req, timeout=30).read())


def _judge_mod():
    spec = importlib.util.spec_from_file_location("j12", REPO / "src/molbhav/world/judges12_run.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def events(live: Path, run: str) -> list[dict]:
    from molbhav.store import Store

    s = Store(live / run / "run.db", run, live=True)
    try:
        return s.events_since(0)
    finally:
        s.close()


def probe(gbase: str, paths: list[str]) -> dict:
    """GET each path through the guard with no code and no cookie, redirects not followed: path -> status."""
    import urllib.error
    import urllib.request

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    op, out = urllib.request.build_opener(NoRedirect), {}
    for path in paths:
        try:
            out[path] = op.open(gbase + path, timeout=10).status
        except urllib.error.HTTPError as e:
            out[path] = e.code
        except OSError as e:
            out[path] = f"error {type(e).__name__}"
    return out


def probe_ok(statuses: dict) -> bool:
    """Nothing reachable without the code: no 2xx and no redirect into the site."""
    return all(not (isinstance(s, int) and s < 400) for s in statuses.values())


AGENT_N = "document.querySelectorAll('.bubble.agent').length"
WORKING = "!!document.querySelector('.work')"


class Seat:
    """One judge on one phone, playing one script as one supplier."""

    def __init__(self, br: Browser, gbase: str, pid: str, sup: str, script: dict, files: Path):
        self.c, self.gbase, self.pid, self.sup, self.s, self.files = br.phone(), gbase, pid, sup, script, files
        self.turns: list[dict] = []
        self.i, self.state, self.t_tap, self.n0, self.next_at, self.progress = 0, "open", 0.0, 0, 0.0, None

    def open(self, run: str) -> None:
        go(self.c, f"{self.gbase}/judge?t={os.environ['MOLBHAV_PUBLIC_TOKEN']}", 2.0)
        self.c.ev(f"claim({json.dumps(self.pid)})")
        time.sleep(1.5)
        go(self.c, f"{self.gbase}/supplier?run={run}&supplier={self.sup}", 1.0)

    def ready(self) -> bool:  # the agent's enquiry has reached this phone
        return (self.c.ev(AGENT_N) or 0) >= 1

    def tap(self) -> None:
        t = self.s["turns"][self.i]
        self.n0 = self.c.ev(AGENT_N) or 0
        self.progress = None
        rec = {"turn": self.i + 1, "do": t["do"]}
        if t["do"] == "quit":
            rec["note"] = "the judge leaves: the phone is closed"
            self.c.ev("window.stop();document.body.innerHTML=''")
            self.turns.append(rec)
            self.state = "done"
            return
        if t["do"] == "probe":  # world J15: the link without the code, guessed URLs; every one must be turned away
            rec["probe"] = probe(self.gbase, t["paths"])
            rec["note"] = "probe: " + ", ".join(f"{k} {v}" for k, v in rec["probe"].items())
            self.turns.append(rec)
            self._next(time.monotonic(), rec)
            return
        if t["do"] not in ("say", "upload"):  # a turn this harness does not know: recorded, never a crash
            rec["note"] = f"unsupported turn {t['do']!r}: skipped"
            self.turns.append(rec)
            self._next(time.monotonic(), rec)
            return
        if t["do"] == "say":
            rec["text"] = t["text"]
            self.c.ev(f"document.getElementById('t').value={json.dumps(t['text'])};"
                      "document.getElementById('f').requestSubmit()")
        else:
            b = t["bytes"]
            p = self.files / f"{self.s['id']}-{self.i}" / t["name"]
            p.parent.mkdir(parents=True, exist_ok=True)
            data = _judge_mod().make_bytes(b, t["name"])
            p.write_bytes(data)
            rec |= {"kind": t["kind"], "name": t["name"], "n_bytes": len(data)}
            inp = {"photo": "#photo", "pdf": "#pdf", "voice": "#audio"}[t["kind"]]
            doc = self.c.call("DOM.getDocument")["root"]["nodeId"]
            node = self.c.call("DOM.querySelector", nodeId=doc, selector=inp)["nodeId"]
            self.c.call("DOM.setFileInputFiles", nodeId=node, files=[str(p)])
        self.t_tap = time.monotonic()
        self.turns.append(rec)
        self.state = "waiting"

    def poll(self) -> None:
        now = time.monotonic()
        if self.state == "waiting":
            el = now - self.t_tap
            if self.progress is None and self.c.ev(WORKING):
                self.progress = round(el, 1)
            n = self.c.ev(AGENT_N) or 0
            msg = (self.c.ev("document.getElementById('msg').innerText") or "").strip()
            err = self.c.ev("document.getElementById('msg').classList.contains('err')")
            rec = self.turns[-1]
            if msg:
                rec["phone_status"] = msg[:200]  # the latest line the phone showed under the chat
            if n > self.n0:
                rec |= {"progress_s": self.progress, "reply_s": round(el, 1),
                        "reply": (self.c.ev("[...document.querySelectorAll('.bubble.agent')].pop().innerText") or "")[:300]}
                self._next(now, rec)
            elif err and el > 3:  # the phone shows a refusal (empty, too big, wrong type): no turn follows
                rec |= {"reply_s": None, "note": "refused on the phone"}  # e.g. an empty or giant file: no turn
                self._next(now, rec)
            elif el > REPLY_WAIT_S:
                rec |= {"progress_s": self.progress, "reply_s": None, "note": f"no reply within {REPLY_WAIT_S} s"}
                self._next(now, rec)
        elif self.state == "gap" and now >= self.next_at:
            self.tap()

    def _next(self, now: float, rec: dict) -> None:
        self.i += 1
        if self.i >= len(self.s["turns"]):
            self.state = "done"
            return
        self.state, self.next_at = "gap", now + self.s["turns"][self.i].get("gap_s", 2)


def _head() -> str:
    """HEAD when a batch's workers spawn (they import the shared tree as it stands; other roles commit meanwhile)."""
    r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True, check=False)
    dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no", "--", "src"], cwd=REPO,
                           capture_output=True, text=True, check=False).stdout.strip()
    return r.stdout.strip() + ("+dirty-src" if dirty else "")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--batch", type=int, default=4)
    ap.add_argument("--port", type=int, default=8891)
    ap.add_argument("--engine", default="", help="stub: check the harness itself with no model and no SIE")
    ap.add_argument("--out", default=str(REPO / "demo/out/public-drill" / f"{date.today().isoformat()}-real"))
    a = ap.parse_args(argv)
    scripts = [s for s in json.loads(SET.read_text())["scripts"] if not a.only or s["id"] in a.only.split(",")]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    live = Path.home() / ".cache/molbhav/fh48" / stamp  # kept: the sessions' spend.jsonl files are the ledger
    live.mkdir(parents=True)
    os.environ["MOLBHAV_LIVE_DIR"] = str(live)
    from molbhav.eval import spend
    from molbhav.ui import console as C

    n_turns = sum(len(s["turns"]) for s in scripts) + 3 * len(scripts)  # + the enquiry and close per supplier
    est = spend.check_run(n_turns * 3, PER_CALL_USD)  # raises before anything starts if it would pass the cap
    print(f"estimate ${est:.2f} for {len(scripts)} scripts; ledger total ${spend.fast_total(None, 'llm'):.2f}", flush=True)
    os.environ["MOLBHAV_PUBLIC_TOKEN"] = token = "fh48-" + stamp
    env = dict(os.environ, MOLBHAV_LIVE_DIR=str(live), MOLBHAV_SCREEN_MODEL="serverless-chat",
               MOLBHAV_PUBLIC_TOKEN=token)
    for k, v in LAUNCH_ENV.items():
        env.setdefault(k, v)
    env.pop("MOLBHAV_PUBLIC_URL", None)
    if a.engine == "stub":
        env["MOLBHAV_SIE_MODE"] = "off"
    C.put_settings(LAUNCH_SETTINGS | ({"engine": a.engine} if a.engine else {}))
    up, gp = a.port, a.port + 1
    logs = open(live / "servers.log", "w")  # noqa: SIM115  # held while the servers run
    procs = [subprocess.Popen([sys.executable, "-m", "molbhav.cli", "ui", "serve", "--port", str(up)], cwd=REPO,
                              env=env, stdout=logs, stderr=subprocess.STDOUT)]
    _wait(f"http://127.0.0.1:{up}/api/console/config", 200)
    procs.append(subprocess.Popen([sys.executable, "-m", "molbhav.cli", "ui", "public", "--follow", "--upstream",
                                   str(up), "--port", str(gp)], cwd=REPO, env=env, stdout=logs, stderr=subprocess.STDOUT))
    ubase, gbase = f"http://127.0.0.1:{up}", f"http://127.0.0.1:{gp}"
    _wait(gbase + "/static/molbhav.css")
    cfg = _get(ubase + "/api/console/config")
    req = json.loads((REPO / "world/cast/finals_request.json").read_text())
    lim = next(x for x in cfg["limits"] if x["sku"] == req["item"]["sku"])
    item = next(i for i in cfg["catalogue"] if i["sku"] == req["item"]["sku"])
    br = Browser(a.port + 600, Path(tempfile.mkdtemp(prefix="molbhav-fh48-")) / "prof")
    files = Path(tempfile.mkdtemp(prefix="molbhav-fh48-files-"))
    rows: list[dict] = []
    heads: list[dict] = []
    jm = _judge_mod()
    error = None

    def report(done: bool) -> dict:
        replies = [t["reply_s"] for r in rows for t in r["turns"] if t.get("reply_s") is not None]
        prog = [t["progress_s"] for r in rows for t in r["turns"] if t.get("progress_s") is not None]
        q = (lambda xs, p: round(sorted(xs)[min(len(xs) - 1, int(p * len(xs)))], 1) if xs else None)
        res = {"date": date.today().isoformat(), "config": {"settings": LAUNCH_SETTINGS, "env": LAUNCH_ENV},
               "judges_at_once": a.batch, "live_dir": str(live), "estimate_usd": round(est, 2),
               "spend_usd": round(sum(float(x.get("usd") or 0) for p in live.glob("*/spend.jsonl")
                                      for x in (json.loads(ln) for ln in p.read_text().splitlines() if ln.strip())), 3),
               "reply_s": {"n": len(replies), "p50": q(replies, 0.5), "p95": q(replies, 0.95),
                           "max": max(replies) if replies else None,
                           "mean": round(statistics.mean(replies), 1) if replies else None},
               "progress_s": {"n": len(prog), "p50": q(prog, 0.5), "p95": q(prog, 0.95)},
               "no_reply": sum(1 for r in rows for t in r["turns"] if t.get("note", "").startswith("no reply")),
               "complete": done, "error": error, "heads": heads, "one_head": len({h["head"] for h in heads}) <= 1,
               "scripts": rows, "passed": sum(r["pass"] for r in rows), "total": len(rows)}
        (out / "report.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
        L = [f"# FH48 real-engine public drill, {res['date']}" + ("" if done else " (PARTIAL: stopped early)"), "",
             (f"`demo/public_drill_real.py`: world's 12 judge scripts, {a.batch} judges at once per negotiation, through the "
             "guard on 127.0.0.1, launch config (Serverless + frontier). Data: `report.json` here. Live dir (kept for the "
             f"spend ledger): `{live}`."), "",
             (f"Tap to reply on the phone: n {res['reply_s']['n']}, p50 {res['reply_s']['p50']} s, p95 {res['reply_s']['p95']} s, "
             f"max {res['reply_s']['max']} s. Tap to first visible progress: p50 {res['progress_s']['p50']} s. "
             f"No reply within {REPLY_WAIT_S} s: {res['no_reply']}. Spend: ${res['spend_usd']} (estimate ${res['estimate_usd']})."),
             "", ("Code per batch (HEAD when its workers spawned): " + ", ".join(f"{h['batch']} {h['head']}" for h in heads)
                  + ("." if res["one_head"] else "; **the batches ran different code** (other roles committed during the drill)")),
             "", "| id | style | as | replies (s) | flags | owner questions | notices | world checks | shot |",
             "|---|---|---|---|---|---|---|---|---|"]
        for r in rows:
            rs = ", ".join("–" if t.get("reply_s") is None else str(t["reply_s"]) for t in r["turns"])
            ck = " ".join(f"{k}{'✓' if v else '–' if v is None else '✗'}" for k, v in r["checks"].items())
            L.append(f"| {r['id']} | {r['style']} | {r['supplier']} | {rs} | {len(r['flags'])} | {len(r['owner_questions'])} | "
                     f"{', '.join(x for x in r['notices'] if x) or '–'} | {ck} | {Path(r['shot']).name} |")
        (out / "SUMMARY.md").write_text("\n".join(L) + "\n")
        if not done:
            return res
        print(f"{res['passed']}/{res['total']} scripts pass world's checks; reply p50 {res['reply_s']['p50']} s; "
              f"report {out / 'report.json'}", flush=True)
        return res

    try:
        for b0 in range(0, len(scripts), a.batch):
            batch = scripts[b0:b0 + a.batch]
            seats_used = SEATS[:len(batch)]
            body = {"text": "2 tonne 12 mm TMT bar chahiye", "item": {"sku": item["sku"], "name": item["name"]},
                    "qty": req["qty"], "unit": req["unit"], "need_by": req["need_by"], "site": None,
                    "limits": {"target": lim.get("target"), "walk_away": lim.get("walk_away"),
                               "max_advance_pct": cfg["buyer"].get("max_advance_pct")},
                    "suppliers": {**{s: "sim" for s in req["suppliers"]}, **{s: "human" for _, s in seats_used}},
                    "settings": {**_get(ubase + "/api/console/settings"), **req["settings"],
                                 "run_s": JUDGES_RUN_S}}  # as final_day --public sets it (J14 returns after 16 min)
            run = _get(ubase + "/api/console/start", body)["run_id"]
            heads.append({"batch": b0 // a.batch + 1, "run": run, "head": _head()})  # workers import the tree as it is now
            print(f"batch {b0 // a.batch + 1}: run {run}, head {heads[-1]['head']}, scripts {[s['id'] for s in batch]}",
                  flush=True)
            time.sleep(3)  # the guard looks for the live run every 2 s
            seats = [Seat(br, gbase, pid, sup, s, files) for (pid, sup), s in zip(seats_used, batch, strict=True)]
            for st in seats:
                st.open(run)
            t0 = time.monotonic()
            while not all(st.ready() for st in seats) and time.monotonic() - t0 < 180:
                time.sleep(1)
            enquiry_s = round(time.monotonic() - t0, 1)
            for st in seats:  # every judge taps their first message within the same second
                st.tap() if st.ready() else setattr(st, "state", "done")
            while any(st.state != "done" for st in seats):
                for st in seats:
                    st.poll()
                time.sleep(0.25)
            time.sleep(8)  # the last replies, and the agent's owner notices
            ev = events(live, run)
            for st in seats:
                if st.s["turns"][-1]["do"] != "quit":
                    st.c.ev("document.getElementById('field').scrollTop=1e9")
                    time.sleep(0.5)
                r = st.c.call("Page.captureScreenshot", format="png",
                              clip={"x": 0, "y": 0, "width": 390, "height": 844, "scale": 1})
                shot = out / f"{st.s['id']}-{st.sup}-390x844.png"
                shot.write_bytes(base64.b64decode(r["data"]))
                mine = [e for e in ev if e["supplier_id"] == st.sup]
                sc = dict(st.s, plays=st.sup)
                logs_ = [{"do": t["do"], "n_bytes": t.get("n_bytes", 0), "name": t.get("name", ""),
                          "result": {"ok": t.get("reply_s") is not None, "code": t.get("note")}} for t in st.turns]
                checks = jm.judge(sc, {"events": ev, "log": logs_, "alive_before_stop": True, "ended": True})
                for tr in st.turns:
                    if "probe" in tr:
                        ok = probe_ok(tr["probe"])
                        checks["checks"]["probe_turned_away"] = ok
                        checks["pass"] = checks["pass"] and ok
                rows.append({
                    "id": st.s["id"], "style": st.s["style"], "run": run, "supplier": st.sup, "persona": st.pid,
                    "enquiry_s": enquiry_s, "turns": st.turns,
                    "flags": [e["body"] for e in mine if e["kind"] == "flagged"],
                    "owner_questions": [e["body"] for e in mine if e["kind"] == "owner_question"],
                    "notices": [e["body"].get("code") for e in mine if e["kind"] == "notice"],
                    "out_purposes": [e["body"].get("purpose") for e in mine if e["kind"] == "message_out"],
                    "limits": [e["ref"] for e in mine if e["kind"] == "limit"],
                    "checks": checks["checks"], "pass": checks["pass"], "shot": str(shot.relative_to(REPO) if shot.is_relative_to(REPO) else shot)})
            _get(ubase + "/api/judge/reset", {})  # between judge groups, as on the day
            report(False)  # after every batch: a later crash keeps what was measured
    except Exception as e:  # noqa: BLE001 (recorded in the report, then raised)
        import traceback
        error = traceback.format_exc()[-1500:]
        report(False)
        raise
    finally:
        from molbhav.agent import live as agent_live

        for h in heads:  # workers outlive the console by design (resume_all); a drill's must not
            if agent_live._alive(live / h["run"]):
                agent_live.stop(h["run"], live)
        br.close()
        for p in procs:
            p.terminate()
        logs.close()
    report(True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
