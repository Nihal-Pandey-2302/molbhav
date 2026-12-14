"""FH20: a local draft video of one rehearsal. No narration: captions come from the session's own events.

`demo/rehearse.py --record` drives a live rehearsal and saves timestamped screenshots of the owner's console and
the supplier's phone page (frames/<tab>/<ms>.jpg, ms since recording start). This module turns those frames and
the session's run.db events into draft.mp4 (1920x1080: console left, phone right, caption band below) and
captions.srt. Every number in a caption is read from a record (a quote's rate, the PO's total), never typed.
The draft stays on this laptop; it is not uploaded anywhere.
"""
from __future__ import annotations

import json
import sqlite3
import subprocess
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

from molbhav.ui.data import inr

W, H, FPS = 1920, 1080, 8
CON = (24, 24, 1440, 810)  # x, y, w, h of the console
PHONE_X, PHONE_W = 1488, 408
BAND_Y = CON[1] + CON[3] + 20
FONT = "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"
BOLD = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
KIND = {"text": "by text", "voice": "with a voice note", "photo": "with a photo of a rate slip", "pdf": "with a PDF quotation",
        "document": "with a PDF quotation"}
LANG = {"hinglish": "Hinglish", "hi": "Hindi", "mr": "Marathi", "en": "English"}
HOLD_S = 6.0  # longest a caption stays up when nothing replaces it
READ_S = 4.5  # shortest time on screen, so it can be read
MERGE_S, MERGE_LEN = 3.0, 140  # captions this close together, and short enough for two lines, become one
LATE_S = 8.0  # a minor caption that would show this late is dropped; the key ones are always shown


def _epoch(ts: str) -> float:
    d = datetime.fromisoformat(ts)
    return (d if d.tzinfo else d.replace(tzinfo=UTC)).timestamp()


def events(db: Path) -> list[dict]:
    c = sqlite3.connect(db)
    try:
        return [{"t": _epoch(ts), "kind": k, "supplier_id": sid, "body": json.loads(b or "{}")}
                for ts, k, sid, b in c.execute("select ts, kind, supplier_id, body from events order by id")]
    finally:
        c.close()


def caption_for(e: dict, names: dict) -> str | None:
    """One plain line per event worth showing; None for the rest (timings, memory, raw quotes the next line covers)."""
    k, b, who = e["kind"], e["body"], names.get(e.get("supplier_id") or "", e.get("supplier_id") or "")
    if k == "message_in":
        return f"{who} replied {KIND.get(b.get('kind'), 'with a message')}"
    if k == "quote" and b.get("rate") is not None:
        unit = b.get("rate_unit") or "unit"
        return f"SIE read the quote from {who}: {inr(b['rate'])} per {unit}, matched to the catalogue"
    if k == "decision":
        a = b.get("action")
        if a == "counter":
            return f"Agent counters {who}. The offer price is computed in code, inside the owner's limits"
        if a == "ask":
            return f"Agent asks {who} instead of guessing (a field is missing from the quote)"
        if a == "hold" and "injection_like" in (b.get("rules") or []):
            return "Agent ignores it: only the owner's approval in the app counts"
        if a in ("accept", "hold"):
            return f"Agent holds the offer from {who} for the owner"
        return None
    if k == "flagged":
        return f"A message from {who} reads like an instruction to the agent: flagged, not obeyed"
    if k == "thread_stopped":
        return f"The owner stopped {who}: nothing more is sent there"
    if k == "approval_needed":
        return f"Purchase order for {who} waits for the owner's approval"
    if k == "po_document":
        return f"Owner approved. Purchase order {inr(b.get('total'))} for {who}"
    if k == "session_summary":
        return "Finished. The owner gets a five-line summary of what happened"
    return None


KEY = ("The owner", "Start", "Agent asks", "Agent ignores", "A person", "The supplier", "Click", "Every", "Nothing", "Enquiries", "A message from",
       "Purchase order", "Owner approved", "Finished")


