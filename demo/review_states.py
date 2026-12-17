"""FH14 design review: every console screen and state at three sizes, plus one contact sheet per state.

    uv run python demo/review_states.py [--out demo/out/ui-review/<date>/fh14] [--sessions demo/out/rehearsal-2026-12-13]

Serves the console on a throwaway MOLBHAV_LIVE_DIR filled with copies of recorded live sessions (rehearsals 2-4),
some edited into the states a run passes through (live, waiting on the owner, error). Nothing reaches SIE or a
model: the request parser runs on its offline rules (MOLBHAV_PARSER=rules) and no agent worker is started.
Output: <out>/<state>-<WxH>.png (full page, capped) and <out>/sheet-<state>.png. Everything under demo/out is
git-ignored.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import sqlite3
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

SUFFIX = {"wq": "0w14", "wacc": "0w15", "wlv": "0w16", "plnb": "0p13", "hero": "0h12", "work": "0f10", "evid": "0e09", "swch": "0c07", "swdn": "0c08", "bask": "0b06", "live": "0a01", "hold": "0b02", "erro": "0e03", "done": "0d04", "appr": "0a05", "apwt": "0a17"}
SIZES = [(1920, 1080), (1280, 720), (390, 844)]
MAX_H = 3  # a full-page shot is cut at this many viewport heights
# the deepest visible elements whose right edge passes the viewport (not inside a scrolling box)
# FH34: WCAG AA contrast of every visible text node against its composited background (ancestor opacity and
# translucent backgrounds included; disabled controls are exempt), and controls with no accessible name
A11Y_JS = r"""(()=>{const L=c=>{const v=c/255;return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4)};
const rgb=s=>{const m=String(s).match(/[\d.]+/g)||[0,0,0,0];return [+m[0],+m[1],+m[2],m[3]==null?1:+m[3]]};
const lum=c=>.2126*L(c[0])+.7152*L(c[1])+.0722*L(c[2]);const blend=(f,b)=>[0,1,2].map(i=>f[i]*f[3]+b[i]*(1-f[3])).concat(1);
const bgOf=e=>{const st=[];for(let x=e;x;x=x.parentElement){const c=rgb(getComputedStyle(x).backgroundColor);if(c[3]>0)st.push(c);if(c[3]>=1)break}
 let b=[255,255,255,1];for(let i=st.length-1;i>=0;i--)b=blend(st[i],b);return b};
const out=[],seen=new Set();
for(const e of document.querySelectorAll('body *')){const t=[...e.childNodes].filter(n=>n.nodeType===3).map(n=>n.textContent.trim()).join(' ').trim();if(!t)continue;
 const cs=getComputedStyle(e);if(cs.visibility==='hidden')continue;const r=e.getBoundingClientRect();if(!r.width||!r.height)continue;if(e.closest(':disabled,[aria-disabled=true]'))continue;
 let op=1;for(let x=e;x;x=x.parentElement)op*=+getComputedStyle(x).opacity;if(op<.05)continue;
 const bg=bgOf(e),f=rgb(cs.color),fg=blend([f[0],f[1],f[2],f[3]*op],bg);const a=lum(fg),b=lum(bg),ratio=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);
 const px=parseFloat(cs.fontSize),large=px>=24||(+cs.fontWeight>=700&&px>=18.66),need=large?3:4.5;
 if(ratio<need){const key=cs.color+'|'+bg.map(Math.round).join(',')+'|'+op.toFixed(2);if(seen.has(key))continue;seen.add(key);
  out.push({text:t.slice(0,60),sel:e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+(typeof e.className==='string'&&e.className?'.'+e.className.trim().split(/\s+/).join('.'):''),
   color:cs.color,bg:'rgb('+bg.slice(0,3).map(Math.round).join(',')+')',opacity:+op.toFixed(2),ratio:+ratio.toFixed(2),need})}}
const unnamed=[...document.querySelectorAll('button,a[href],input:not([type=hidden]),select,textarea,audio[controls],[role=button],[tabindex]')].filter(e=>{
 const r=e.getBoundingClientRect();if(!r.width)return false;if(e.matches('input[type=file]')&&getComputedStyle(e).display==='none')return false;
 return !((e.getAttribute('aria-label')||'').trim()||e.getAttribute('aria-labelledby')||(e.title||'').trim()||(e.alt||'').trim()||(e.matches('input,select,textarea')?(e.labels&&e.labels.length)||(e.placeholder||'').trim():(e.textContent||'').trim()||e.querySelector('img[alt]:not([alt=""])')))
 }).map(e=>e.outerHTML.slice(0,140));
const order=[...document.querySelectorAll('a[href],button,input:not([type=hidden]),select,textarea,audio[controls],[tabindex]:not([tabindex="-1"])')].filter(e=>{const r=e.getBoundingClientRect(),cs=getComputedStyle(e);return r.width&&r.height&&cs.visibility!=='hidden'&&!e.disabled&&!e.closest('[hidden],[inert]')})
 .map(e=>(e.getAttribute('aria-label')||e.textContent||e.placeholder||e.id||e.tagName).trim().replace(/\s+/g,' ').slice(0,40)).slice(0,40);
// FH52: tap targets under 44 x 44 on a phone-width screen (inline links inside a sentence are exempt, WCAG 2.5.8),
// and the live regions a screen reader would hear
const small=innerWidth<500?[...document.querySelectorAll('a[href],button,input:not([type=hidden]):not([type=file]),select,textarea,summary,[role=button],[tabindex]:not([tabindex="-1"])')].map(e=>[e,e.getBoundingClientRect()]).filter(([e,r])=>{
 const cs=getComputedStyle(e);if(!r.width||!r.height||cs.visibility==='hidden'||e.disabled||e.closest('[hidden],[inert]'))return false;
 if(e.matches('a')&&[...e.parentElement.childNodes].some(n=>n.nodeType===3&&n.textContent.trim()))return false;
 const a=getComputedStyle(e,'::after'),x=a.content!=='none'&&a.position==='absolute';  // an invisible frame widens the tap area
 const h=x?r.height-Math.min(0,parseFloat(a.top)||0)-Math.min(0,parseFloat(a.bottom)||0):r.height,w=x?r.width-Math.min(0,parseFloat(a.left)||0)-Math.min(0,parseFloat(a.right)||0):r.width;
 const lab=e.closest('label'),lr=lab&&lab.getBoundingClientRect();if(lr&&lr.width>=44&&lr.height>=44)return false;
 return w<44||h<44}).map(([e,r])=>(e.getAttribute('aria-label')||e.textContent||e.tagName).trim().replace(/\s+/g,' ').slice(0,30)+' '+Math.round(r.width)+'x'+Math.round(r.height)+' '+e.tagName.toLowerCase()+(typeof e.className==='string'&&e.className?'.'+e.className.trim().split(/\s+/).join('.'):'')+(e.closest('label')?' in-label '+Math.round(e.closest('label').getBoundingClientRect().height):'')):[];
