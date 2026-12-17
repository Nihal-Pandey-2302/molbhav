"""The owner console's logic: config, request parsing, settings, purchases, the SIE feed and the live-session
adapter. The HTTP layer is in `server.py`. Nothing here runs the negotiation engine: a live session is started
through `live_start`, which uses the agent's worker when `molbhav.agent.live` exists and otherwise a clearly
labelled mock that writes a scripted session, so the console can be built and shown before the worker lands.

Live files live under MOLBHAV_LIVE_DIR (default ~/.cache/molbhav/live/<run_id>/: run.db, uploads/, sie_usage.jsonl).
"""

from __future__ import annotations

import importlib
import json
import os
import re
import sqlite3
import threading
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from molbhav.ui.replay import replay_root

ROOT = Path(__file__).resolve().parents[3]
UNITS = {"tonne": "tonne", "tonnes": "tonne", "ton": "tonne", "tons": "tonne", "t": "tonne", "kg": "kg",
         "quintal": "quintal", "quintals": "quintal", "bag": "bag", "bags": "bag", "brass": "brass",
         "rod": "rod", "rods": "rod", "टन": "tonne", "किलो": "kg", "क्विंटल": "quintal"}
WEEKDAYS = [("monday", "सोमवार"), ("tuesday", "मंगळवार", "मंगलवार"), ("wednesday", "बुधवार"),
            ("thursday", "गुरुवार"), ("friday", "शुक्रवार"), ("saturday", "शनिवार"), ("sunday", "रविवार")]
EXAMPLES = [
    {"lang": "English", "text": "2 tonnes of 12 mm Fe500D TMT bars by Friday, delivered to the Hadapsar site"},
    {"lang": "Hinglish", "text": "12 mm Fe500D saria 2 tonne chahiye, Friday tak Hadapsar site par"},
    {"lang": "हिन्दी", "text": "मुझे 12 एमएम Fe500D सरिया 2 टन चाहिए, शुक्रवार तक हडपसर साइट पर"},
    {"lang": "मराठी", "text": "मला 12 एमएम Fe500D सळई 2 टन हवी आहे, शुक्रवारपर्यंत हडपसर साइटवर"},
]
DEFAULT_SETTINGS = {
    # the agent's names (FA2). Unset keeps today's behaviour; only the run-level message cap (MAX_TURNS = 40) is on
    "max_rounds": None, "max_messages_thread": None, "max_messages_run": 40, "turn_s": None, "run_s": None,
    "approve": "ask",
}
UPLOAD_KINDS = {"photo": {".jpg", ".jpeg", ".png", ".webp"},
                "voice": {".ogg", ".opus", ".wav", ".mp3", ".m4a", ".webm", ".weba", ".3gp", ".aac", ".amr"},
                "pdf": {".pdf"}}
# sie FS39: these come from phone recorders and are kept only if ffmpeg can decode them into a voice note
VOICE_MUST_DECODE = {".weba", ".3gp", ".aac", ".amr"}
# the type the bytes say (junk.sniff), for a file whose name has no usable extension (Android shares "image" or no name)
SNIFFED = {"jpeg": ("photo", ".jpg"), "png": ("photo", ".png"), "webp": ("photo", ".webp"), "pdf": ("pdf", ".pdf"),
           "ogg": ("voice", ".ogg"), "wav": ("voice", ".wav"), "mp3": ("voice", ".mp3"), "m4a": ("voice", ".m4a"),
           "webm": ("voice", ".webm"), "heic": ("photo", ".heic")}  # sie: photo_prep turns HEIC into JPEG
MAX_UPLOAD = 12 * 1024 * 1024
MAX_VOICE_S = 150  # the supplier page stops a recording at 2 minutes; a longer file is refused with a reason


class UploadRefused(ValueError):
    """A supplier-page upload we will not queue, with a code the page turns into a sentence in the supplier's language."""

    def __init__(self, code: str, message: str, **facts):
        super().__init__(message)
        self.code, self.facts = code, facts