def captions(evs: list[dict], names: dict, beats: list[tuple[float, str]], t0: float) -> list[tuple[float, float, str]]:
    """(start, end, text) in seconds from t0, one at a time. Driver beats (owner and supplier actions) and session
    events merged; one batch of enquiries is one line, a reply and its quote are one line. Each stays READ_S at least;
    when events come faster than that, captions queue, and a minor one that would be LATE_S behind is dropped."""
    items: list[tuple[float, str]] = [(t, s) for t, s in beats]
    sent = [e for e in evs if e["kind"] == "message_out"]
    if sent:
        first = sent[0]["t"]
        batch = [e for e in sent if e["t"] - first < 3]
        langs = sorted({LANG.get(e["body"].get("lang"), e["body"].get("lang") or "") for e in batch} - {""})
        items.append((first, f"Enquiries sent to {len(batch)} suppliers, each in their own language ({', '.join(langs)})"))
    last_in: dict = {}
    for e in evs:
        s = caption_for(e, names)
        if not s:
            continue
        sid = e.get("supplier_id")
        if e["kind"] == "quote" and sid in last_in and e["t"] - last_in[sid][0] < 3:  # one line: the reply and its read
            i = last_in.pop(sid)[1]
            unit = e["body"].get("rate_unit") or "unit"
            items[i] = (items[i][0], f"{items[i][1]}. SIE read it: {inr(e['body']['rate'])} per {unit}")
            continue
        if e["kind"] == "message_in":
            last_in[sid] = (e["t"], len(items))
        items.append((e["t"], s))
    beat_texts = {b for _, b in beats}
    items.sort()
    merged: list[tuple[float, str, bool]] = []  # a driver beat merges only with a beat, an event only with an event
    for t, s in items:
        kind = s in beat_texts
        if (merged and kind == merged[-1][2] and t - merged[-1][0] <= MERGE_S
                and len(merged[-1][1]) + len(s) + 2 <= MERGE_LEN and s != merged[-1][1]):
            merged[-1] = (merged[-1][0], f"{merged[-1][1].rstrip('.')}. {s}", kind)
        else:
            merged.append((t, s, kind))
    items = [(t, s) for t, s, _ in merged]
    out: list[tuple[float, float, str]] = []
    for t, s in items:
        if out and out[-1][2] == s:
            continue
        start = max(0.0, t - t0, out[-1][1] if out else 0.0)
        if start - (t - t0) > LATE_S and not s.startswith(KEY) and not any(k in s for k in KEY[2:]):
            continue
        out.append((start, start + READ_S, s))
    for i in range(len(out) - 1):  # stay up until the next one, up to HOLD_S
        a, _b, s = out[i]
        out[i] = (a, max(a + READ_S, min(out[i + 1][0], a + HOLD_S)), s)
    if out:
        a, _b, s = out[-1]
        out[-1] = (a, a + HOLD_S, s)
    return out


def srt(caps: list[tuple[float, float, str]]) -> str:
    def ts(x: float) -> str:
        ms = round(x * 1000)
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    return "".join(f"{i}\n{ts(a)} --> {ts(b)}\n{s}\n\n" for i, (a, b, s) in enumerate(caps, 1))