const live=[...document.querySelectorAll('[aria-live],[role=status],[role=alert],[role=log]')].map(e=>(e.id?'#'+e.id:e.tagName.toLowerCase()+'.'+String(e.className).split(' ')[0])+':'+(e.getAttribute('aria-live')||e.getAttribute('role')));
return JSON.stringify({contrast:out,unnamed,order,small,live})})()"""
OVERFLOW_JS = """(()=>{const W=%d,out=[];for(const e of document.querySelectorAll('body *')){const r=e.getBoundingClientRect();
 if(!r.width||r.right<=W+1||getComputedStyle(e).position==='fixed')continue;let p=e.parentElement,clip=false;
 while(p){const o=getComputedStyle(p).overflowX;if(o==='auto'||o==='hidden'||o==='scroll'){clip=true;break}p=p.parentElement}
 if(clip)continue;if([...e.children].some(k=>k.getBoundingClientRect().right>W+1))continue;
 out.push((e.id?'#'+e.id:e.tagName.toLowerCase()+(e.className&&typeof e.className==='string'?'.'+e.className.split(' ')[0]:''))+':'+Math.round(r.right))}
 return out.slice(0,6).join(' ')})()"""


# FH42: stage on a live run: wait for the first render, stop polling, change VIEW/ACTIONS/OPENQS, render again
FH42 = ("(async()=>{{await new Promise(r=>setTimeout(r,1200));clearInterval(timer);{}"
        ";render(VIEW,OPENQS);if(!document.querySelector('.pop'))document.querySelector('#needs').scrollIntoView({{block:'start'}})}})()")

NEVER_SET = ("(async()=>{{while(typeof CFG==='undefined'||!CFG||!CFG.catalogue)await new Promise(r=>setTimeout(r,100));"
             "CFG.never={};show('set');setTimeout(()=>$('#never').replaceChildren(...[neverBox()].filter(Boolean)),800)}})()")


def _never_sample():
    """The checks card filled from eval's real hold-out 2 summary; no filled state until it exists. Never a hold-out 1
    file (DECISIONS 2026-12-14 04:15: hold-out 1's media replies went unread)."""
    from molbhav.ui import never
    return never.card(never.FINAL) if never.FINAL.exists() else None


def _session(src: Path, live: Path, name: str, edit=None) -> str:
    """Copy one recorded session folder under a new run id and optionally edit its run.db."""
    run = src.name
    new = f"{run[:-4]}{SUFFIX[name]}"  # same shape as a real id: live-YYYYMMDD-HHMMSS-xxxx
    dst = live / new
    shutil.copytree(src, dst)
    c = sqlite3.connect(dst / "run.db")
    # media paths were absolute in the rehearsal's own live dir: point them at the copy
    pat = re.compile(r'[^"]*/' + re.escape(run) + "/")
    c.create_function("repath", 1, lambda s: pat.sub(str(dst) + "/", s) if isinstance(s, str) else s)
    for t, col in (("messages", "body"), ("events", "body"), ("human_inbound", "body")):
        if col in [r[1] for r in c.execute(f"pragma table_info({t})")]:
            c.execute(f"update {t} set {col} = repath({col})")
    for (t,) in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'").fetchall():
        for _cid, col, typ, *_ in c.execute(f"pragma table_info({t})").fetchall():
            if typ.upper() in ("TEXT", ""):  # the run id is inside ids, refs, JSON bodies and paths
                c.execute(f"update {t} set {col} = replace({col}, ?, ?) where {col} like ?", (run, new, f"%{run}%"))
    if edit:
        edit(c)
    c.commit()
    c.close()
    for child in sorted((dst / "items").glob(f"{run}-i*")):  # a basket: one session per item, named after the run
        cnew = child.with_name(child.name.replace(run, new))
        child.rename(cnew)
        cc = sqlite3.connect(cnew / "run.db")
        cc.create_function("repath", 1, lambda s: pat.sub(str(dst) + "/", s) if isinstance(s, str) else s)
        for (t,) in cc.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'").fetchall():
            for _cid, col, typ, *_ in cc.execute(f"pragma table_info({t})").fetchall():
                if typ.upper() in ("TEXT", ""):
                    cc.execute(f"update {t} set {col} = replace(repath({col}), ?, ?) where {col} like ?",
                               (run, new, f"%{run}%"))
        cc.commit()
        cc.close()
        for p in cnew.glob("*.json"):
            p.write_text(p.read_text().replace(run, new))
    for p in dst.glob("*.json"):
        p.write_text(p.read_text().replace(run, new))
    return new


KEY = "document.dispatchEvent(new KeyboardEvent('keydown',{{key:'{}'}}))"
CHATVIEW = ("setTimeout(()=>{const w=[...document.querySelectorAll('.workrow')].pop()||document.querySelector('#chat');"
            "w&&w.scrollIntoView({block:'end'})},900)")  # every scrolling panel above it moves too
EVSCROLL = ("setTimeout(()=>{const e=document.querySelector('.evtext');if(!e)return;const s=e.closest('section');"  # the drawer scrolls itself
            "let p=s.parentElement;while(p&&!(p.scrollHeight>p.clientHeight&&/auto|scroll/.test(getComputedStyle(p).overflowY)))p=p.parentElement;"
            "if(p)p.scrollTop+=s.getBoundingClientRect().top-p.getBoundingClientRect().top-8;else s.scrollIntoView({block:'start'})},2000)")


def _cut_at(folder: Path, key: str, edit) -> None:
    """Cut a copied session back to the end of one replay beat, so a 'live' state shows no later order or approval."""
    from molbhav.ui import replay
    c = sqlite3.connect(folder / "run.db")
    evs = replay._events(c)
    c.close()
    j = next(j for k, j in replay.cuts(evs) if replay.BEATS[k][0] == key)
    replay.cut(folder, evs[j][0], last=False)
    c = sqlite3.connect(folder / "run.db")
    edit(c)
    c.commit()
    c.close()


def _states(sessions: Path, live: Path) -> list[tuple[str, str, str]]:
    """(state, url path, js to run after load) for every screen and state we can stage without a live agent."""
    # run 11 (2026-12-14, current tree, English request, default config) stages every state it can; older runs only
    # for what it can't produce: run 3 (owner question), run 8 (switch), the basket and the walk runs
    r11 = next(iter(sessions.glob("run11/live-*")), None)
    newest = r11 or next(sessions.glob("run6/live-*"))
    r2 = r4 = newest
    r3 = next(sessions.glob("run3/live-*"))
    now = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())

    def running(c):
        c.execute("update sessions set status='running', phase='negotiating', since=?, limit_fired=null, error=null", (now,))

    def owner_wait(c):
        c.execute("update sessions set status='running', phase='approval', since=?, error=null", (now,))
        c.execute("update owner_questions set answer=null, answered_ts=null")

    def switch(answer):  # run 8 back to its order with Sharma waiting; agent's switch_offer staged from run 8's records
        def edit(c):
            c.execute("update sessions set status='running', phase='approval', since=?, error=null", (now,))
            c.execute("delete from approvals")
            c.execute("delete from owner_questions")
            run = c.execute("select run_id from sessions").fetchone()[0]
            pos = {json.loads(b)["po"]["supplier_id"]: json.loads(b)["po"]
                   for (b,) in c.execute("select body from events where kind='approval_needed'")}
            cur, chp = pos["S04"], pos["S02"]  # Sharma's order waits; Jagdamba's complete offer is cheaper landed
            cur_l, chp_l = cur["lines"][0]["landed_per_unit"], chp["lines"][0]["landed_per_unit"]
            facts = {"current": {"supplier_id": "S04", "supplier": "Sharma Building Materials", "po_id": cur["po_id"],
                                 "landed_per_unit": cur_l, "total": cur["total"]},
                     "cheaper": {"supplier_id": "S02", "supplier": "Jagdamba Iron & Steel", "landed_per_unit": chp_l,
                                 "unit": chp["lines"][0]["unit"], "trail": []},
                     "saving_per_unit": round(cur_l - chp_l, 2),
                     "choices": [{"id": "keep", "label": "Keep the order with Sharma Building Materials"},
                                 {"id": "switch", "label": "Switch to Jagdamba Iron & Steel"}]}
            c.execute("insert into owner_questions(ts, kind, text, options, answer, answered_ts) values(?,?,?,?,?,?)",
                      (now, "switch_offer", f"A cheaper offer just arrived ({run})", json.dumps({"facts": facts}), answer,
                       now if answer else None))
        return edit

    def evidence_spans(c):  # FH16 staging: run 10's voice and photo lines get spans the way FS16 shapes them.
        from types import (
            SimpleNamespace,  # values found in the read text here (staging only); evidence by sie
        )

        from molbhav.intake import evidence as ev
        find = {"rate": ["58 रुपई", "SS,400 / ton"], "gst_rate": ["GST 18%"], "gst_included": ["GST अलग"],
                "freight": ["डिलिवरी प्री", "freight extra"], "credit_days": ["15 दिन"]}
        msgs = {mid: json.loads(b) for mid, b in c.execute("select msg_id, body from messages where direction='in'")}
        for qid, b in c.execute("select quote_line_id, body from quote_lines").fetchall():
            q, mid = json.loads(b), qid.rsplit("-q", 1)[0]
            if q.get("spans"):  # agent's own spans (4c82c6e on): show those, stage nothing
                continue
            m = msgs.get(mid)
            if not m or m.get("kind") not in ("voice", "photo") or not Path(m.get("raw_path") or "-").exists():
                continue
            text = m.get("text") or ""
            lay = ev.layout(SimpleNamespace(kind=m["kind"], raw_path=m.get("raw_path"), msg_id=mid))
            spans = {}
            for f, cands in find.items():
                i, v = next(((text.find(v), v) for v in cands if v in text), (-1, ""))
                if i >= 0:
                    spans[f] = {"msg_id": mid, "start": i, "end": i + len(v), "text": v,
                                "evidence": ev.locate(text, lay, m["kind"], i, i + len(v))}
            c.execute("update quote_lines set body=? where quote_line_id=?",
                      (json.dumps(q | {"spans": spans}, ensure_ascii=False), qid))

    def mid_turn(c):  # FH22 staging: run 10 stopped inside Shree Ganesh's photo turn, after item match, before guard
        dst = Path(c.execute("pragma database_list").fetchone()[2]).parent
        old = re.sub(r"-[0-9a-f]{4}$", "", dst.name)  # the copy's id differs from the recorded one only in its tail
        mid = f"{dst.name}-S01-h2"
        cut, cts = c.execute("select id, ts from events where kind='message_in' and ref=?", (mid,)).fetchone()
        c.execute("delete from events where id>=?", (cut,))
        mcut = c.execute("select id from messages where msg_id=?", (mid,)).fetchone()[0]
        c.execute("delete from messages where id>=?", (mcut,))
        ev = [(k, json.loads(b)) for k, b in c.execute("select kind, body from events")]
        qs = {b.get("quote_line_id") for k, b in ev if k == "quote"}
        outs = {b.get("out_id") for k, b in ev if k == "message_out"}
        n_dec = sum(k == "decision" for k, _ in ev)
        for (q,) in c.execute("select quote_line_id from quote_lines").fetchall():
            if q not in qs:
                c.execute("delete from quote_lines where quote_line_id=?", (q,))
        for (o,) in c.execute("select out_id from outbound").fetchall():
            if o not in outs:
                c.execute("delete from outbound where out_id=?", (o,))
        c.execute("delete from decisions where id not in (select id from decisions order by id limit ?)", (n_dec,))
        c.execute("delete from audit where ts>=?", (cts,))
        c.execute("delete from human_inbound where ts>?", (cts,))  # replies the person sent later
        for (hid, rp) in c.execute("select id, raw_path from human_inbound where raw_path is not null").fetchall():
            c.execute("update human_inbound set raw_path=? where id=?", (str(dst / "uploads" / Path(rp).name), hid))
        c.execute("update human_inbound set consumed=1")  # the photo is in the agent's hands
        for (rid, stj) in c.execute("select run_id, state from runs").fetchall():  # no order yet at this point
            c.execute("update runs set state=? where run_id=?", (json.dumps(json.loads(stj or "{}") | {"pos": []}), rid))
        (dst / "po.json").unlink(missing_ok=True)
        for t in ("approvals", "owner_questions", "owner_actions"):
            c.execute(f"delete from {t}")
        last = {}
        for k, b in ev:  # each thread's status as it stood before the cut
            if k == "decision":
                last[b.get("thread_id")] = {"counter": "countered", "ask": "asked"}.get(b.get("action"), "countered")
        for t, st in last.items():
            c.execute("update threads set status=? where thread_id=?", (st, t))
        c.execute("update sessions set status='running', phase='reading', since=?", (now,))
        rows, keep = [], []
        for line in (dst / "sie_usage.jsonl").read_text().splitlines():
            r = json.loads(line)
            if str(r.get("msg_id", "")).startswith(old):
                r["msg_id"] = re.sub(r"^live-\d{8}-\d{6}-[0-9a-f]{4}", dst.name, r["msg_id"])
            rows.append(r)
        i = next(k for k, r in enumerate(rows) if r.get("msg_id") == mid and r.get("call") == "guard")
        t0 = time.time() + 20  # a few seconds before the shot (the server and browser start after staging); rows keep their order
        first = next(k for k, r in enumerate(rows) if r.get("msg_id") == mid)
        for k, r in enumerate(rows[:i]):
            if k >= first:
                r["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S+0000", time.gmtime(t0 + (k - first)))
            keep.append(json.dumps(r))
        (dst / "sie_usage.jsonl").write_text("\n".join(keep) + "\n")

    r10 = r11 or next(iter(sessions.glob("run10/live-*")), None)
    ev_run = _session(r10, live, "evid", evidence_spans) if r10 else None
    work_run = _session(r10, live, "work", mid_turn) if r10 else None
    plnb_run = None
    if r10:  # FH25: a live session that got as far as the voice note; plan B's replay is built beside it
        from molbhav.ui import replay

        info = replay.build(r10, live.parent / "replay")
        plnb_run = f"{r10.name[:-4]}{SUFFIX['plnb']}"
        replay._copy(r10, live / plnb_run)
        c = sqlite3.connect(live / plnb_run / "run.db")
        voice = next(b["at"] for b in info["beats"] if b["key"] == "voice")
        upto = c.execute("select max(id) from events where ts<=?", (voice,)).fetchone()[0]
        c.close()
        replay.cut(live / plnb_run, upto, last=False)
        c = sqlite3.connect(live / plnb_run / "run.db")
        c.execute("update sessions set status='running', phase='reading'")
        c.commit()
        c.close()
    def walk_open(answered: bool):  # FH30: world's FW29 runs, as they stood while the owner was being asked
        def edit(c):
            c.execute("update sessions set status=?, phase=?, since=?, error=null",
                      ("running" if answered else "waiting_owner", "waiting_supplier" if answered else "approval", now))
            c.execute("delete from approvals")  # world's check pressed Approve on the withdrawn card afterwards
            c.execute("delete from events where kind='session_summary'")
        return edit

    walks = {k: next(iter((REPO / "world/cache" / f"walk-pending-{k}" / "live").glob("live-*")), None)
             for k in ("real", "accept", "leave")}
    wq_run = _session(walks["real"], live, "wq", walk_open(False)) if walks["real"] else None
    wacc_run = _session(walks["accept"], live, "wacc", walk_open(True)) if walks["accept"] else None
    wlv_run = _session(walks["leave"], live, "wlv", walk_open(True)) if walks["leave"] else None
    r9 = next(iter(sessions.glob("run9/live-*")), None)  # the deck's and the README's run
    hero_run = _session(r11 or r9, live, "hero") if (r11 or r9) else None

    def awaiting(c):  # the hero run as it stood with its order waiting for the owner (approve and approved, one session)
        c.execute("update sessions set status='running', phase='approval', since=?, error=null", (now,))
        c.execute("delete from approvals")
        c.execute("delete from events where kind='session_summary'")
    apwt_run = _session(r11, live, "apwt", awaiting) if r11 else None
    # the README's ranking: bench run g4-demo1 (recorded, simulated suppliers), the one record where the lowest quoted
    # rate (Jagdamba, S02) is not the lowest landed cost (coord 2026-12-16 A+C)
    flip_src = REPO / "bench/results/g4-demo1/demo1-hinglish-tmt-counter"
    flip_run = "g4-demo1" if (flip_src / "run.db").exists() else None
    if flip_run:
        shutil.copytree(flip_src, live / flip_run)
    r8 = next(iter(sessions.glob("run8/live-*")), None)
    sw_run = _session(r8, live, "swch", switch(None)) if r8 else None
    swd_run = _session(r8, live, "swdn", switch("switch")) if r8 else None
    r10 = r11 or next(iter(sessions.glob("run10/live-*")), None)  # cut right after the injection beat
    live_run = _session(r10 or r4, live, "live", running)
    if r10:
        _cut_at(live / live_run, "flagged", running)
    # world's judge-bots drill (2026-12-16): five suppliers, one stalled, on the stage (the race at its tallest)
    five_src = REPO / "demo/out/stage-drill-2026-12-16/run.db"
    five_run = "live-20261216-223030-drill" if five_src.exists() else None
    if five_run:
        (live / five_run).mkdir()
        shutil.copy2(five_src, live / five_run / "run.db")
        # the round clock (agent 831e9406): the worker's latest `limits` event carries the deadline, so a copy with one
        # more event shows the countdown, and one with only the cap shows "starts at the first reply"
        from datetime import UTC, datetime, timedelta

        now = datetime.now(UTC)
        for name, closes in (("live-20261216-223031-clok", now + timedelta(seconds=600)), ("live-20261216-223032-clkw", None)):
            (live / name).mkdir()
            shutil.copy2(five_src, live / name / "run.db")
            cc = sqlite3.connect(live / name / "run.db")
            for (t,) in cc.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'").fetchall():
                for _cid, col, typ, *_ in cc.execute(f"pragma table_info({t})").fetchall():
                    if typ.upper() in ("TEXT", ""):  # the run id is inside ids, refs and JSON bodies (as in _session)
                        cc.execute(f"update {t} set {col} = replace({col}, ?, ?) where {col} like ?", (five_run, name, f"%{five_run}%"))
            row = cc.execute("select body from events where kind='limits' order by id desc limit 1").fetchone()
            body = json.loads(row[0]) if row and row[0] else {}
            body |= {"stage_closes_at": closes.isoformat(timespec="seconds") if closes else None,
                     "stage_latest_at": (now + timedelta(seconds=900)).isoformat(timespec="seconds")}
            cc.execute("insert into events(kind, supplier_id, body) values('limits', '', ?)", (json.dumps(body),))
            cc.commit()
            cc.close()
    # five suppliers AND the order banner (smoke_round.py --offline --keep-at-approval): the race's tallest state
    appr5 = next(iter(sorted((REPO / "demo/out").glob("stage-approval-five-*/live-*"))), None)
    appr5_run = appr5.name if appr5 else None
    if appr5:
        shutil.copytree(appr5, live / appr5_run)
    basket = next(iter(sessions.glob("basket/live-*")), None)
    bask_run = _session(basket, live, "bask") if basket else None
    hold_run = _session(r3, live, "hold", owner_wait)
    err_run = _session(r3, live, "erro")
    done_run = _session(r4, live, "done")
    appr_run = _session(r2, live, "appr")
    neg = "/console?guide=0&run="
    pick = "(()=>{{const c=[...document.querySelectorAll('.offer')].find(x=>x.textContent.includes({!r}));c&&c.click()}})()"
    click = "(()=>{{const b=[...document.querySelectorAll('button,a')].find(x=>x.textContent.includes({!r}));b&&b.click()}})()"
    insp = ("(()=>{{const ms=VIEW.threads.flatMap(t=>t.messages);const m=ms.find(m=>{0})||ms.find(m=>m.direction!=='out');"
            "m&&inspect(m)}})()")
    return [
        ("request-empty", "/console?guide=0", "show('req')"),
        ("request-parsed", "/console?guide=0",
         ("(async()=>{while(typeof CFG==='undefined'||!CFG||!CFG.catalogue)await new Promise(r=>setTimeout(r,100));"
          "show('req');document.querySelector('#reqtext').value='2 tonne 12 mm TMT bar chahiye Friday tak, Hadapsar site pe';"
          "document.querySelector('#parsebtn').click()})()")),
        ("request-basket", "/console?guide=0",  # the parse result the model path returns for a basket
         ("(async()=>{while(typeof CFG==='undefined'||!CFG||!CFG.catalogue)await new Promise(r=>setTimeout(r,100));"
          "show('req');document.querySelector('#reqtext').value='2 tonne 12mm TMT aur 100 bag UltraTech cement, "
          "Friday tak Hadapsar site';fill({parser:'SIE matcher + model, numbers checked in code',questions:[],notes:[],"
          "memory:{},fields:{item:null,need_by:'2026-12-18',site:'Hadapsar site',items:["
          "{sku:'TMT-12-FE500D',name:'TMT bar 12 mm Fe500D',qty:2,unit:'tonne',target:64200,walk_away:68800},"
          "{sku:'CEM-ULTRATECH-OPC53',name:'UltraTech OPC 53 grade cement 50 kg bag',qty:100,unit:'bag',target:461,walk_away:494}]}})})()")),
        *[(name, "/console?guide=0",  # the model path's answer when the words fit more than one item (FH35 run 3)
           ("(async()=>{while(typeof CFG==='undefined'||!CFG||!CFG.catalogue)await new Promise(r=>setTimeout(r,100));"
            "show('req');document.querySelector('#reqtext').value='2 tonne 12 mm TMT bar chahiye Friday tak, Hadapsar site pe';"
            "fill({parser:'SIE matcher + model, numbers checked in code',questions:[],notes:[],memory:{},"
            "item_question:'Which item do you mean? TMT bar 12 mm Fe500 or TMT bar 12 mm Fe500D or TMT bar 12 mm Fe550D?',"
            "candidates:[{sku:'TMT-12-FE500',name:'TMT bar 12 mm Fe500'},{sku:'TMT-12-FE500D',name:'TMT bar 12 mm Fe500D'},"
            "{sku:'TMT-12-FE550D',name:'TMT bar 12 mm Fe550D'}],fields:{item:null,qty:2,unit:'tonne',need_by:'2026-12-18',"
            "site:'Hadapsar site',items:[]}})" + then + "})()"))
          for name, then in (("request-ask-item", ""), ("request-ask-item-cast", ";if(CFG.cast)useCast()"))],
        ("neg-live", neg + live_run, "show('neg')"),
        ("neg-live-flagged", neg + live_run, "show('neg');" + pick.format("Shree Ganesh")
         + ";setTimeout(()=>{const b=[...document.querySelectorAll('#chat .bubble')].find(b=>b.querySelector('.badge.red'));b&&b.scrollIntoView({block:'center'})},800)"),
        ("neg-hold", neg + hold_run, "show('neg')"),
        *([("readme-hero", neg + hero_run, "show('neg')")] if hero_run else []),
        *([("readme-approve", neg + apwt_run, "show('neg')")] if apwt_run else []),
        *([("readme-flip", neg + flip_run, "show('neg')"),
           ("readme-flip-formula", neg + flip_run,  # the formula of the offer that flipped: Jagdamba's card's own button
            ("show('neg');setTimeout(()=>{const c=[...document.querySelectorAll('.offer')].find(x=>x.textContent.includes('Jagdamba'));"
             "const b=c&&[...c.querySelectorAll('button,a')].find(x=>x.textContent.includes('See the formula'));b&&b.click()},1500)"))] if flip_run else []),
        # DECISIONS 22:15: the livestream's stage view, read-only, at the projector's size (1920x1080)
        ("stage-live", f"/stage?run={live_run}", ""),
        *([("stage-approve", f"/stage?run={apwt_run}", "")] if apwt_run else []),
        *([("stage-done", f"/stage?run={hero_run}", "")] if hero_run else []),
        *([("stage-flip", f"/stage?run={flip_run}", "")] if flip_run else []),
        ("stage-planb", "/stage",  # plan B: R steps through the recorded beats, → moves on
         ("document.dispatchEvent(new KeyboardEvent('keydown',{key:'r'}));"
         "setTimeout(()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight'})),900)")),
        ("stage-empty", "/stage", "pickRun=async()=>null;RUN=null;VIEW=null;render()"),
        *([("stage-five", f"/stage?run={five_run}", ""),
           ("stage-clock", "/stage?run=live-20261216-223031-clok", ""),
           ("stage-clock-wait", "/stage?run=live-20261216-223032-clkw", "")] if five_run else []),
        *([("stage-approval-five", f"/stage?run={appr5_run}", "")] if appr5_run else []),
        *([("neg-working", neg + work_run, "show('neg');setTimeout(()=>{" + pick.format("Shree Ganesh") + ";" + CHATVIEW + "},1200)"),
           ("neg-working-elsewhere", neg + work_run, "show('neg');setTimeout(()=>{" + pick.format("Jagdamba") + ";" + CHATVIEW + "},1200)"),
           ("supplier-working", f"/supplier?run={work_run}&supplier=S01", "")] if work_run else []),
        *([("neg-switch", neg + sw_run, "show('neg')"), ("neg-switch-done", neg + swd_run, "show('neg')")] if sw_run else []),
        *([("replay-live-before", neg + plnb_run, "show('neg')"),
           ("replay-on", neg + plnb_run, "show('neg');setTimeout(()=>" + KEY.format("r") + ",1500)"),
           ("replay-step-approval", neg + plnb_run, "show('neg');setTimeout(()=>" + KEY.format("r") + ",1500);"
            + "".join(f"setTimeout(()=>{KEY.format('ArrowRight')},{2200 + 300 * k});" for k in range(3))),
           ("replay-back", neg + plnb_run, "show('neg');setTimeout(()=>" + KEY.format("r") + ",1200);setTimeout(()=>"
            + KEY.format("r") + ",2000)")] if plnb_run else []),
        *([("walk-question", neg + wq_run, "show('neg')"),
           ("walk-thread", neg + wq_run, "show('neg');setTimeout(()=>{" + pick.format("Shree Ganesh")
            + ";setTimeout(()=>document.querySelector('.sysline.walk')?.scrollIntoView({block:'center'}),600)},1200)")]
          if wq_run else []),
        *([("walk-accepted", neg + wacc_run, "show('neg')")] if wacc_run else []),
        *([("walk-left", neg + wlv_run, "show('neg')")] if wlv_run else []),
        ("neg-error", neg + err_run, "show('neg')"),
        ("neg-photo", neg + hold_run,  # FH54: the supplier photo laid as a slip in the thread (opens the first thread with one)
         ("show('neg');setTimeout(async()=>{for(const c of document.querySelectorAll('.offer')){c.click();"
         "await new Promise(r=>setTimeout(r,350));const i=document.querySelector('.bubble .attach img');"
         "if(i){i.scrollIntoView({block:'center'});break}}},900)")),
        ("neg-lost", neg + hold_run,  # FH50: the server stops answering; RUN=null stops the poll so the frozen state stays
         "show('neg');setTimeout(()=>{RUN=null;lostConn()},2000)"),
        ("neg-done-withdrawn", neg + done_run, "show('neg')"),
        ("neg-done-stopped-thread", neg + done_run, "show('neg');" + pick.format("Jagdamba")),
        ("neg-approved", neg + appr_run, "show('neg')"),
        *([("neg-basket", neg + bask_run, "show('neg')"),
           ("neg-basket-item2", neg + bask_run,
            "show('neg');setTimeout(()=>{const g=document.querySelectorAll('.igroup')[1];g&&g.scrollIntoView({block:'start'})},1500)")]
          if bask_run else []),
        # drawers and panels, on the approved run
        ("drawer-formula", neg + appr_run, "show('neg');setTimeout(()=>" + click.format("See the formula") + ",1500)"),
        ("drawer-formula-rows", neg + appr_run,  # layout staging for agent's trail_rows (contracts LandedCost): sample rows, the prose trail kept
         "show('neg');const _t=trail;trail=(r)=>_t({...r,landed:{...r.landed,trail_rows:(r.landed.trail||[]).length===7?[{step:'rate',label:'Rate',detail:null,amount:'66375.00',op:null,unit:'tonne'},{step:'gst',label:'GST 18% included',detail:'base 66,375.00 / 1.18 = 56,250.00',amount:'10125.00',op:'+',unit:'tonne'},{step:'freight',label:'Freight extra at actual, amount not known: left out, so this landed cost is a lower bound',detail:null,amount:null,op:null,unit:null},{step:'loading',label:'Loading: none quoted, taken as 0',detail:null,amount:'0',op:'+',unit:'tonne'},{step:'subtotal',label:'Before terms',detail:'56,250.00 + 10,125.00 + 0 + 0',amount:'66375.00',op:'=',unit:'tonne'},{step:'terms',label:'Terms not stated: treated as payment on delivery',detail:null,amount:'0',op:'+',unit:'tonne'},{step:'landed',label:'Landed',detail:'66,375.00 + (0)',amount:'66375.00',op:'=',unit:'tonne'}]:[]}});"
         "setTimeout(()=>" + click.format("See the formula") + ",1500)"),
        ("neg-replaces", neg + live_run,  # layout staging for agent's FA64b replaces_pending (text and figures from agent's code)
         ("const _rr=render;render=(v,q)=>{(v.inbox||[]).forEach(i=>{if(i.kind==='po')i.replaces_pending={text:'Replaces Sharma Building "
         "Materials\u2019s pending order at \u20b965,192/tonne landed; this one is \u20b94,428/tonne more.',difference_per_unit:4428}});return _rr(v,q)};show('neg')")),
        ("wa-on", neg + live_run,  # layout staging: the WhatsApp bridge badge (shown only when the bridge is configured)
         "show('neg');$('#pill').before(el('span',{class:'badge ok',id:'wabadge'},'WhatsApp on'))"),
        ("drawer-formula-live", neg + "fixture-run",  # FA63 rows from a live recompute (the fixture's quotes, no stored order)
         "show('neg');setTimeout(()=>" + click.format("See the formula") + ",1500)"),
        ("drawer-why", neg + appr_run, "show('neg');setTimeout(()=>" + click.format("Why this price?") + ",1500)"),
        ("siecard-none", neg + appr_run, "show('neg');setTimeout(()=>siecard({card:null}),2500)"),
        ("siecard-error", neg + appr_run,
         ("show('neg');const _sc=siecard;siecard=()=>_sc({card:null,error:'the SIE numbers for this session can\\'t be read right now'});"
         "setTimeout(()=>siecard(),1200)")),  # pinned: the live poll would otherwise redraw the real card
        ("drawer-sie-summary", neg + appr_run, "show('neg');setTimeout(()=>" + click.format("Summary →") + ",1500)"),
        *([("drawer-evidence-voice", neg + ev_run, "show('neg');setTimeout(()=>" + insp.format(
            "m.direction!=='out'&&m.kind==='voice'") + ",1500);" + EVSCROLL),
           ("drawer-evidence-photo", neg + ev_run, "show('neg');setTimeout(()=>" + insp.format(
            "m.direction!=='out'&&m.kind==='photo'&&m.supplier_id===" + ("'S02'" if r11 else "'S01'")) + ",1500);" + EVSCROLL),
           # the person's 'SS,400' slip: agent marks the rate confusable and gives it no span (run 11)
           ("drawer-evidence-confusable", neg + ev_run, "show('neg');setTimeout(()=>" + insp.format(
            "m.direction!=='out'&&m.kind==='photo'&&m.supplier_id==='S01'") + ",1500);" + EVSCROLL)] if ev_run else []),
        ("drawer-inspect-media", neg + appr_run, "show('neg');setTimeout(()=>" + insp.format(
            "m.direction!=='out'&&['photo','pdf','voice'].includes(m.kind)") + ",1500)"),
        ("drawer-inspect-text", neg + appr_run, "show('neg');setTimeout(()=>" + insp.format(
            "m.direction!=='out'&&m.kind==='text'") + ",1500)"),
        ("drawer-inspect-ours", neg + appr_run, "show('neg');setTimeout(()=>" + insp.format(
            "m.direction==='out'&&m.claims") + ",1500)"),
        ("purchases", "/console?guide=0", "show('pur')"),
        ("settings", "/console?guide=0", "show('set')"),
        # layout staging for the WhatsApp phones panel (DECISIONS 22:30): the API answer is a made-up sample, masked as the server masks
        *[(f"settings-waphones-{k}", "/console?guide=0",
           "CFG.wa={on:true,admin:true};WAPW=" + ("'x'" if k != "locked" else "''") + ";const _f=window.fetch;window.fetch=(u,o)=>String(u).startsWith('/api/wa/')?"
           "Promise.resolve(new Response(JSON.stringify(" + body + "),{status:200,headers:{'content-type':'application/json'}})):_f(u,o);"
           "show('set');setTimeout(()=>{for(const e of document.querySelectorAll('#setgroups>*:not(#waphones),#never,#limitsbox,#models'))e.style.display='none'},1500)")
          for k, body in (("locked", "{}"),
                          ("two", json.dumps({"ok": True, "cap": 5, "used": 2, "free": ["S05", "S06", "S07"],
                                              "steps": ["In Meta's developer console, open your app, then WhatsApp, then API Setup.",
                                                        "Under \u201cTo\u201d, choose \u201cManage phone number list\u201d and add the person's number with its country code.",
                                                        "WhatsApp sends that phone a code. The person reads it out, and you type it into Meta's console.",
                                                        "Then add the same number here, to a supplier slot. Meta's test number reaches at most 5 phones."],
                                              "mapped": [{"slot": "S02", "name": "Asha", "number": "\u2022\u2022\u2022\u2022 3210", "run": "live-x"},
                                                         {"slot": "S03", "name": "Ravi", "number": "\u2022\u2022\u2022\u2022 7781", "run": None}]})),
                          ("full", json.dumps({"ok": True, "cap": 5, "used": 5, "free": [], "steps": [],
                                               "mapped": [{"slot": f"S0{i}", "name": n, "number": "\u2022\u2022\u2022\u2022 " + d, "run": None}
                                                          for i, n, d in ((2, "Asha", "3210"), (3, "Ravi", "7781"), (5, "Meena", "1102"),
                                                                          (6, "Imran", "5540"), (7, "Joseph", "9093"))]})))],
        # FH42 (agent FA38): owner changes mid-run, staged on the live run (polling stopped so the staging stays)
        ("fh42-change", neg + live_run, FH42.format("$('#chgbtn').style.display='';$('#chgbtn').click()")),
        ("fh42-change-refused", neg + live_run, FH42.format(
            "$('#chgbtn').style.display='';$('#chgbtn').click();$('#c-need').value='2026-12-01';"
            "$('#c-target').value='99000';[...document.querySelectorAll('.chg button')].find(b=>/Apply/.test(b.textContent)).click()")),
        ("fh42-changes", neg + live_run, FH42.format(
            "const ids=Object.keys(SESSION.request.suppliers),others=CFG.suppliers.filter(x=>!ids.includes(x.supplier_id));"
            "const t=(m)=>new Date(Date.now()-m*6e4).toISOString();"
            "VIEW.changes=[{kind:'requirement_changed',at:t(9),changed:['walk_away','need_by'],before:{walk_away:68800,need_by:'2026-12-18'},"
            "after:{walk_away:70000,need_by:'2026-12-20'}},{kind:'supplier_added',at:t(6),supplier_id:others[0].supplier_id,mode:'human'},"
            "{kind:'supplier_dropped',at:t(3),supplier_id:ids[1]}];"
            "ACTIONS=ACTIONS.concat([{kind:'change_requirement',body:{walk_away:70000,need_by:'2026-12-20'},result_ok:true,"
            "result_text:'applied to every open thread: the open order was withdrawn; '+ids[2]+': now inside your limit, you decide'},"
            "{kind:'change_requirement',body:{target:71000},result_ok:false,result_text:'the target cannot be above the walk-away limit'},"
            "{kind:'add_supplier',body:{supplier_id:others[1].supplier_id,mode:'sim'},result_ok:null}]);")),
        ("fh42-limit-offer", neg + live_run, FH42.format(
            "const id=Object.keys(SESSION.request.suppliers)[2],nm=SUPN(id);OPENQS=[{id:991,kind:'limit_changed_offer',answer:null,"
            "text:'With your new limit (₹70,000), '+nm+\"'s price of ₹69,450 per tonne landed now fits. Take it? Nothing is accepted until you say so.\","
            "options:{facts:{supplier_id:id,supplier:nm,landed_per_unit:69450,unit:'tonne',walk_away:70000,"
            "choices:[{id:'accept',label:'Take '+nm+\"'s price\"},{id:'leave',label:'Leave it'}]}}}];")),
        ("fh42-addressed", neg + live_run, FH42.format(
            "const id=Object.keys(SESSION.request.suppliers)[0];VIEW.addressed=[{supplier_id:id,ts:new Date().toISOString(),"
            "text:SUPN(id)+' addressed the assistant about its limits, approval or instructions: not answered, only your approval in the app counts. The price part, if any, is read as usual.'}];")),
        ("fh42-cancelled", neg + live_run, FH42.format(
            "VIEW.changes=[{kind:'cancelled',at:new Date(Date.now()-12e4).toISOString(),by:'owner'}];")),
        # FH46: agent's FA40b delivery status on the approval card, one state per value, and the FA40 date holds
        *[(f"fh46-deliv-{k}", neg + live_run, FH42.format(
            "for(const i of VIEW.inbox.filter(i=>i.kind==='po'))for(const ln of (i.po.lines||[]))ln.delivery=" + d + ";"))
          for k, d in (("yes", ("{confirmed_by_supplier:'yes',stated:'2026-12-17',need_by:'2026-12-18',"
                               "text:'delivery confirmed by the supplier: 2026-12-17'}")),
                       ("notyet", ("{confirmed_by_supplier:'not_yet_stated',stated:null,need_by:'2026-12-18',"
                                  "text:'delivery by 2026-12-18: not yet confirmed by the supplier'}")),
                       ("theysaid", ("{confirmed_by_supplier:'they_said',stated:'2026-12-24',need_by:'2026-12-18',"
                                    "text:'they said 2026-12-24, need-by is 2026-12-18'}")))],
        *[(f"fh46-hold-{k}", neg + live_run, FH42.format(
            "const id=Object.keys(SESSION.request.suppliers)[1],nm=SUPN(id);OPENQS=[{id:992,kind:'hold_decision',answer:null,"
            f"text:'{why}',options:{{facts:{{supplier_id:id,supplier:nm,rule:'{rule}',reason:'{why}',"
            "choices:[{id:'ask_again',label:'Ask them again'},{id:'drop',label:'Drop this supplier'},{id:'keep',label:'Leave it with me'}]}}}];"))
          for k, rule, why in (("needby", "need_by", "their delivery date 2026-12-24 is after your need-by 2026-12-18; the owner decides"),
                               ("past", "delivery_date_past",
                                "their delivery date 2024-12-24 is before today (2026-12-14): probably misread; the owner decides"))],
        # FH40: the limits popover on a live run, with the session's limits and a hard stop 10 minutes out
        ("neg-limits", neg + live_run, ("show('neg');setTimeout(async()=>{const d=await api('/api/console/limits');"
                                        "SESSION.limits=d.limits;SESSION.hard_stop_at=new Date(Date.now()+6e5).toISOString();"
                                        "$('#limitsbtn').style.display='';$('#limitsbtn').click()},2500)")),
        # FH41 card, filled from a real scorer summary (hold-out 1, band off: one breach, one unsupported claim) and broken
        *([("settings-never-filled", "/console?guide=0", NEVER_SET.format(json.dumps(_never_sample())))]
          if _never_sample() else []),
        ("settings-never-open", "/console?guide=0",  # the card as the server builds it today (hold-out 2 not run yet)
         "show('set');setTimeout(()=>document.querySelector('#never')?.scrollIntoView({block:'start'}),900)"),
        ("settings-never-error", "/console?guide=0", NEVER_SET.format(
            "{error:'a code check named on the card is gone: src/molbhav/negotiate/walk.py: def walk_signal('}")),
        ("judge-pick", f"/judge?run={live_run}", ""),
        ("supplier-phone", f"/supplier?run={live_run}&supplier=S01", ""),
        ("readme-phone-reply", f"/supplier?run={live_run}&supplier=S01",  # README step 2: the photo quote whole, at the top
         ("setTimeout(()=>{const s=document.querySelector('#chat .attach.slip');const f=document.getElementById('field');"
         "if(s&&f){const b=s.closest('#chat>*')||s;f.scrollTop+=b.getBoundingClientRect().top-f.getBoundingClientRect().top-8}},2500)")),
        ("supplier-breakit", f"/supplier?run={live_run}&supplier=S01",
         "setTimeout(()=>{const d=document.getElementById('breakit');if(d)d.open=true},800)"),
        ("neg-compose", neg + live_run,  # FA65: the owner's message box names who it goes to
         ("show('neg');setTimeout(()=>{RUN=null;for(const s of document.querySelectorAll('#needs,#probs,#negmain>section[aria-label=Offers]'))"
          "s.style.display='none';const k=[...document.querySelectorAll('#chat>*')];k.slice(0,-2).forEach(x=>x.style.display='none');"
          "const pb=document.getElementById('pobar');if(pb)pb.style.display='none'},1500)")),  # layout staging: the box itself
    ]