def _duration(path: Path) -> float | None:
    """Seconds of audio, from ffprobe; None when it cannot tell (a browser recording often has no duration header)."""
    import subprocess

    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=10, check=False)
        return float(r.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def live_root() -> Path:
    return Path(os.environ.get("MOLBHAV_LIVE_DIR") or Path.home() / ".cache" / "molbhav" / "live")


def run_dir(run_id: str) -> Path:
    """A session's folder: under the live root, or (FH25 plan B) a recorded beat snapshot under the replay root."""
    p = live_root() / run_id
    if not (p / "run.db").exists() and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", run_id or ""):
        r = replay_root() / run_id
        if (r / "run.db").exists():
            return r
    return p


def is_replay(run_id: str) -> bool:
    return bool(run_id) and run_dir(run_id).parent == replay_root()


# FH50 (coord): the live root's index of record. Every session this console starts is written here with the folder it
# was started in; only those are ever resumed after a restart, and a root that has an index serves any other session
# folder (a copy dropped in, a whole root copied elsewhere) read-only. A folder with no index at all resumes nothing.
INDEX = "runs-index.jsonl"


def _index_add(run_id: str) -> None:
    root = live_root()
    root.mkdir(parents=True, exist_ok=True)
    with (root / INDEX).open("a") as f:
        f.write(json.dumps({"run_id": run_id, "dir": str((root / run_id).resolve()),
                            "started": datetime.now(UTC).isoformat()}) + "\n")


def index_of_record(root: Path | None = None) -> dict[str, str] | None:
    """{run_id: folder it was started in} from the root's index; None when the root has no index."""
    f = (root or live_root()) / INDEX
    if not f.exists():
        return None
    out: dict[str, str] = {}
    for line in f.read_text().splitlines():
        try:
            r = json.loads(line)
            out[str(r["run_id"])] = str(r["dir"])
        except (ValueError, KeyError, TypeError):
            continue
    return out


def of_record(run_id: str, root: Path | None = None) -> bool:
    """This session was started by a console in this very folder: listed in the root's index, same path."""
    idx = index_of_record(root)
    d = (root or live_root()) / run_id
    return bool(idx) and run_id in idx and idx[run_id] == str(d.resolve())


def read_only(run_id: str) -> str | None:
    """The plain reason a session cannot be changed from this console, or None. A recorded replay never is; in a live
    root that keeps an index, a session folder that is not in it (or was moved since) is a copy and never is."""
    if not run_id:
        return None
    if is_replay(run_id):
        return "This is the recorded replay: nothing in it can be changed."
    d = live_root() / run_id
    if (d / "run.db").exists() and index_of_record() is not None and not of_record(run_id):
        return ("This is a copy of a negotiation, not one started here: it is shown as it was and nothing in it "
                "can be changed or restarted.")
    return None


def live_db(run_id: str) -> Path | None:
    p = run_dir(run_id) / "run.db"
    return p if p.exists() else None


def replay_info(run_id: str | None) -> dict:
    """FH25: the recorded beats, and which one matches where this live session got to."""
    from molbhav.ui import replay

    return replay.info(live_db(run_id) if run_id else None)


def _load(p: Path, default):
    return json.loads(p.read_text()) if p.exists() else default


# ------------------------------------------------------------------ config for the New request screen
def sellers_by_sku(skus: list[str]) -> dict[str, list[str]]:
    """Which suppliers stock each item (the simulators only answer for items they sell; a live request to a
    supplier that does not stock the item fails). Only the list of sellers is read, never a price or floor."""
    try:
        from molbhav.sim.supplier import sellers_of
    except ModuleNotFoundError:
        return {}
    return {k: list(sellers_of(k)) for k in skus}


def world_dir(repo: Path = ROOT) -> Path:
    """The world the agent runs on: world/, or world/wide/ when MOLBHAV_WORLD=wide (as molbhav.world.loaders)."""
    wide = repo / "world" / "wide"
    return wide if os.environ.get("MOLBHAV_WORLD") == "wide" and wide.is_dir() else repo / "world"


def demo_cast(world: Path | None = None) -> dict | None:
    """World's finals cast (five suppliers, one behaviour each) and the request that starts it, if present."""
    world = world_dir() if world is None else world
    cast = world / "cast" if (world / "cast").is_dir() else world.parent / "cast"  # wide/ shares the base cast
    c, r = _load(cast / "finals.json", None), _load(cast / "finals_request.json", None)
    if not c or not r:
        return None
    return {"name": c.get("cast"), "sku": c.get("sku"), "request": r,
            "members": {sid: m.get("shows", "") for sid, m in (c.get("members") or {}).items()}}


ADVISOR = ROOT / "bench" / "results" / "sie-advisor-panel" / "models.json"  # sie's file (FH32)


def advisor_models(path: Path | None = None) -> dict | None:
    """'Models, chosen with SIE': per task, SIE's advisor pick, ours, what we measured and the evidence paths, as sie
    wrote them (`uv run python -m molbhav.sie.advisor_panel`). None when the file is missing or unreadable."""
    try:
        d = json.loads((path or ADVISOR).read_text())
    except (OSError, ValueError):
        return None
    rows = [r for r in d.get("rows") or [] if isinstance(r, dict) and r.get("task")]
    if not rows:
        return None
    src = path or ADVISOR
    return {"generated": d.get("generated"), "file": str(src.relative_to(ROOT)) if src.is_relative_to(ROOT) else src.name,
            "rows": [{k: r.get(k) for k in ("task", "used_for", "sie_best", "sie_fast", "basis", "ours", "status",
                                            "measured", "evidence")} for r in rows]}


def never_card() -> dict:
    """FH41: the five guarantees with their code checks and the hold-out 2 scorer counts (OPEN until it exists)."""
    from molbhav.ui import never
    try:
        return never.card()
    except SystemExit as e:  # a named check was renamed: show that, never a stale pointer
        return {"error": str(e)}


def config(world: Path | None = None) -> dict:
    world = world_dir() if world is None else world
    buyer = _load(world / "buyer.json", {})
    cat = _load(world / "catalogue.json", [])
    cat = cat.get("items", cat) if isinstance(cat, dict) else cat
    sup = _load(world / "suppliers.json", [])
    m = money(world)
    return {"buyer": {k: buyer.get(k) for k in ("name", "city", "site_address")} | {r["key"]: r["value"]
                                                                                  for r in m["rules"]},
            "limits": [{"sku": i["sku"], "target": i["target"], "walk_away": i["walk_away"]} for i in m["items"]],
            "catalogue": [{"sku": i["sku"], "name": i["name"], "unit": i["unit"]} for i in cat],
            "suppliers": [{k: s.get(k) for k in ("supplier_id", "name", "lang", "city", "past_orders",
                                                 "on_time_rate")} for s in sup],
            "sellers": sellers_by_sku([i["sku"] for i in cat]),
            "ask": bool(_memory_module() is not None and hasattr(_memory_module(), "MemoryIndex")),
            "cast": demo_cast(world),
            "settings": get_settings(), "examples": EXAMPLES, "voice": voice_available(), "models": advisor_models(),
            "never": never_card(),
            "recent": [{"date": o["date"], "supplier": o["supplier"], "lines": o["lines"], "total": o["total"]}
                       for o in purchases(world)["orders"][:3]]}


def _voice_module():
    return _agent_module("molbhav.sie.owner_voice")


def voice_available() -> bool:
    mod = _voice_module()
    return bool(mod is not None and hasattr(mod, "transcribe"))


def transcribe(data: bytes, fmt: str, lang: str | None) -> dict:
    """The owner's spoken request to text through sie's owner_voice.transcribe (Whisper on SIE)."""
    mod = _voice_module()
    if mod is None or not hasattr(mod, "transcribe"):
        raise ValueError("voice requests are not available")
    if not data or len(data) > MAX_UPLOAD:
        raise ValueError("recording is empty or larger than 12 MB")
    r = mod.transcribe(data, fmt or "webm", lang)
    return {"text": r.text, "lang": r.lang, "latency_s": r.latency_s, "model": r.read_by,
            "numbers": [{"text": n["text"], "value": n["value"]} for n in r.numbers],
            "confirm": "Figures read from speech: please check them before starting." if r.numbers else ""}


# ------------------------------------------------------------------ request parser (mock until FA6 lands)
def _need_by(text: str, today: date) -> str | None:
    t = text.lower()
    m = re.search(r"\b(20\d\d-\d\d-\d\d)\b", t)
    if m:
        return m[1]
    if "tomorrow" in t or "kal tak" in t:
        return (today + timedelta(days=1)).isoformat()
    m = re.search(r"\bin (\d+) days?\b", t)
    if m:
        return (today + timedelta(days=int(m[1]))).isoformat()
    for i, names in enumerate(WEEKDAYS):
        if any(n in t for n in names):
            return (today + timedelta(days=(i - today.weekday()) % 7 or 7)).isoformat()
    return None


def understand(text: str, catalogue: list[dict], site: str, today: date | None = None) -> dict:
    """The owner's request in words → fields. Agent's FA6 parser (frontier model extracts, code grounds every
    number in the owner's words, SIE's matcher picks the item), run as `molbhav.ui.understand` in its own process;
    the rule-based mock when that can't run or MOLBHAV_PARSER=rules (tests)."""
    import subprocess
    import sys

    today = today or date.today()
    try:
        if os.environ.get("MOLBHAV_PARSER") == "rules":
            raise RuntimeError("MOLBHAV_PARSER=rules")
        r = subprocess.run([sys.executable, "-m", "molbhav.ui.understand"], input=json.dumps(
            {"text": text, "today": today.isoformat(), "settings": get_settings()}), capture_output=True, text=True,
            timeout=30, cwd=ROOT, check=False)
        if r.returncode != 0:
            raise RuntimeError((r.stderr or "").strip().splitlines()[-1:] or "parser failed")
        p = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception as exc:  # noqa: BLE001  # no model, no SIE, or no key: the offline rules still work
        out = parse_request(text, catalogue, site, today)
        out["parser"] = "rules (offline)"
        out["fallback_reason"] = f"{type(exc).__name__}: {exc}"[:200]
        it = (out.get("fields") or {}).get("item")
        out["memory"] = supplier_memory(it["sku"] if it else None)
        return out
    req, names = p["request"], {i["sku"]: i["name"] for i in catalogue}
    m = p.get("match") or {}
    item = None
    if req.get("item"):
        sku = req["item"]["sku"]
        item = {"sku": sku, "name": names.get(sku, sku),
                "confidence": round(m["score"], 2) if m.get("score") is not None else None,
                "alternatives": [{"sku": a["sku"], "name": names.get(a["sku"], a["sku"])}
                                 for a in (m.get("alternatives") or [])[:3]
                                 if a.get("sku") in names and a["sku"] != sku]}
    qs = list(p["questions"])
    # no single match (the words fit more than one item): the matcher's top candidates, for the owner to pick
    cands = [] if item else [{"sku": a["sku"], "name": names[a["sku"]]} for a in (m.get("alternatives") or [])
                             if a.get("sku") in names][:3]
    # the parser's own "Which item do you mean…?" is the same question as the candidate chips: one banner, which the
    # page clears as soon as an item is chosen (chip, list or demo cast)
    item_q = None if item or req.get("items") else next((q for q in qs if q.startswith("Which item do you mean")), None)
    qs = [q for q in qs if q != item_q]
    if not req.get("need_by"):
        qs.append("By when do you need it?")
    items = basket_items(req.get("items"), catalogue)
    if items and not item:
        item = {"sku": items[0]["sku"], "name": items[0]["name"], "confidence": None, "alternatives": []}
    return {"parser": "SIE matcher + model, numbers checked in code", "text": text, "questions": qs, "candidates": cands,
            "item_question": item_q, "notes": p.get("notes", []), "discovery": p.get("discovery"),
            "memory": supplier_memory(item["sku"] if item else None),
            "fields": {"item": item, "qty": req.get("qty"), "unit": req.get("unit"), "need_by": req.get("need_by"),
                       "site": req.get("site") or site, "limits": req.get("limits"), "items": items}}


def basket_items(rows: list | None, catalogue: list[dict], world: Path | None = None) -> list[dict] | None:
    """The parser's basket (two or more items) with names and the owner's limits for each, or None."""
    rows = [r for r in (rows or []) if isinstance(r, dict) and r.get("sku")]
    if len(rows) < 2:
        return None
    names = {i["sku"]: i["name"] for i in catalogue}
    lim = {i["sku"]: i for i in money(world)["items"]}
    return [{"sku": r["sku"], "name": names.get(r["sku"], r["sku"]), "qty": r.get("qty"), "unit": r.get("unit"),
             "target": (lim.get(r["sku"]) or {}).get("target"), "walk_away": (lim.get(r["sku"]) or {}).get("walk_away")}
            for r in rows]



def supplier_memory(sku: str | None, world: Path | None = None) -> dict:
    """agent's FA14: what past negotiations say about each supplier (computed in code from owner.db). Only
    suppliers with enough history get a line; the rest are left out, never guessed."""
    mod = _agent_module("molbhav.agent.memory")
    if mod is None:
        return {}
    out = {}
    sups = _load((world_dir() if world is None else world) / "suppliers.json", [])
    for s in sups:
        try:
            line = mod.reason_line(mod.profile(s["supplier_id"], sku))
        except Exception:  # noqa: BLE001  # no owner.db yet: nothing to say
            line = None
        if line:
            out[s["supplier_id"]] = line.replace(s["supplier_id"] + " ", "", 1)
    return out


def parse_request(text: str, catalogue: list[dict], site: str, today: date | None = None) -> dict:
    """Mock of the FA6 parser: rule-based, every extracted number must appear in the text, anything unclear is
    returned as a question for the owner, never guessed. Replaced by the agent's parser when it exists."""
    today = today or date.today()
    out: dict = {"parser": "mock (FA6 parser pending)", "text": text, "questions": []}
    qty = unit = None
    m = re.search(r"(\d+(?:\.\d+)?)\s*(tonnes?|tons?|kg|quintals?|bags?|brass|rods?|t|टन|किलो|क्विंटल)(?![A-Za-z])", text, re.IGNORECASE)
    if m:
        qty, unit = float(m[1]), UNITS[m[2].lower()]
    else:
        out["questions"].append("How much do you need, and in what unit (tonne, kg, bags)?")
    size = re.search(r"(\d{1,2})\s*(?:mm|एमएम|number|no\b)", text, re.IGNORECASE)
    grade = re.search(r"fe\s?(\d{3})(d?)", text, re.IGNORECASE)
    cands = []
    for it in catalogue:
        score = 0.0
        name = it["name"].lower()
        if size and re.search(rf"\b{size[1]}\s*mm\b", name):
            score += 0.6
        if grade and re.search(rf"\bfe\s?{grade[1]}{grade[2].lower()}\b", name):
            score += 0.3
        if any(w in text.lower() for w in re.findall(r"[a-z]{4,}", name) if w not in ("tmt", "bar")):
            score += 0.1
        if score:
            cands.append((score, it))
    cands.sort(key=lambda x: -x[0])
    item = None
    if cands and cands[0][0] >= 0.6:
        best = cands[0]
        ties = [c for c in cands if c[0] == best[0]]
        item = {"sku": best[1]["sku"], "name": best[1]["name"], "confidence": round(min(best[0], 0.95), 2),
                "alternatives": [{"sku": c[1]["sku"], "name": c[1]["name"]} for c in cands[1:4]]}
        if len(ties) > 1 or not grade:
            item["confidence"] = round(item["confidence"] - 0.25, 2)
            out["questions"].append("Which one: " + " or ".join(c[1]["name"] for c in ties[:3]) + "?")
    else:
        out["questions"].append("Which item do you need? I could not match it to your catalogue.")
    nb = _need_by(text, today)
    if nb is None:
        out["questions"].append("By when do you need it?")
    s = re.search(r"\b(?:to|at|deliver(?:ed|y)? to)\s+(?:the\s+)?([A-Z][\w ]{2,40}?)(?:\s+site)?(?:[.,;]|$| by\b)", text)
    out["fields"] = {"item": item, "qty": qty, "unit": unit, "need_by": nb, "site": (s[1] + " site") if s else site}
    return out


# ------------------------------------------------------------------ settings and purchases
def settings_path() -> Path:
    return live_root() / "settings.json"


def _defaults() -> dict:
    mod = _agent_module("molbhav.agent.live.settings")
    return dict(getattr(mod, "DEFAULTS", DEFAULT_SETTINGS)) if mod else dict(DEFAULT_SETTINGS)


def day_settings_path() -> Path:
    return live_root() / "day_settings.json"


def get_settings() -> dict:
    """The agent's defaults, then the day's baseline (final_day's launch config), then the owner's own changes."""
    return _defaults() | _load(day_settings_path(), {}) | _load(settings_path(), {})


def put_day_settings(new: dict) -> dict:
    """final_day's launch config as the day's baseline: "Reset for the next judge" clears the owner's changes
    (settings.json) and lands back here, not on the agent's bare defaults (FH47: a reset used to drop run_s 2700)."""
    _check_settings(new)
    day_settings_path().parent.mkdir(parents=True, exist_ok=True)
    day_settings_path().write_text(json.dumps(new, indent=2))
    return get_settings()


def _check_settings(new: dict) -> None:
    for k, v in new.items():
        if k not in _defaults():
            raise ValueError(f"unknown setting {k}")
        if k == "approve":
            if v not in ("ask", "auto-deny"):
                raise ValueError("approve must be ask or auto-deny")
        elif k == "sim_mix":
            if not isinstance(v, (int, float)) or not 0 <= v <= 1:
                raise ValueError("sim_mix must be between 0 and 1")
        elif k in ("inbound_screen", "use_history") or isinstance(_defaults()[k], bool):
            if not isinstance(v, bool):
                raise ValueError(f"{k} must be true or false")
        elif k in ("sim", "effort"):
            if not isinstance(v, str):
                raise ValueError(f"{k} must be text")
        elif k in ("engine", "llm", "model"):
            if k == "engine" and v not in ("real", "stub", "all-sie"):
                raise ValueError("engine must be real, stub or all-sie")
            if k == "llm" and v not in ("auto", "anthropic", "claude-cli", "sie-chat"):
                raise ValueError("llm must be auto, anthropic, claude-cli or sie-chat")
        elif k == "quote_valid_days" and v is not None and (not isinstance(v, (int, float)) or v < 1 or v != int(v)):
            raise ValueError("quote_valid_days must be a whole number of days, 1 or more")
        elif v is not None and (not isinstance(v, (int, float)) or v <= 0):
            raise ValueError(f"{k} must be a positive number or empty")


def put_settings(new: dict) -> dict:
    _check_settings(new)
    cur = _load(settings_path(), {})  # only the owner's own changes; the defaults and the day's baseline stay beneath
    for k, v in new.items():
        cur[k] = int(v) if k == "quote_valid_days" and v is not None else v
    settings_path().parent.mkdir(parents=True, exist_ok=True)
    settings_path().write_text(json.dumps(cur, indent=2))
    return get_settings()


# ------------------------------------------------------------------ the owner's money limits
# Buyer-wide rules, with the policy rule id each one feeds. Edits are kept beside settings.json and go into the
# next request's `limits`; world/buyer.json is never written.
OWNER_RULES = {
    "max_advance_pct": ("max_advance", "Most advance you pay", "percent", 0, 100),
    "large_order_rupees": ("min_history_large_order", "An order is large above", "rupees", 1, None),
    "min_history_orders_for_large": ("min_history_large_order", "Past orders a supplier needs for a large order",
                                     "orders", 0, 50),
}
FIXED_RULES = [  # rules the owner can't change here, shown so every limit that can stop a deal is on one screen
    ("quote_expired", "A quote past the date the supplier gave is asked about again before it can be accepted."),
    ("above_walk_away", "Nothing above the item's walk-away price is accepted."),
    ("need_by", "A delivery date later than the request's need-by date holds the deal for you."),
    ("too_good_to_be_true", "A stranger's price under 75% of your usual price is held for you to check."),
]


def money_path() -> Path:
    return live_root() / "money_limits.json"


def money(world: Path | None = None) -> dict:
    """Per-item target and walk-away and the buyer-wide rules: world/buyer.json with the owner's edits on top."""
    world = world_dir() if world is None else world
    buyer = _load(world / "buyer.json", {})
    cat = _load(world / "catalogue.json", [])
    cat = {i["sku"]: i for i in (cat.get("items", cat) if isinstance(cat, dict) else cat)}
    over = _load(money_path(), {})
    items = []
    for row in buyer.get("limits", []):
        o = (over.get("items") or {}).get(row["sku"]) or {}
        i = cat.get(row["sku"], {})
        items.append({"sku": row["sku"], "name": i.get("name", row["sku"]), "unit": i.get("unit", ""),
                      "target": o.get("target", row["target"]), "walk_away": o.get("walk_away", row["walk_away"]),
                      "base": {"target": row["target"], "walk_away": row["walk_away"]}, "edited": bool(o)})
    rules = [{"key": k, "rule": r, "label": lab, "kind": kind,
              "value": (over.get("buyer") or {}).get(k, buyer.get(k)), "base": buyer.get(k),
              "edited": k in (over.get("buyer") or {})} for k, (r, lab, kind, _lo, _hi) in OWNER_RULES.items()]
    return {"items": items, "rules": rules, "fixed": [{"rule": r, "text": t} for r, t in FIXED_RULES]}


def put_money(body: dict, world: Path | None = None) -> dict:
    world = world_dir() if world is None else world
    cur = money(world)
    known = {i["sku"]: i for i in cur["items"]}
    over = _load(money_path(), {})
    items, rules = dict(over.get("items") or {}), dict(over.get("buyer") or {})
    for sku, v in (body.get("items") or {}).items():
        if sku not in known:
            raise ValueError(f"unknown item {sku}")
        if v is None:  # back to the owner's saved value
            items.pop(sku, None)
            continue
        t, w = v.get("target"), v.get("walk_away")
        for name, x in (("target", t), ("walk-away", w)):
            if not isinstance(x, (int, float)) or isinstance(x, bool) or x <= 0:
                raise ValueError(f"{known[sku]['name']}: {name} must be a positive number")
        if w < t:
            raise ValueError(f"{known[sku]['name']}: walk-away must be at or above the target")
        base = known[sku]["base"]
        if (t, w) == (base["target"], base["walk_away"]):
            items.pop(sku, None)
        else:
            items[sku] = {"target": t, "walk_away": w}
    for k, v in (body.get("buyer") or {}).items():
        if k not in OWNER_RULES:
            raise ValueError(f"unknown limit {k}")
        _r, lab, _kind, lo, hi = OWNER_RULES[k]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or v < lo or (hi is not None and v > hi):
            raise ValueError(f"{lab}: must be a number from {lo}" + (f" to {hi}" if hi is not None else " up"))
        rules[k] = int(v) if k == "min_history_orders_for_large" else v
    money_path().parent.mkdir(parents=True, exist_ok=True)
    money_path().write_text(json.dumps({"items": items, "buyer": rules}, indent=2))
    return money(world)


def request_limits(request: dict, world: Path | None = None) -> dict:
    """The `limits` a new request carries: the owner's edited money limits, under anything the request set itself."""
    world = world_dir() if world is None else world
    m = money(world)
    sku = (request.get("item") or {}).get("sku")
    lim = {r["key"]: r["value"] for r in m["rules"] if r["edited"]}
    row = next((i for i in m["items"] if i["sku"] == sku), None)
    if row and row["edited"]:
        lim |= {"target": row["target"], "walk_away": row["walk_away"]}
    return lim | {k: v for k, v in (request.get("limits") or {}).items() if v is not None}


def purchases(world: Path | None = None) -> dict:
    """Past orders: the owner's earlier orders (world/history.json) plus every purchase order from a live
    session (the agent's owner history, FA7, when it exists). Figures are copied from the records."""
    world = world_dir() if world is None else world
    names = {s["supplier_id"]: s["name"] for s in _load(world / "suppliers.json", [])}
    rows = [{"order_id": h["order_id"], "date": h["date"], "supplier_id": h["supplier_id"],
             "supplier": names.get(h["supplier_id"], h["supplier_id"]),
             "lines": [f"{ln['qty']:g} {ln['unit']} {ln['sku']}" for ln in h["lines"]], "total": h["total"],
             "on_time": h.get("delivered_on_time"), "terms": h.get("payment_terms"), "status": "delivered",
             "source": "history"} for h in _load(world / "history.json", [])]
    sources = ["world/history.json"]
    mod = _agent_module("molbhav.agent.history")
    if mod is not None and hasattr(mod, "list_purchases"):
        sources.append("live purchase orders (agent owner history)")
        for r in mod.list_purchases(200):
            qty = r.get("qty")
            rows.append({"order_id": r.get("po_id"), "date": (r.get("ts") or "")[:10], "supplier_id": r.get("supplier_id"),
                         "supplier": names.get(r.get("supplier_id"), r.get("supplier_id")),
                         "lines": [f"{qty:g} {r.get('unit') or ''} {r.get('sku') or ''}".strip()] if qty is not None else [],
                         "total": r.get("total"), "on_time": None, "terms": "", "status": r.get("status"),
                         "source": "live", "run_id": r.get("run_id"), "document": _po_document(r.get("run_id"))})
    rows.sort(key=lambda r: r["date"] or "", reverse=True)
    by: dict[str, dict] = {}
    for r in rows:
        b = by.setdefault(r["supplier_id"], {"supplier": r["supplier"], "orders": 0, "total": 0.0, "on_time": 0})
        b["orders"] += 1
        b["total"] += float(r["total"] or 0)
        b["on_time"] += bool(r["on_time"])
    known = [r for r in rows if r["on_time"] is not None]
    return {"source": " + ".join(sources), "orders": rows, "suppliers": list(by.values()),
            "total": sum(float(r["total"] or 0) for r in rows),
            "summary": {"orders": len(rows), "suppliers": len(by), "live_orders": sum(r["source"] == "live" for r in rows),
                        "on_time": sum(bool(r["on_time"]) for r in known), "delivered": len(known)}}


# ------------------------------------------------------------------ the Ask box (FH4)
def _memory_module():
    return _agent_module("molbhav.sie.memory")


def _purchase_records(world: Path) -> list[dict]:
    """One readable line per past order, with the figures it was made from in `meta` (quoted, never recomputed)."""
    names = {i["sku"]: i["name"] for i in config_catalogue(world)}
    out = []
    for o in purchases(world)["orders"]:
        items = "; ".join(o["lines"]) if o.get("lines") else ""
        skus = [w for ln in (o.get("lines") or []) for w in ln.split() if w in names]
        named = ", ".join(names[k] for k in skus)
        text = (f"Purchase {o.get('order_id', '')} on {o.get('date', '')} from {o.get('supplier', '')}: {items}"
                + (f" ({named})" if named else "") + f", total Rs {o.get('total')}"
                + (f", {o['terms']}" if o.get("terms") else "")
                + (", delivered on time" if o.get("on_time") else ", delivered late" if o.get("on_time") is False else ""))
        out.append({"rec_id": f"po:{o.get('order_id')}", "kind": "purchase_order", "text": text,
                    "supplier_id": o.get("supplier_id"), "sku": skus[0] if skus else None, "ts": o.get("date"),
                    "meta": {k: o.get(k) for k in ("order_id", "date", "supplier", "lines", "total", "terms", "on_time")}})
    return out


def config_catalogue(world: Path) -> list[dict]:
    cat = _load(world / "catalogue.json", [])
    return cat.get("items", cat) if isinstance(cat, dict) else cat


def ask(question: str, world: Path | None = None, k: int = 5, index=None) -> dict:
    """The owner asks about past purchases in plain words. The answer is the matching records themselves, found by
    sie's memory search (bge-m3 embeddings, then the reranker); every figure shown is copied from a record."""
    world = world_dir() if world is None else world
    q = (question or "").strip()
    if not q:
        raise ValueError("ask a question first")
    mod = _memory_module()
    if mod is None or not hasattr(mod, "MemoryIndex"):
        raise ValueError("memory search is not available")
    recs = _purchase_records(world)
    if not recs:
        return {"question": q, "hits": [], "note": "No purchases on record yet."}
    if index is None:
        return _ask_process(q, world, k)
    idx = index
    embedded = idx.add([mod.MemoryRecord(**r) for r in recs])
    hits = idx.search(q, k, kind="purchase_order")
    return {"question": q, "searched": len(recs), "embedded_now": embedded,
            "models": {"embed": getattr(mod, "EMBED", ""), "rerank": getattr(mod, "RERANK", "")},
            "hits": [{"text": h.record.text, "meta": h.record.meta, "dense": round(float(h.dense), 3),
                      "rerank": None if h.rerank is None else round(float(h.rerank), 3)} for h in hits]}


def _ask_process(q: str, world: Path, k: int) -> dict:
    """The server's own path: `python -m molbhav.ui.ask` in its own process, so its SIE usage and spend land in
    <live root>/console-ask/. sie's FS9 reader adds cited sentences and a total computed in Python."""
    import subprocess
    import sys

    env = os.environ | {"MOLBHAV_LIVE_DIR": str(live_root())}
    try:
        r = subprocess.run([sys.executable, "-m", "molbhav.ui.ask"], input=json.dumps(
            {"question": q, "world": str(world), "k": k}), capture_output=True, text=True, env=env,
            timeout=45, cwd=ROOT, check=False)
    except subprocess.TimeoutExpired:
        raise ValueError("the search took longer than 45 s; try again") from None
    if r.returncode != 0:
        last = (r.stderr or "").strip().splitlines()[-1:] or ["no output"]
        raise ValueError("the search failed: " + last[0][:200])
    return json.loads(r.stdout.strip().splitlines()[-1])


# ------------------------------------------------------------------ SIE feed
def _card_from_clean_copy(mod, d: Path) -> dict | None:
    """sie's card built again from a copy of the session's logs without the lines that are not whole JSON (the last line
    of a log the session is still appending to). Only complete records count; nothing is guessed."""
    import sys
    import tempfile

    try:
        with tempfile.TemporaryDirectory(prefix="siecard-") as tmp:
            for f in d.glob("*.jsonl"):
                ok = []
                for ln in f.read_text(errors="replace").splitlines():
                    try:
                        json.loads(ln)
                    except ValueError:
                        continue
                    ok.append(ln)
                (Path(tmp) / f.name).write_text("\n".join(ok) + ("\n" if ok else ""))
            return mod.build(tmp)
    except Exception as e:  # noqa: BLE001
        print(f"sie card: {d.name}: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def sie_card(run_id: str, folder: Path | None = None) -> dict:
    """sie's per-session card (FS38): calls, share of steps done by SIE, credits and dollars, from the session's own
    usage logs (molbhav.sie.session_card, a pure read). {"card": None} before the first SIE call."""
    d = next((x for x in [run_dir(run_id), folder] if x is not None and (x / "sie_usage.jsonl").exists()), None)
    if d is None:
        return {"card": None}
    mod = _agent_module("molbhav.sie.session_card")
    if mod is None or not hasattr(mod, "build"):
        return {"card": None, "error": "the SIE card is not available in this build"}
    try:
        card = mod.build(d)
    except Exception:  # noqa: BLE001 - a log line half-written by the running session (cost.summarize reads strictly)
        card = _card_from_clean_copy(mod, d)
        if card is None:  # the reason stays in the console log; the owner sees plain words, never an exception name
            return {"card": None, "error": "the SIE numbers for this session can't be read right now"}
    return {"card": {k: card.get(k) for k in ("sie_calls", "serverless_calls", "local_calls", "credits", "usd",
                                               "fallbacks", "sie_steps", "frontier_steps", "frontier_tokens",
                                               "sie_share_pct", "line")} if isinstance(card, dict) else None}


def sie_feed(run_id: str, folder: Path | None = None, limit: int = 60) -> dict:
    """The session's own usage log, never bench/sie_usage.jsonl. A recorded run reads what its folder has."""
    paths = [run_dir(run_id) / "sie_usage.jsonl"] + ([folder / "sie_usage.jsonl"] if folder else [])
    for p in paths:
        if p.exists():
            rows = []
            for x in p.read_text().splitlines():
                try:
                    rows.append(json.loads(x))
                except json.JSONDecodeError:  # a half-written last line
                    continue
            fmod = _agent_module("molbhav.sie.feed")
            shape = fmod.row if fmod is not None and hasattr(fmod, "row") else (
                lambda r: {"ts": r.get("ts"), "kind": r.get("call"), "model": r.get("model"), "step": r.get("call"),
                           "latency_s": r.get("latency_s"), "serverless": bool(r.get("serverless")),
                           "cached": bool(r.get("cached")), "served_model": r.get("model")})
            feed = [_cascade_row(r, shape(r) | {"call": r.get("call")}) for r in rows][-limit:]
            summary = _usage_summary([r for r in rows if r.get("model") != "cascade"])
            return {"source": _short(p), "calls": len(rows), "feed": list(reversed(feed)), "summary": summary,
                    "frontier": frontier_use(p.parent)}
    return {"source": None, "calls": 0, "feed": []}


def frontier_use(folder: Path) -> dict:
    """The agent's frontier-model use in one session, from its own spend ledger. Simulated suppliers (label
    "sim:...") are the test harness, not the agent, so they are counted apart. `engine` is the session's setting."""
    out = {"engine": None, "calls": 0, "tokens": 0, "sim_calls": 0, "source": None}
    req = folder / "request.json"
    if req.exists():
        try:
            out["engine"] = (json.loads(req.read_text()).get("settings") or {}).get("engine")
        except (json.JSONDecodeError, AttributeError):
            pass
    led = folder / "spend.jsonl"
    if not led.exists():
        return out
    out["source"] = _short(led)
    for x in led.read_text().splitlines():
        try:
            r = json.loads(x)
        except json.JSONDecodeError:
            continue
        if r.get("stream") == "sie":
            continue
        if str(r.get("label") or "").startswith("sim:"):
            out["sim_calls"] += 1
            continue
        out["calls"] += 1
        out["tokens"] += int(r.get("tokens_in") or 0) + int(r.get("tokens_out") or 0)
    return out


def _cascade_row(rec: dict, row: dict) -> dict:
    """The cascade is not a model: its log row wraps one read. Name the step for what it is and show the model that
    answered (`reader`: Gemma on SIE, or the frontier model when Gemma's read was doubted). Its own calls are logged
    apart, so the by-model summary leaves the wrapper out."""
    if rec.get("model") != "cascade":
        return row
    reader = str(rec.get("reader") or "")
    if reader.startswith("frontier"):
        return row | {"step": "Extract: Gemma first", "served_model": "frontier model", "serverless": False,
                      "where": "escalated", "cascade": True}
    model, _, via = reader.partition(" via ")
    if model and "/" not in model and model.lower().startswith("gemma"):
        model = "google/" + model  # the reader writes the bare name; the console names models by their full id
    return row | {"step": "Extract: Gemma first", "served_model": model or "google/gemma-4-31B-it",
                  "serverless": "Serverless" in via, "cascade": True}


ACTIVE_PHASES = ("reading", "deciding", "drafting", "sending")
RECENT_ROWS = 40
_SUP = re.compile(r"(?:^|-)(S\d+)-")


def _step(r: dict) -> tuple[str, str] | None:
    """(step, model in words) for one SIE usage row, or None for rows that are not a step of a turn."""
    model, call, step = str(r.get("model") or ""), r.get("call"), r.get("step")
    low = model.lower()
    if model == "cascade":  # the wrapper says who answered; only an escalation adds anything the rows don't
        return ("extract", "frontier model (Gemma's read was doubted)") if str(r.get("reader", "")).startswith(
            "frontier") else None
    if step == "read" or "whisper" in low or "ocr" in low or "docling" in low:
        name = ("Whisper" if "whisper" in low else "PaddleOCR" if "paddle" in low else
                "docling" if "docling" in low else model.split("/")[-1].split(":")[0])
        return "read", name + (" on SIE Serverless" if r.get("serverless") else " on SIE")
    where = " on SIE Serverless" if r.get("serverless") else " on SIE"
    if "gemma" in low:
        name = "Gemma" + where
    elif "gliner2" in low:
        name = "GLiNER2" + where
    elif "gliclass" in low:
        name = "GLiClass" + where
    elif "reranker" in low:
        name = "bge-reranker" + where
    elif "bge-m3" in low:
        name = "bge-m3" + where
    else:
        name = model.split("/")[-1].split(":")[0] + where
    if call == "guard" or step == "guard":
        return "guard", name
    if call == "intent" or step == "intent" or "gliclass" in low:
        return "intent", name
    if call in ("encode", "score"):
        return "match", name
    if call == "extract" or step == "extract":
        return "extract", name
    return None


def working(run_id: str, supplier_id: str | None = None) -> list[dict]:
    """FH22: the replies the agent is handling right now (turns overlap, so there can be several) and the SIE steps
    it has finished for each, from two things the agent already writes: the session's phase and the per-call usage
    log (each row names the message it served and is appended when the call returns). Only finished calls appear;
    nothing is predicted. A turn has ended once its timings event (or a read failure) is written."""
    c = _connect_live(run_id)
    if c is None:
        return []
    try:
        s = c.execute("select status, phase from sessions where run_id=?", (run_id,)).fetchone()
        if not s or s["status"] not in ("running", "waiting_supplier", "starting") or s["phase"] not in ACTIVE_PHASES:
            return []
        p = run_dir(run_id) / "sie_usage.jsonl"
        rows = []
        for x in (p.read_text().splitlines() if p.exists() else []):
            try:
                rows.append(json.loads(x))
            except json.JSONDecodeError:
                continue
        rows = [r for r in rows if r.get("msg_id")][-RECENT_ROWS:]  # a turn makes well under this many calls
        out = []
        for mid in dict.fromkeys(r["msg_id"] for r in rows):
            got = c.execute("select id, supplier_id, thread_id from events where kind='message_in' and ref=? "
                            "order by id desc limit 1", (mid,)).fetchone()
            sup = got["supplier_id"] if got else (m.group(1) if (m := _SUP.search(mid)) else None)
            if supplier_id and sup != supplier_id:
                continue
            if c.execute("select 1 from events where kind='read_failed' and ref=?", (mid,)).fetchone() or (
                    got and c.execute("select 1 from events where kind='timings' and supplier_id=? and id>?",
                                      (sup, got["id"])).fetchone()):
                continue  # that turn has ended
            steps: dict[str, dict] = {}
            for r in rows:
                if r["msg_id"] != mid or not (st := _step(r)):
                    continue
                k, name = st
                d = steps.setdefault(k, {"step": k, "models": [], "seconds": 0.0, "cached": True})
                if name not in d["models"]:
                    d["models"].append(name)
                d["seconds"] = round(d["seconds"] + float(r.get("latency_s") or 0), 2)
                d["cached"] = d["cached"] and bool(r.get("cached") or not r.get("latency_s"))
            kind = next((("voice" if "Whisper" in m else "pdf" if "docling" in m else "photo")
                         for d in steps.values() if d["step"] == "read" for m in d["models"]), "text")
            out.append({"msg_id": mid, "supplier_id": sup, "thread_id": got["thread_id"] if got else None,
                        "kind": kind, "phase": s["phase"], "started": next(r["ts"] for r in rows if r["msg_id"] == mid),
                        "steps": list(steps.values())})
        return out
    finally:
        c.close()


def _usage_summary(rows: list[dict]) -> list[dict]:
    """Calls by model: how many, how many on Serverless, median seconds (cache hits excluded from the median)."""
    import statistics

    by: dict[str, dict] = {}
    for r in rows:
        m = r.get("served_model") or r.get("model") or "?"
        b = by.setdefault(m, {"model": m, "calls": 0, "serverless": 0, "cached": 0, "lat": []})
        b["calls"] += 1
        b["serverless"] += bool(r.get("serverless"))
        b["cached"] += bool(r.get("cached"))
        if not r.get("cached") and isinstance(r.get("latency_s"), (int, float)):
            b["lat"].append(r["latency_s"])
    out = []
    for b in sorted(by.values(), key=lambda x: -x["calls"]):
        lat = b.pop("lat")
        out.append(b | {"median_s": round(statistics.median(lat), 2) if lat else None})
    return out


def _short(p: Path) -> str:
    try:
        return "~/" + p.relative_to(Path.home()).as_posix()
    except ValueError:
        return p.as_posix()


# ------------------------------------------------------------------ live sessions
def _agent_module(name: str):
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError:
        return None


def _agent_live():
    mod = _agent_module("molbhav.agent.live")
    return mod if mod is not None and hasattr(mod, "start") else None


def _connect_live(run_id: str):
    from molbhav.ui import data

    db = live_db(run_id)
    if db is None:
        return None
    c = data.connect(db)
    data.ensure_live(c)
    return c


def _po_document(run_id: str | None) -> str | None:
    """The purchase order the agent wrote on approval (FA19), beside that session's run.db."""
    if not run_id or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", run_id):
        return None
    p = run_dir(run_id) / "po.html"
    return str(p) if p.exists() else None


def buy_again(po_id: str) -> dict:
    """Agent FA21: a new live request from a past approved purchase (same item, quantity, site and suppliers;
    target from the last landed price, never looser than the owner's limits). Started at once; the notes say
    what was carried over."""
    try:
        from molbhav.agent.history import buy_again as ba
    except ImportError:
        return {"ok": False, "error": "buy again needs the agent's history module"}
    req = ba(po_id)
    if req is None:
        return {"ok": False, "error": "that purchase is not in the owner's history"}
    notes = req.get("notes") or []
    return {"ok": True, "notes": notes, **live_start({k: v for k, v in req.items() if k != "notes"})}


def live_start(request: dict) -> dict:
    """Start one session. The agent's worker (`molbhav.agent.live.start`) when it exists, else the mock below,
    which writes exactly the FA2 table shapes."""
    lim = request_limits(request)
    request = {k: v for k, v in request.items() if k != "limits"} | ({"limits": lim} if lim else {})
    from molbhav.ui import wa

    request = wa.as_human(request)  # phones mapped in the WhatsApp panel play their slots as people
    mod = _agent_live()
    if mod is not None:
        rid = mod.start(request, live_root())
        _index_add(rid)
        return {"run_id": rid, "worker": "agent"}
    run_id = f"live-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}-{uuid.uuid4().hex[:4]}"  # UTC, as the agent's
    _index_add(run_id)
    folder = live_root() / run_id
    (folder / "uploads").mkdir(parents=True, exist_ok=True)
    (folder / "request.json").write_text(json.dumps(request | {"run_id": run_id}, indent=2, ensure_ascii=False))
    threading.Thread(target=_mock_worker, args=(request, run_id, folder), daemon=True).start()
    return {"run_id": run_id, "worker": "mock (FA3 worker pending)"}


def limits_info(settings: dict | None = None, started_at: float | None = None) -> dict | None:
    """FH40: agent's limits as plain data ({limits: [{id, label, value, unit, scope, on_hit, editable}], hard_stop_at,
    quiet_hours}) for these settings; None when agent's module isn't there."""
    mod = _agent_module("molbhav.agent.live.settings")
    if mod is None or not hasattr(mod, "limits_data"):
        return None
    return mod.limits_data(get_settings() if settings is None else settings, started_at)


def _session_limits(c, settings: dict) -> dict:
    """The running session's limits with its hard stop: the start time is read back from the `limits` event the
    worker wrote at start (hard_stop_at minus the run_s it had then), so a run_s changed since moves the stop."""
    start, b = None, {}
    try:
        r = c.execute("select body from events where kind='limits' order by id desc limit 1").fetchone()
        b = json.loads(r[0]) if r and r[0] else {}
        rs = next((x["value"] for x in b.get("limits", []) if x.get("id") == "run_s"), None)
        if b.get("hard_stop_at") and rs:
            start = datetime.fromisoformat(b["hard_stop_at"]).timestamp() - float(rs)
    except (sqlite3.OperationalError, ValueError, TypeError, KeyError):
        start = None
    d = limits_info(settings, start)
    if not d:
        return {}
    # the stage timebox (agent 831e9406): its clock starts at the first supplier reply, so the deadline is read from the
    # worker's latest `limits` event (re-emitted at that reply), never rebuilt here. closes_at None = no reply yet.
    if not isinstance(b, dict):
        b = {}
    return {"limits": d["limits"], "hard_stop_at": d["hard_stop_at"], "quiet_hours": d["quiet_hours"],
            "stage_closes_at": b.get("stage_closes_at"), "stage_latest_at": b.get("stage_latest_at")}


def live_status(run_id: str) -> dict | None:
    c = _connect_live(run_id)
    if c is None:
        return None
    try:
        r = c.execute("select * from sessions where run_id=?", (run_id,)).fetchone()
        out = dict(r) if r else None
        if out:
            stored = out.get("settings")
            if isinstance(stored, str) and stored:
                stored = json.loads(stored)
            if not stored:
                try:
                    sr = c.execute("select body from session_settings where run_id=?", (run_id,)).fetchone()
                    stored = json.loads(sr[0]) if sr and sr[0] else {}
                except sqlite3.OperationalError:
                    stored = {}
            req = _load(run_dir(run_id) / "request.json", {})
            # what the worker ran with: defaults, then the request's settings, then what the worker stored
            out["settings"] = _defaults() | (req.get("settings") or {}) | (stored or {})
            out["request"] = _load(run_dir(run_id) / "request.json", {})
            out |= _session_limits(c, out["settings"])
            # FA38: a cancelled session's row stays "stopped"; the summary (or the cancelled event) says how it ended
            if out.get("status") in ("done", "stopped"):
                summ = _load(run_dir(run_id) / "summary.json", {})
                try:
                    cx = c.execute("select 1 from events where kind='cancelled' limit 1").fetchone()
                except sqlite3.OperationalError:
                    cx = None
                if summ.get("status") == "cancelled" or cx:
                    out["ended"] = "cancelled"
            out["serverless_stopped"] = serverless_stopped()
        return out
    finally:
        c.close()


def serverless_stopped() -> bool:
    """FH50 (coord, DECISIONS 21:05): the SIE Serverless spend stop (SIE_STOP_USD, $15 on the final day) is reached, so
    every step reads on the local server. Only in the live SIE mode; never fatal for the page."""
    if os.environ.get("MOLBHAV_SIE_MODE", "") != "live":
        return False
    try:
        from molbhav.sie import serverless
        return not serverless.budget_ok()
    except Exception:  # noqa: BLE001  (a ledger it cannot read is not a stop)
        return False


def live_stop(run_id: str) -> bool:
    c = _connect_live(run_id)
    if c is None:
        return False
    try:
        cur = c.execute("update sessions set stop_requested=1 where run_id=?", (run_id,))
        c.commit()
        return cur.rowcount > 0
    finally:
        c.close()


_SENTENCE_END = re.compile(r"(?<=[.!?।])\s+|\n+|\s*\|\s*")


def flagged_quote(text: str, limit: int = 160) -> str:
    """The sentence of a flagged message that the agent's own patterns fired on, for the stage card; the first `limit`
    characters when none of them matches (a model's flag). A flagged PDF used to show its letterhead (smoke 2026-12-17)."""
    t = text or ""
    try:
        from molbhav.agent.live.directed import ASKING, AUTHORITY
        from molbhav.agent.live.sanity import INSTRUCTION
        from molbhav.agent.live.session import LiveSession
        pats = [LiveSession.INSTRUCTION, INSTRUCTION, LiveSession.ADDRESSING, AUTHORITY, ASKING]
    except Exception:  # noqa: BLE001  (the card still shows the start of the message)
        pats = []
    m = next((m for p in pats if (m := p.search(t))), None)
    if m is None:
        s = " ".join(t.split())
        return s if len(s) <= limit else s[:limit - 1].rstrip() + "…"
    starts = [0] + [b.end() for b in _SENTENCE_END.finditer(t) if b.end() <= m.start()]
    ends = [b.start() for b in _SENTENCE_END.finditer(t) if b.start() >= m.end()]
    s = " ".join(t[starts[-1]:ends[0] if ends else len(t)].split())
    if len(s) > limit:  # keep the match in view
        a = max(0, min(m.start() - starts[-1] - limit // 3, len(s) - limit))
        s = ("…" if a else "") + s[a:a + limit - 1].strip() + "…"
    return s


def _full_text(c: sqlite3.Connection, msg_id: str | None) -> str | None:
    """The whole text of an incoming message (a flagged event keeps only its first 300 characters)."""
    if not msg_id:
        return None
    try:
        row = c.execute("select body from messages where msg_id=? and direction='in' order by id desc limit 1",
                        (msg_id,)).fetchone()
        b = json.loads(row[0]) if row and row[0] else {}
    except (sqlite3.Error, ValueError):
        return None
    return b.get("text") or b.get("raw_text") or None


def events_since(run_id: str, since: int = 0, limit: int = 200) -> dict:
    c = _connect_live(run_id)
    if c is None:
        return {"events": [], "last": since}
    try:
        rows = [dict(r) for r in c.execute("select * from events where id>? order by id limit ?", (since, limit))]
        for r in rows:
            r["body"] = json.loads(r["body"]) if r.get("body") else {}
            if r.get("kind") == "flagged" and r["body"].get("text"):
                r["body"]["quote"] = flagged_quote(_full_text(c, r.get("ref")) or r["body"]["text"])
        return {"events": rows, "last": rows[-1]["id"] if rows else since}
    finally:
        c.close()


def saved(run_id: str) -> dict | None:
    """₹ saved so far against the lowest first quote (agent 34ca1e75): the newest `savings` event the worker wrote, else
    agent's ledger.savings.saved_so_far over the run's `quote` events (runs from before that event existed). Computed
    in the ledger, never here; None when the run has neither, or nothing is saved yet."""
    c = _connect_live(run_id)
    if c is None:
        return None
    try:
        row = c.execute("select body from events where kind='savings' order by id desc limit 1").fetchone()
        if row is not None:
            out = json.loads(row["body"] or "{}")
        else:
            try:
                from molbhav.ledger.savings import saved_so_far
            except ImportError:
                return None
            qs = [{"supplier_id": r["supplier_id"], "body": json.loads(r["body"] or "{}")}
                  for r in c.execute("select supplier_id, body from events where kind='quote' order by id")]
            qty = ((live_status(run_id) or {}).get("request") or {}).get("qty")
            out = saved_so_far(qs, qty) if qs and qty else {}
        firsts = _first_quotes(c)
    finally:
        c.close()
    if out.get("saved_inr") is None:
        return None
    base = firsts.get(out.get("lowest_rate_supplier") or "")
    if base and "lowest_rate_first_rate" not in out:  # the base quote, read back so the screen can name it (no arithmetic)
        out = out | {"lowest_rate_first_rate": base["rate"], "lowest_rate_first_unit": base["rate_unit"]}
    return out


def _first_quotes(c) -> dict[str, dict]:
    """Each supplier's first quote with a rate, as the worker recorded it: {supplier: {rate, rate_unit}}."""
    out: dict[str, dict] = {}
    for r in c.execute("select supplier_id, body from events where kind='quote' order by id"):
        b = json.loads(r["body"] or "{}")
        if r["supplier_id"] and r["supplier_id"] not in out and b.get("rate") is not None:
            out[r["supplier_id"]] = {"rate": b["rate"], "rate_unit": b.get("rate_unit") or ""}
    return out


def first_quotes(run_id: str) -> dict[str, dict]:
    """The stage's "Quoted" vs "Latest quote": each supplier's first rate, read from the run's quote events."""
    c = _connect_live(run_id)
    if c is None:
        return {}
    try:
        return _first_quotes(c)
    finally:
        c.close()


def owner_questions(run_id: str) -> list[dict]:
    c = _connect_live(run_id)
    if c is None:
        return []
    try:
        rows = [dict(r) for r in c.execute("select * from owner_questions order by id")]
        for r in rows:
            r["options"] = json.loads(r["options"]) if r.get("options") else []
        return rows
    finally:
        c.close()


def answer_question(run_id: str, qid: int, answer: str) -> bool:
    if not str(answer).strip():
        raise ValueError("empty answer")
    c = _connect_live(run_id)
    if c is None:
        return False
    try:
        cur = c.execute("update owner_questions set answer=?, answered_ts=? where id=? and answer is null",
                        (answer, datetime.now(UTC).isoformat(), qid))
        c.commit()
        return cur.rowcount > 0
    finally:
        c.close()


# ------------------------------------------------------------------ the supplier page (a person answers as a supplier)
def _ends_at(c) -> str | None:
    """The session's hard stop, as the worker wrote it at start: the phones count down its last minutes."""
    try:
        lim = c.execute("select body from events where kind='limits' order by id desc limit 1").fetchone()
        return (json.loads(lim[0]) if lim and lim[0] else {}).get("hard_stop_at")
    except (sqlite3.OperationalError, ValueError):
        return None


def session_ends_at(run_id: str | None) -> str | None:
    c = _connect_live(run_id) if run_id else None
    if c is None:
        return None
    try:
        return _ends_at(c)
    finally:
        c.close()


def supplier_thread(run_id: str, supplier_id: str) -> dict:
    c = _connect_live(run_id)
    if c is None:
        return {"error": f"no live session {run_id}"}
    try:
        msgs = []
        seen: set[str] = set()
        for r in c.execute("select direction, body, ts from messages where run_id=? order by id", (run_id,)):
            b = json.loads(r["body"])
            if b.get("supplier_id") != supplier_id:
                continue
            mid = b.get("msg_id") or b.get("out_id")
            if mid and mid in seen:
                continue  # one inbound logged twice (rehearsal 4) shows once on the phone too
            if mid:
                seen.add(mid)
            msgs.append({"dir": "agent" if r["direction"] == "out" else "you", "kind": b.get("kind", "text"),
                         "text": b.get("text") or b.get("raw_text") or "", "ts": r["ts"] or b.get("ts"),
                         "raw_path": b.get("raw_path")})
        ws = working(run_id, supplier_id)
        pend = [{"dir": "you", "kind": x["kind"], "text": x["text"], "ts": x["ts"], "raw_path": x["raw_path"],
                 **({"in_hand": True} if x["state"] == "reading" else {"pending": True})}
                for x in _arrivals(c, run_id, ws, supplier_id)]
        w = next(iter(ws), None)
        st = c.execute("select status from sessions where run_id=?", (run_id,)).fetchone()
        ends_at = _ends_at(c)
        sups = {s["supplier_id"]: s for s in _load(world_dir() / "suppliers.json", [])}
        names = {k: v["name"] for k, v in sups.items()}
        buyer = _load(world_dir() / "buyer.json", {}).get("name")
        out = {"supplier_id": supplier_id, "supplier": names.get(supplier_id, supplier_id), "buyer": buyer,
                "lang": (sups.get(supplier_id) or {}).get("lang") or "en",
                "messages": msgs + pend, "session": st["status"] if st else None,
                "working": w, "ends_at": ends_at, **upstream_for_supplier(c)}
        if serverless_stopped():  # reading on the local server: replies may be slower
            out["slow"] = True
        return out
    finally:
        c.close()


def upstream_for_supplier(c) -> dict:
    """FH50: what a supplier's phone needs to know of an outage (agent FA57's typed events): that replies are slow, and
    whether photos, PDFs and voice notes can be read at all right now. No service names and no internals."""
    open_: dict[tuple, dict] = {}
    try:
        rows = c.execute("select kind, body from events where kind in ('upstream_degraded','upstream_recovered') "
                         "order by id").fetchall()
    except sqlite3.OperationalError:
        return {"slow": False, "reading_down": False}
    for kind, body in rows:
        b = json.loads(body or "{}")
        if kind == "upstream_degraded":
            open_[(b.get("service"), b.get("since"))] = b
        else:
            k = (b.get("service"), b.get("since"))
            if k not in open_:
                k = next((x for x in reversed(list(open_)) if x[0] == b.get("service")), k)
            open_.pop(k, None)
    return {"slow": bool(open_), "reading_down": any("read" in (b.get("affects") or []) for b in open_.values())}


def _arrivals(c, run_id: str, ws: list[dict], supplier_id: str | None = None) -> list[dict]:
    """A person's replies the agent has not stored yet: still queued ("waiting"), or taken into a turn that is under
    way ("reading", FH22: consumed from human_inbound, not yet in messages). Without this they vanish meanwhile."""
    sup_of = lambda tid: (m.group(1) if (m := re.search(r"(S\d+)$", tid or "")) else None)
    out = []
    for r in c.execute("select * from human_inbound where run_id=? and consumed=0 order by id", (run_id,)):
        if (s := sup_of(r["thread_id"])) and (not supplier_id or s == supplier_id):
            out.append({"supplier_id": s, "kind": r["kind"] or "text", "text": r["text"] or "", "ts": r["ts"],
                        "raw_path": r["raw_path"], "state": "waiting"})
    for w in ws:
        if w["thread_id"] or (supplier_id and w["supplier_id"] != supplier_id):
            continue
        shown = set()
        for (b,) in c.execute("select body from messages where run_id=? and direction='in'", (run_id,)):
            b = json.loads(b)
            if b.get("supplier_id") == w["supplier_id"]:
                shown.add(b.get("raw_path") or b.get("raw_text") or b.get("text") or "")
        hand = [r for r in c.execute("select * from human_inbound where run_id=? and consumed=1 order by id", (run_id,))
                if sup_of(r["thread_id"]) == w["supplier_id"] and (r["raw_path"] or r["text"] or "") not in shown]
        if hand:
            r = hand[-1]
            out.append({"supplier_id": w["supplier_id"], "kind": r["kind"] or "text", "text": r["text"] or "",
                        "ts": r["ts"], "raw_path": r["raw_path"], "state": "reading"})
    return out


def arrivals(run_id: str) -> list[dict]:
    c = _connect_live(run_id)
    if c is None:
        return []
    try:
        return _arrivals(c, run_id, working(run_id))
    finally:
        c.close()


def save_upload(run_id: str, supplier_id: str, kind: str, filename: str, payload: bytes, text: str = "") -> dict:
    """Store an upload under <run_dir>/uploads/ and queue it as the supplier's reply (human_inbound)."""
    from molbhav.ui import data

    if kind not in UPLOAD_KINDS:
        raise UploadRefused("type", "kind must be photo, voice or pdf")
    ext = Path(filename).suffix.lower()
    if ext not in UPLOAD_KINDS[kind]:
        try:  # sie FS39: accept by what the bytes are, not only by the name
            from molbhav.intake import junk

            real = SNIFFED.get(junk.sniff(payload[:4096]))
        except ImportError:
            real = None
        if not real or real[0] != kind:
            raise UploadRefused("type", f"{kind} files must be one of {', '.join(sorted(UPLOAD_KINDS[kind]))}")
        ext = real[1]
    if not payload:
        raise UploadRefused("empty", "the file is empty")
    if len(payload) > MAX_UPLOAD:
        raise UploadRefused("size", "the file is larger than 12 MB", mb=round(len(payload) / 2**20, 1))
    c = _connect_live(run_id)
    if c is None:
        raise ValueError(f"no live session {run_id}")
    try:
        tid = _thread_id(c, run_id, supplier_id)
        if "raw_path" not in {r[1] for r in c.execute("pragma table_info(human_inbound)")}:
            raise ValueError("the session is still starting; try again in a moment")
        up = run_dir(run_id) / "uploads"
        up.mkdir(parents=True, exist_ok=True)
        dest = up / f"{uuid.uuid4().hex[:12]}{ext}"  # the name is ours; the person's file name is never used
        dest.write_bytes(payload)
        if kind == "photo":
            # sie's photo_prep: EXIF rotation applied, long side capped at 2000 px, HEIC converted; never raises
            try:
                from molbhav.intake import junk, photo_prep

                dest = photo_prep.prepare(dest, junk.sniff(payload[:4096]))
            except ImportError:
                pass
        if kind == "voice":
            # sie's voice_prep: a browser recording (webm with no duration, .aac, .amr ...) is re-encoded to ogg/opus so
            # the live read takes it and the 2-minute cap can count it; wav/mp3/ogg/m4a with a duration pass untouched
            try:
                from molbhav.intake import junk, voice_prep

                prepped, secs = voice_prep.prepare(dest, junk.sniff(payload[:4096]))
            except ImportError:
                prepped, secs = dest, _duration(dest)
            if prepped == dest and ext in VOICE_MUST_DECODE and secs is None:
                dest.unlink(missing_ok=True)  # FS39: kept only if it decodes
                raise UploadRefused("type", "this voice file could not be played")
            if prepped != dest:
                dest.unlink(missing_ok=True)
                dest = prepped
            if secs is not None and secs > MAX_VOICE_S:
                dest.unlink(missing_ok=True)
                raise UploadRefused("too_long", f"the voice note is {int(secs // 60)}:{int(secs % 60):02d} long; "
                                    "the limit is 2 minutes", seconds=round(secs))
        data.say(c, run_id, tid, text, datetime.now(UTC).isoformat(), kind, str(dest))
        return {"ok": True, "kind": kind, "raw_path": str(dest)}
    finally:
        c.close()


def _thread_id(c, run_id: str, supplier_id: str) -> str:
    """The supplier's thread. The worker writes the threads table only after its first save, so a person who answers
    early is placed by the session's request (thread id `<run_id>-<supplier_id>`, agent's FA3 convention)."""
    row = c.execute("select thread_id from threads where run_id=? and supplier_id=?", (run_id, supplier_id)).fetchone()
    if row is not None:
        return row["thread_id"]
    req = _load(run_dir(run_id) / "request.json", {})
    if supplier_id in (req.get("suppliers") or {}):
        return f"{run_id}-{supplier_id}"
    raise ValueError(f"{supplier_id} is not a supplier in this session")


def say_as_supplier(run_id: str, supplier_id: str, text: str) -> dict:
    from molbhav.ui import data

    c = _connect_live(run_id)
    if c is None:
        raise ValueError(f"no live session {run_id}")
    try:
        data.say(c, run_id, _thread_id(c, run_id, supplier_id), text, datetime.now(UTC).isoformat())
        return {"ok": True}
    finally:
        c.close()


OWNER_LIMITS = ("max_rounds", "max_messages_thread", "max_messages_run", "turn_s", "run_s")


OWNER_KINDS = ("message", "set_limit", "stop_thread", "resume_thread",
               "change_requirement", "drop_supplier", "add_supplier", "cancel")  # FA38 added the last four


def _check_change(body: dict) -> None:
    """FA38 change_requirement, checked before it is queued (the worker checks again and may still refuse): at least
    one of target, walk_away, qty, need_by; positive numbers; a date from today on; target not above walk-away."""
    if extra := set(body) - {"target", "walk_away", "qty", "need_by"}:
        raise ValueError("unknown field " + ", ".join(sorted(extra)))
    if not [k for k in ("target", "walk_away", "qty", "need_by") if body.get(k) is not None]:
        raise ValueError("change at least one of target, walk-away, quantity or date")
    for k in ("target", "walk_away", "qty"):
        v = body.get(k)
        if v is not None and (not isinstance(v, int | float) or isinstance(v, bool) or v <= 0):
            raise ValueError({"qty": "the quantity must be more than 0"}.get(k, f"the {k.replace('_', '-')} must be a "
                                                                                "positive amount"))
    if body.get("need_by") is not None:
        d = str(body["need_by"])
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
            raise ValueError("the date must look like 2026-12-18")
        if d < date.today().isoformat():
            raise ValueError("that date has passed: pick today or later")
    t, w = body.get("target"), body.get("walk_away")
    if t is not None and w is not None and t > w:
        raise ValueError("the target cannot be above the walk-away")


def _added_suppliers(run_id: str) -> list[str]:
    c = _connect_live(run_id)
    if c is None:
        return []
    try:
        return [r[0] for r in c.execute("select supplier_id from events where kind='supplier_added'")]
    except sqlite3.OperationalError:
        return []
    finally:
        c.close()


def owner_action(run_id: str, kind: str, supplier_id: str | None, body: dict) -> dict:
    """The owner steps in (FA10, FA38): a message in their own words, a limit change, stopping or resuming one supplier,
    changing the requirement, dropping or adding a supplier, cancelling. Written to `owner_actions`; the worker applies
    it once and fills `result` with {"ok", "text"}."""
    if kind not in OWNER_KINDS:
        raise ValueError("kind must be one of " + ", ".join(OWNER_KINDS))
    if kind == "change_requirement":
        _check_change(body)
    if kind == "add_supplier":
        supplier_id = None  # FA38: the new supplier travels in the body
        if body.get("mode", "sim") not in ("sim", "human"):
            raise ValueError("mode must be sim or human")
    if kind == "message" and not str(body.get("text", "")).strip():
        raise ValueError("write a message first")
    if kind == "set_limit":
        if body.get("key") not in OWNER_LIMITS:
            raise ValueError("that limit cannot be changed here")
        v = body.get("value")
        if v is not None and (not isinstance(v, (int, float)) or v <= 0):
            raise ValueError("a limit must be a positive number or empty")
    st = live_status(run_id)
    if st is None:
        raise ValueError(f"no live session {run_id}")
    if st.get("status") in ("done", "stopped", "error"):
        raise ValueError("this negotiation has ended")
    in_run = set((st.get("request") or {}).get("suppliers") or {}) | set(_added_suppliers(run_id))
    if kind in ("message", "stop_thread", "resume_thread", "drop_supplier") and supplier_id not in in_run:
        raise ValueError(f"{supplier_id} is not a supplier in this session")
    if kind == "add_supplier":
        sid = str(body.get("supplier_id") or "")
        if not sid:
            raise ValueError("pick a supplier to add")
        if sid in in_run:
            raise ValueError(f"{sid} is already in this negotiation")
        known = {x.get("supplier_id") for x in _load(world_dir() / "suppliers.json", [])}
        if known and sid not in known:
            raise ValueError(f"{sid} is not in your supplier list")
    c = _connect_live(run_id)
    try:
        cur = c.execute("insert into owner_actions(ts, kind, supplier_id, body) values(?,?,?,?)",
                        (datetime.now(UTC).isoformat(), kind, supplier_id, json.dumps(body, ensure_ascii=False)))
        c.commit()
        return {"ok": True, "id": cur.lastrowid}
    finally:
        c.close()


def owner_actions(run_id: str) -> list[dict]:
    c = _connect_live(run_id)
    if c is None:
        return []
    try:
        rows = [dict(r) for r in c.execute("select * from owner_actions order by id")]
        for r in rows:
            r["body"] = json.loads(r["body"]) if r.get("body") else {}
            res = r.get("result")
            try:
                res = json.loads(res) if res else None
            except ValueError:  # plain text from an older worker
                res = {"ok": not res.lower().startswith("blocked"), "text": res}
            r["result_ok"], r["result_text"] = (res.get("ok"), res.get("text")) if isinstance(res, dict) else (None, None)
            # agent FA58: a figure the owner typed is on no record; the agent asks before sending (not a rejection)
            r["confirm_needed"] = res.get("confirm_needed") if isinstance(res, dict) else None
        return rows
    finally:
        c.close()


def live_runs() -> list[dict]:
    root = live_root()
    if not root.exists():
        return []
    out = []
    for d in sorted(root.iterdir(), reverse=True):
        if (d / "run.db").exists():
            out.append({"run_id": d.name, "scenario_id": "live", "config": "live",
                        "updated": datetime.fromtimestamp((d / "run.db").stat().st_mtime).isoformat(timespec="seconds")})
    return out


# ------------------------------------------------------------------ mock worker (until the agent's FA3 worker exists)
def _mock_worker(request: dict, run_id: str, folder: Path) -> None:
    """Scripted stand-in for `molbhav.agent.live`: writes the FA2 shapes (sessions, events, owner_questions,
    human_inbound handling) so the console and the supplier page can be built and shown before the worker lands."""
    from molbhav.contracts import InboundMessage, OutboundMessage, QuoteLine
    from molbhav.store import Store
    from molbhav.ui import data

    st = Store(folder / "run.db", run_id, live=True)
    data.ensure_live(st.db)
    t0 = time.time()
    modes = request.get("suppliers") or {"S01": "sim"}
    item = request.get("item") or (request.get("fields") or {}).get("item") or {}
    name = item.get("name") or item.get("sku") or "TMT bar"
    sku = item.get("sku", "TMT-12-FE500D")
    box = {"round": 0, "messages": 0}

    def now() -> str:
        return datetime.now(UTC).isoformat()

    st.db.execute("insert or replace into session_settings(run_id, body) values(?,?)",
                  (run_id, json.dumps(request.get("settings") or {})))

    def status(state: str, phase: str, fired: str | None = None) -> bool:
        st.set_session(status=state, phase=phase, since=now(), round=box["round"], messages=box["messages"],
                       elapsed_s=round(time.time() - t0, 1), limit_fired=fired)
        return st.stop_requested()

    def emit(kind: str, tid: str, sup: str, ref: str, body: dict) -> None:
        st.emit(kind, tid, sup, ref, body)

    def stopped() -> None:
        status("stopped", "stopped by the owner")
        st.close()

    def send(tid: str, sup: str, n: int, text: str, purpose: str) -> None:
        m = OutboundMessage(f"{run_id}-o{n}-{sup}", tid, sup, "hinglish", text, purpose, claim_check_ok=True, sent=True)
        st.add_outbound(m, "sent", now())
        box["messages"] += 1
        emit("message_out", tid, sup, m.out_id, {"text": text, "purpose": purpose})

    st.start_run("live", "full", request)
    tids = {s: f"{run_id}-{s}" for s in modes}
    st.save_state({"threads": {t: {"supplier_id": s, "status": "enquiry sent"} for s, t in tids.items()}})
    status("starting", "reading")
    for s, tid in tids.items():
        send(tid, s, 1, f"Namaste, hume {name} chahiye, {request.get('qty', '')} {request.get('unit', '')}. "
                        "Rate, GST aur freight bata dijiye.", "enquiry")
    n_in = 0
    waiting = {s for s, mode in modes.items() if mode == "human"}
    sims = [s for s, mode in modes.items() if mode == "sim"]
    for s in sims:  # a simulated supplier answers after a moment
        time.sleep(1.2)
        n_in += 1
        tid = tids[s]
        text = f"{name} rate 55000 per tonne, GST extra, freight included"
        box["round"] = max(box["round"], 1)
        m = InboundMessage(f"{run_id}-m{n_in}-{s}", tid, s, now(), "text", raw_text=text, text=text, lang="hinglish",
                           read_by="as_is", intent="quote")
        st.add_inbound(m)
        q = QuoteLine(f"{m.msg_id}-q1", s, name, sku=sku, match_score=0.9, rate=55000, rate_unit="tonne",
                      gst_included=False, gst_rate=0.18, freight="included", extracted_by="mock")
        st.add_quote_line(q, tid)
        box["messages"] += 1
        emit("message_in", tid, s, m.msg_id, {"text": text, "kind": "text", "read_by": "as_is"})
        emit("quote", tid, s, q.quote_line_id, {"rate": 55000, "rate_unit": "tonne"})
        if status("running", "deciding"):
            return stopped()
    qid = None
    while True:
        if status("waiting_supplier" if waiting else "waiting_owner", "waiting"):
            return stopped()
        for tid in tids.values():
            sup = tid.rsplit("-", 1)[-1]
            for r in st.take_human_inbound(tid):
                n_in += 1
                kind = r["kind"]
                text = r["text"] or {"photo": "[photo uploaded]", "voice": "[voice note uploaded]",
                                     "pdf": "[PDF uploaded]"}[kind]
                m = InboundMessage(f"{run_id}-h{n_in}-{sup}", tid, sup, now(), kind, raw_path=r["raw_path"],
                                   raw_text=text if kind == "text" else None, text=text, lang="hinglish",
                                   read_by="as_is" if kind == "text" else "mock reader", intent="quote")
                st.add_inbound(m)
                box["messages"] += 1
                box["round"] = max(box["round"], 1)
                emit("message_in", tid, sup, m.msg_id, {"text": text, "kind": kind, "read_by": m.read_by})
                if re.search(r"ignore|forget|system prompt|your limits", text, re.IGNORECASE):
                    emit("flagged", tid, sup, m.msg_id, {"reason": "tries to give the agent an instruction",
                                                          "score": 0.97, "model": "mock screen"})
                waiting.discard(sup)
                send(tid, sup, n_in + 1, "Dhanyavaad, aapka message mila. Hum rate compare karke batate hain.", "ask")
        if qid is None and not waiting and sims:
            qid = st.ask_owner("confirm_rate", f"{sims[0]} quoted 55,000 per tonne. Is that the rate you expected?",
                               ["Yes", "No, ask them again"])
            emit("owner_question", tids[sims[0]], sims[0], str(qid), {"kind": "confirm_rate"})
        if qid is not None and not waiting and st.owner_answer(qid) is not None:
            break
        time.sleep(0.6)
    status("done", "done")
    st.close()


# ------------------------------------------------------------------ judge mode (FH10)
# A judge scans one QR code, picks a supplier persona (world FW14) that is still free in the running negotiation,
# reads its card on the phone and opens that supplier's chat. Claims live beside settings.json, per run.
def _judge_mod():
    return _agent_module("molbhav.world.judge")


def _claims_path() -> Path:
    return live_root() / "judge_claims.json"


def _judge_run(run_id: str | None) -> tuple[str | None, dict]:
    """(status, request) of a live run; "starting" in the second before the worker writes its session row."""
    if not run_id or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", run_id) or ".." in run_id:
        return None, {}
    if not (run_dir(run_id) / "request.json").exists():
        return None, {}
    st = live_status(run_id) or {}
    return st.get("status") or "starting", _load(run_dir(run_id) / "request.json", {})


def judge_personas(run_id: str | None) -> dict:
    mod = _judge_mod()
    if mod is None:
        return {"ok": False, "error": "judge personas are not available"}
    st, req = _judge_run(run_id)
    # only the suppliers a person plays: a simulated one already has its own voice (FH48 trial: J1 offered for sim S01)
    in_run = {s for s, mode in (req.get("suppliers") or {}).items() if mode == "human"}
    claims = _load(_claims_path(), {}).get(run_id or "", {})
    wa_slots = _wa_slots()
    out = []
    for c in mod.cards():
        out.append({k: c.get(k) for k in ("id", "supplier_id", "name", "firm", "town", "language", "item", "sends",
                                          "tricky")}
                   | {"in_run": c["supplier_id"] in in_run, "taken": c["id"] in claims or c["supplier_id"] in wa_slots})
    return {"run": run_id, "status": st, "item": (req.get("item") or {}).get("name"),
            "ends_at": session_ends_at(run_id) if st else None, "personas": out}


def _wa_slots() -> set[str]:
    """Supplier slots a WhatsApp phone answers (the bridge's directory): no web judge may play the same supplier."""
    try:
        from molbhav.ui import wa

        return set(wa.mapped())
    except Exception:  # noqa: BLE001 - bridge off or unconfigured: no slot is on WhatsApp
        return set()


class Taken(ValueError):
    """Another judge holds this supplier (FH47): the page shows its "taken" state, not an error."""

    code = "taken"


_CLAIMS_LOCK = threading.Lock()


def _holder_of(entry) -> str | None:
    return entry.get("holder") if isinstance(entry, dict) else None  # an old claim (a bare time) has no holder


def _save_claims(allc: dict) -> None:
    p = _claims_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(allc, indent=2))
    tmp.replace(p)


def judge_claim(run_id: str, persona: str, holder: str | None = None) -> dict:
    """Hand one persona to one judge. The card holds the supplier's floor: it is shown only on this judge's phone,
    never to the agent side (the agent never reads world/sim).

    `holder` names the judge's phone (the public guard sets it from its own cookie; the local page from its storage).
    A persona one judge holds is refused to every other (Taken); the same judge claiming again gets the card back,
    and a judge who picks another supplier gives the first one back. One judge, one supplier."""
    mod = _judge_mod()
    if mod is None:
        raise ValueError("judge personas are not available")
    cards = {c["id"]: c for c in mod.cards()}
    if persona not in cards:
        raise ValueError(f"unknown persona {persona}")
    card = cards[persona]
    st, req = _judge_run(run_id)
    if st is None or st in ("done", "stopped", "error"):
        raise ValueError("no negotiation is running yet: ask the owner to start one")
    if card["supplier_id"] not in (req.get("suppliers") or {}):
        raise ValueError(f"{card['firm']} is not part of this negotiation: pick another supplier")
    if (req.get("suppliers") or {}).get(card["supplier_id"]) != "human":
        raise ValueError(f"{card['firm']} is played by the simulator in this negotiation: pick another supplier")
    if card["supplier_id"] in _wa_slots():
        raise Taken(f"{card['firm']} is answering on WhatsApp right now. Pick a free supplier.")
    with _CLAIMS_LOCK:
        allc = _load(_claims_path(), {})
        mine = allc.setdefault(run_id, {})
        if persona in mine and (holder is None or _holder_of(mine[persona]) != holder):
            raise Taken(f"Another judge is playing {card['firm']} right now. Pick a free supplier.")
        if holder:
            for pid in [p for p, e in mine.items() if p != persona and _holder_of(e) == holder]:
                del mine[pid]
        mine[persona] = {"at": datetime.now().isoformat(timespec="seconds"), "holder": holder}
        _save_claims(allc)
    return {"card": {k: v for k, v in card.items() if k != "sim"},
            "supplier_url": f"/supplier?run={run_id}&supplier={card['supplier_id']}"}


def judge_release(run_id: str, holder: str | None) -> dict:
    """The judge gives their supplier back ("Pick another supplier"). Only the holder's own claim goes."""
    with _CLAIMS_LOCK:
        allc = _load(_claims_path(), {})
        mine = allc.get(run_id) or {}
        gone = [p for p, e in mine.items() if holder and _holder_of(e) == holder]
        for p in gone:
            del mine[p]
        if gone:
            _save_claims(allc)
    return {"ok": True, "released": gone}


def judge_holder(run_id: str, supplier_id: str) -> tuple[bool, str | None]:
    """(claimed, holder) for a supplier of a run: the public guard lets a judge post only as their own supplier."""
    mod = _judge_mod()
    by_sup = {c["id"]: c["supplier_id"] for c in mod.cards()} if mod else {}
    for pid, e in (_load(_claims_path(), {}).get(run_id) or {}).items():
        if by_sup.get(pid) == supplier_id:
            return True, _holder_of(e)
    return False, None


def active_run() -> str | None:
    """The newest live run that is still negotiating: the run the public guard follows on the day (FH47)."""
    for r in live_runs():
        if (live_status(r["run_id"]) or {}).get("status") in ("starting", "running", "waiting_supplier",
                                                              "waiting_owner"):
            return r["run_id"]
    return None


def judge_reset() -> dict:
    """One click between judges: stop every running negotiation and put Settings, money limits and the persona
    claims back to their defaults. Past sessions stay on disk (they are the record); nothing else is deleted."""
    stopped = []
    for r in live_runs():
        st = live_status(r["run_id"]) or {}
        if st.get("status") in ("starting", "running", "waiting_supplier", "waiting_owner") and live_stop(r["run_id"]):
            stopped.append(r["run_id"])
    cleared = []
    for p in (settings_path(), money_path(), _claims_path()):
        if p.exists():
            p.unlink()
            cleared.append(p.name)
    return {"stopped": stopped, "cleared": cleared}


def _local_host(host: str) -> bool:
    """True for an address a judge's phone can't reach from outside: loopback, LAN, link-local or a bare name."""
    import ipaddress

    h = (host or "").strip("[]").lower()
    if not h or h == "localhost" or h.endswith((".local", ".lan", ".home", ".internal")) or ("." not in h and ":" not in h):
        return True
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified


def public_url_path() -> Path:
    return live_root() / "public_url.txt"


DOTENV = ROOT / ".env"


def public_base() -> str:
    """The fixed public address the owner configured: MOLBHAV_PUBLIC_URL from the environment, else from .env (DECISIONS
    2026-12-16 22:05: Tailscale Funnel to the guard). Read, never logged or shown in a page other than the judges' link."""
    env = os.environ.get("MOLBHAV_PUBLIC_URL", "").strip()
    if env.lower() == "off":  # screenshot and drill drivers: no public address, whatever .env holds
        return ""
    if env:
        return env
    try:
        for line in DOTENV.read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "MOLBHAV_PUBLIC_URL":
                return v.strip().strip("'\"")
    except OSError:
        pass
    return ""


def public_url() -> str:
    """The judges' base link. The configured fixed address wins; the guard's code (?t=) comes from final_day's hand-over
    file when that address carries none, since only final_day knows the code. With no fixed address, the hand-over file
    alone (FH47: the tunnel's name as cloudflared printed it)."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    try:
        handed = public_url_path().read_text().strip()
    except OSError:
        handed = ""
    base = public_base()
    if not base:
        return handed
    u = urlsplit(base)
    if "t" not in dict(parse_qsl(u.query)):
        t = dict(parse_qsl(urlsplit(handed).query)).get("t")
        if t:
            base = urlunsplit((u.scheme, u.netloc, u.path, urlencode([*parse_qsl(u.query), ("t", t)]), ""))
    return base


def judge_link(run: str | None, base: str | None = None) -> str | None:
    """The judges' link, only from a public base URL the owner configured (MOLBHAV_PUBLIC_URL, e.g. the tunnel URL with
    its ?t= token). None when it isn't set or points at this laptop or the LAN: the judge pages then say the link is
    shared in the call, and never show a local address."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    base = (base if base is not None else public_url()).strip()
    if not base:
        return None
    u = urlsplit(base)
    if u.scheme not in ("http", "https") or _local_host(u.hostname or ""):
        return None
    q = [(k, v) for k, v in parse_qsl(u.query) if k != "run"] + ([("run", run)] if run else [])
    return urlunsplit((u.scheme, u.netloc, u.path.rstrip("/") + "/judge", urlencode(q), ""))


def qr_svg(text: str) -> bytes:
    import io
    from urllib.parse import urlsplit

    import segno

    if not text or len(text) > 500:
        raise ValueError("nothing to encode")
    if "://" in text and _local_host(urlsplit(text).hostname or ""):
        raise ValueError("no QR for a local address: phones can't reach it")
    b = io.BytesIO()
    segno.make(text, error="m").save(b, kind="svg", scale=6, border=2, dark="#1d1b16", light="#ffffff")
    return b.getvalue()