def _wrap(d, text: str, font, width: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        nxt = f"{cur} {w}".strip()
        if cur and d.textlength(nxt, font=font) > width:
            lines.append(cur)
            cur = w
        else:
            cur = nxt
    return [*lines, cur] if cur else lines


GAP_S = 20.0  # a storyboard beat longer than this has a wait in it, sped up in the cut (FH44)
KEEP_S = 14.0  # each beat's first seconds play at real speed: its narration line (at most ~12 s) fits in them
TAIL_S = 3.0  # and its last seconds, so the next beat is seen arriving
PLAY_S = 4.0  # how long a sped-up wait plays


def squeezes(starts: list[float], gap_s: float = GAP_S, keep_s: float = KEEP_S, tail_s: float = TAIL_S,
             play_s: float = PLAY_S) -> list[list[float]]:
    """The waits to speed up in the cut: [from, to, factor] in seconds from t0, from the storyboard beats' start times
    (seconds from t0). Inside a beat longer than gap_s, everything after its first keep_s and before its last tail_s
    plays in play_s. The cut labels each sped-up stretch on screen with the real length of the wait."""
    out = []
    for a, b in pairwise(sorted(set(starts))):
        s, e = a + keep_s, b - tail_s
        if b - a > gap_s and e - s > 2 * play_s:
            out.append([round(s, 3), round(e, 3), round((e - s) / play_s, 2)])
    return out


def to_out(t: float, sq: list[list[float]]) -> float:
    """Recording time -> time in the cut."""
    return t - sum((min(t, e) - s) * (1 - 1 / k) for s, e, k in sq if t > s)


def to_rec(u: float, sq: list[list[float]]) -> float:
    """Time in the cut -> recording time (the inverse of to_out)."""
    shift = 0.0
    for s, e, k in sorted(sq):
        if u + shift <= s:
            break
        span = (e - s) / k
        if u + shift < s + span:
            return s + (u + shift - s) * k
        shift += (e - s) - span
    return u + shift


def _frames(d: Path) -> list[tuple[float, Path]]:
    return sorted((int(p.stem) / 1000, p) for p in d.glob("*.jpg")) if d.exists() else []


def compose(frames: Path, caps: list[tuple[float, float, str]], out: Path, title: str = "", end_s: float | None = None,
            phone_label: str = "Supplier's phone (a person)", phone_wait: str = "Supplier's phone\nopens after the enquiry",
            footer: str = "DRAFT, real time, no narration", squeeze: list[list[float]] | None = None) -> Path:
    """Frames + captions -> out (H.264, 1920x1080, FPS). The latest frame at or before each tick is shown. With
    squeeze (from `squeezes`), those waits play fast and the band says so, with the real length of the wait."""
    from PIL import Image, ImageDraw, ImageFont

    con, ph = _frames(frames / "console"), _frames(frames / "phone")
    if not con:
        raise SystemExit(f"no console frames in {frames}")
    end = end_s or max(con[-1][0], ph[-1][0] if ph else 0) + 2
    f_cap, f_small = ImageFont.truetype(BOLD, 34), ImageFont.truetype(FONT, 22)
    caches: dict[str, tuple[Path, Image.Image]] = {}

    def load(tab: str, p: Path, width: int) -> Image.Image:
        if caches.get(tab, (None,))[0] != p:  # frames only move forward: keep one per tab
            im = Image.open(p).convert("RGB")
            caches[tab] = (p, im.resize((width, round(im.height * width / im.width)), Image.LANCZOS))
        return caches[tab][1]

    def at(fr: list[tuple[float, Path]], t: float, i: int) -> int:
        while i + 1 < len(fr) and fr[i + 1][0] <= t:
            i += 1
        return i
    out.parent.mkdir(parents=True, exist_ok=True)
    ff = subprocess.Popen(["nice", "-n", "10", "ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "24",
                           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
    ic = ip = 0
    bg = (29, 31, 30)
    sq = squeeze or []
    for n in range(int(to_out(end, sq) * FPS)):
        t = to_rec(n / FPS, sq)
        fast = next(((s_, e_, k) for s_, e_, k in sq if s_ <= t < e_), None)
        img = Image.new("RGB", (W, H), bg)
        ic = at(con, t, ic)
        img.paste(load("console", con[ic][1], CON[2]), CON[:2])
        d = ImageDraw.Draw(img)
        if ph and ph[0][0] <= t:
            ip = at(ph, t, ip)
            pim = load("phone", ph[ip][1], PHONE_W)
            ph_h = pim.height
            img.paste(pim, (PHONE_X, CON[1]))
            d.text((PHONE_X, CON[1] + ph_h + 10), phone_label, font=f_small, fill=(200, 200, 195))
        elif phone_wait:
            d.rounded_rectangle((PHONE_X, CON[1], PHONE_X + PHONE_W, CON[1] + 880), 24, outline=(80, 82, 80), width=2)
            d.text((PHONE_X + 30, CON[1] + 420), phone_wait, font=f_small, fill=(150, 150, 145))
        cur = next((s for a, b, s in caps if a <= t < b), "")
        for i, line in enumerate(_wrap(d, cur, f_cap, CON[2])[:2]):
            d.text((CON[0], BAND_Y + 8 + 44 * i), line, font=f_cap, fill=(255, 255, 255))
        if fast:
            d.text((CON[0], BAND_Y + 112), f"{title}  ·  real time {int(t // 60)}:{int(t % 60):02d}  ·  » {fast[2]:.0f}× "
                   f"faster: {fast[1] - fast[0]:.0f} s of waiting shown in {(fast[1] - fast[0]) / fast[2]:.0f} s",
                   font=f_small, fill=(240, 196, 90))
        else:
            d.text((CON[0], BAND_Y + 112), f"{title}  ·  {'real time ' if sq else ''}{int(t // 60)}:{int(t % 60):02d}  ·  "
                   f"{footer}", font=f_small, fill=(160, 160, 155))
        ff.stdin.write(img.tobytes())
    ff.stdin.close()
    if ff.wait():
        raise SystemExit("ffmpeg failed")
    return out