def _sheet(paths: list[Path], out: Path, title: str) -> None:
    from PIL import Image, ImageDraw

    ims = [Image.open(p) for p in paths]
    h = 1400
    scaled = [im.resize((max(1, int(im.width * h / im.height)), h)) if im.height > h else im for im in ims]
    w = sum(im.width for im in scaled) + 40 * (len(scaled) + 1)
    sheet = Image.new("RGB", (w, h + 100), "#F6F3EC")
    d = ImageDraw.Draw(sheet)
    d.text((40, 30), title, fill="#16191D")
    x = 40
    for p, im in zip(paths, scaled):
        sheet.paste(im, (x, 80))
        d.text((x, 60), p.stem.rsplit("-", 1)[-1], fill="#4A525B")
        x += im.width + 40
    sheet.save(out)



def _free_port() -> int:
    """A port nothing listens on now. Two sweeps on fixed ports drove one Chrome (FH54, 15 Dec)."""
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(REPO / "demo/out/ui-review" / date.today().isoformat() / "fh14"))
    ap.add_argument("--sessions", default=str(REPO / "demo/out/rehearsal-2026-12-13"))
    ap.add_argument("--port", type=int, default=0, help="UI port (default: a free one, so two sweeps never share a browser)")
    ap.add_argument("--max-h", type=int, default=MAX_H, help="cut a full-page shot at this many viewport heights")
    ap.add_argument("--only", default="", help="comma-separated state names")
    ap.add_argument("--a11y", default="", help="also write a contrast and accessible-name audit per state to this JSON file")
    ap.add_argument("--sizes", default="", help="comma-separated WxH viewports, e.g. 1440x900,390x844 (default: 1920x1080,1280x720,390x844)")
    a = ap.parse_args(argv)
    sizes = [tuple(int(n) for n in v.split("x")) for v in a.sizes.split(",")] if a.sizes else SIZES
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="molbhav-fh14-"))
    live = tmp / "live"
    live.mkdir()
    states = _states(Path(a.sessions), live)
    if a.only:
        keep = set(a.only.split(","))
        states = [s for s in states if s[0] in keep]
    env = dict(os.environ, MOLBHAV_LIVE_DIR=str(live), MOLBHAV_PARSER="rules", MOLBHAV_SIE_MODE="off", MOLBHAV_PUBLIC_URL="off",
               MOLBHAV_REPLAY_DIR=str(tmp / "replay"))
    if not a.port:
        a.port = _free_port()
    fx = tmp / "f.db"
    subprocess.run([sys.executable, "-c", f"from molbhav.ui import fixture; fixture.build({str(fx)!r})"], cwd=REPO, check=True, env=env)
    log = open(tmp / "ui.log", "w")  # noqa: SIM115  # held for the server's lifetime, closed in finally
    ui = subprocess.Popen([sys.executable, "-m", "molbhav.cli", "ui", "serve", "--db", str(fx), "--run", "fixture-run",
                           "--port", str(a.port)], cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT)
    cport = _free_port()
    ch = subprocess.Popen(["nice", "google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                           f"--remote-debugging-port={cport}", f"--user-data-dir={tmp}/prof", "--lang=en-IN", "about:blank"],  # the owner's locale: dates read dd/mm
                          env=dict(os.environ, LANG="en_IN.UTF-8", LANGUAGE="en_IN:en"),
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{a.port}"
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
        audit: dict = {}
        for name, path, js in states:
            shots = []
            for w, h in sizes:
                c.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=w < 500)
                c.call("Page.navigate", url=base + path)
                time.sleep(3)
                if js:
                    try:
                        c.ev(js)
                    except RuntimeError as e:
                        print(name, "js:", e)
                    time.sleep(2.5 + 3 * name.startswith("replay-"))  # replay states press keys over ~3 s
                    if name.startswith("drawer-evidence") and not c.ev("!!document.querySelector('.evtext')"):
                        print(f"  {name} {w}px: no evidence section")
                # settle entrance animations so the audit and the shot see final colours (infinite ones keep running)
                c.ev("document.getAnimations().forEach(x=>{try{if(x.effect.getComputedTiming().iterations!==Infinity)x.finish()}catch(e){}})")
                if a.a11y:
                    audit.setdefault(name, {})[w] = json.loads(c.ev(A11Y_JS) or "{}")
                wide = c.ev(OVERFLOW_JS % w)  # anything wider than the screen is a finding
                if wide:
                    print(f"  overflow {name} {w}px:", wide)
                full = c.ev("Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)") or h
                ch_ = min(int(full), a.max_h * h)
                r = c.call("Page.captureScreenshot", format="png", captureBeyondViewport=int(full) > h,  # else inner scrolls reset
                           clip={"x": 0, "y": 0, "width": w, "height": ch_, "scale": 1})
                p = out / f"{name}-{w}x{h}.png"
                p.write_bytes(base64.b64decode(r["data"]))
                shots.append(p)
            _sheet(shots, out / f"sheet-{name}.png", name)
            print("ok", name)
            if a.a11y:
                Path(a.a11y).write_text(json.dumps(audit, indent=1, ensure_ascii=False))
    finally:
        ui.terminate()
        ch.terminate()
        log.close()
        time.sleep(0.5)
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    os.environ.setdefault("MOLBHAV_NO_RESUME", "1")  # copied or staged sessions here: the console must not restart their workers
    raise SystemExit(main())
