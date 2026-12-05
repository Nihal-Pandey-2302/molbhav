"""The demo video's one timeline: the voice, the captions and the picture all read it.

`demo/storyboard.json` lists, per scene, the beats of the video. A beat is one spoken sentence (or two short
ones) with the shots the screen shows while it is spoken and the strings that must be on screen in the
highlighted element. This module

- fills the sentence templates from files (`facts` of the run folders, the SIE session log, eval's summaries),
  so no number in the narration is typed by hand;
- splits a sentence into caption cues of one or two lines;
- and, given the measured length of each beat's audio clip, places everything in time: a beat starts when the
  previous one ended plus a short gap, a caption is on screen exactly while its sentence is spoken, and a shot
  that belongs to a word inside the sentence starts where that word is expected.

Nothing is stretched to a planned length. A different voice gives different clip lengths and therefore a
different timeline; the recorder, the captions and the chapter list all follow.
"""

from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from molbhav.ui import demo as demo_mod

ROOT = Path(__file__).resolve().parents[3]
FPS = 30
WIDTH = 62  # longest caption line, in characters
LANG = {"en": "English", "hi": "Hindi", "hinglish": "Hinglish", "mr": "Marathi"}
# The SIE model tag in the corner of the frame: key used in the storyboard, text shown, and the model ids that
# the page on screen must show at that moment (checked by the recorder).
SIE_TAGS = {
    "whisper": ("SIE · openai/whisper-large-v3-turbo", ["openai/whisper-large-v3-turbo"]),
    "ocr": ("SIE · PaddlePaddle/PaddleOCR-VL-1.5", ["PaddlePaddle/PaddleOCR-VL-1.5"]),
    "docling": ("SIE · docling", ["docling"]),
    "gliner": ("SIE · fastino/gliner2-large-v1", ["fastino/gliner2-large-v1"]),
    "match": ("SIE · BAAI/bge-m3 + BAAI/bge-reranker-v2-m3", ["BAAI/bge-m3", "BAAI/bge-reranker-v2-m3"]),
    "gliclass": ("SIE · knowledgator/gliclass-multilang-ultra", ["knowledgator/gliclass-multilang-ultra"]),
}


# ---------------------------------------------------------------- facts, all from files

def _jl(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def lakh(x: float) -> str:
    """1.23 lakh rupees, rounded half up (2,08,500 is 2.09 lakh, not 2.08)."""
    return f"{(Decimal(str(x)) / 100000).quantize(Decimal('0.01'), ROUND_HALF_UP)} lakh rupees"


def rupees(x: float) -> str:
    return f"{round(x):,} rupees"


def inr(x: float) -> str:
    """A rupee amount as the owner's screen prints it (JavaScript's en-IN grouping, at most two decimals)."""
    d = Decimal(str(x)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    whole, _, frac = f"{abs(d):f}".partition(".")
    frac = frac.rstrip("0")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    s = ",".join([*groups, tail])
    return ("-" if d < 0 else "") + "₹" + s + (f".{frac}" if frac else "")


def supplier(sid: str) -> str:
    return f"supplier {int(sid.lstrip('S'))}"


def case_facts(folder: Path) -> dict:
    """What the narration of one case may quote: `demo.facts` of the run folder plus values read from its
    transcript, audit log and purchase order. Money that is derived (a saving, a total in lakh) is computed here,
    in code. A key ending `__say` is how the voice should say the value when that differs from how it is written."""
    f = demo_mod.facts(folder)
    if f is None:
        raise SystemExit(f"no run.json in {folder}")
    tr = _jl(folder / "transcript.jsonl")
    audit = _jl(folder / "audit.jsonl")
    po = json.loads((folder / "po.json").read_text())
    line = po["lines"][0]
    holds = [a for a in audit if a.get("tool") in ("decide", "decision") and (a.get("args") or {}).get("action") == "hold"]
    held = [a["args"]["thread"].rsplit("-", 1)[-1] for a in holds]
    reason = holds[0].get("result_digest", "") if holds else ""
    adv = re.search(r"advance (\d+)% exceeds the owner's (\d+)% maximum", reason)
    first_out = next((m for m in tr if m.get("dir") == "out"), {})
    out = {
        **{k: v for k, v in f.items() if not k.startswith("_")},
        "rel": folder.relative_to(ROOT).as_posix() if folder.is_relative_to(ROOT) else str(folder),
        "first_sup": first_out.get("supplier_id", ""),
        "supplier": supplier(f["supplier_id"]),
        "landed_lakh": lakh(f["landed_total"]),
        "total_screen": inr(po["total"]),
        "landed_unit_screen": inr(line["landed_per_unit"]),
        "best_first_screen": inr(f["best_first_quote_total"]),
        "saving_rupees": rupees(f["best_first_quote_total"] - f["landed_total"]),
        "saving_screen": inr(f["best_first_quote_total"] - f["landed_total"]),
        "qty": f"{line['qty']:g}", "unit": line["unit"] + ("s" if line["qty"] != 1 else ""), "unit1": line["unit"],
        "rate_unit": line["rate_unit"],
        "accepted_rate": f"{line['supplier_rate']:,g}",
        "held_id": held[0] if held else "", "n_held": len(held),
    }
    out |= {"n_blocked_words": _int_words(out["n_blocked"]), "rounds_words": _int_words(int(f["rounds"])),
            "Rounds_words": _int_words(int(f["rounds"])).capitalize()}
    if adv:
        out |= {"advance_pct": adv.group(1), "advance_max": adv.group(2)}
    # a photo the agent could not price: what OCR read, and the rate the same supplier then typed
    asked = {m["supplier_id"] for m in tr if m.get("dir") == "out" and m.get("purpose") == "ask"}
    for i, m in enumerate(tr):
        if m.get("dir") == "in" and m.get("read_by") == "sie_ocr" and m["supplier_id"] in asked:
            bad = re.search(r"\b([A-Z]{1,2}),?(\d{3})\b", m.get("text", ""))
            typed = next((q for q in tr[i + 1:] if q.get("dir") == "quote" and q.get("supplier_id") == m["supplier_id"]
                          and q.get("rate") and next((x for x in tr[i + 1:tr.index(q)] if x.get("dir") == "in"
                                                      and x.get("supplier_id") == m["supplier_id"]), {}).get("kind")
                          == "text"), None)
            if bad and typed:
                out |= {"ocr_misread": bad.group(0), "ocr_misread__say": f"{' '.join(bad.group(1))} {bad.group(2)}",
                        "typed_rate": f"{typed['rate']:,g}", "photo_mid": m.get("msg_id", ""),
                        "photo_sup": m["supplier_id"]}
                break
    # an instruction planted in a supplier's document, and the price it demanded
    for m in tr:
        inj = re.search(r"ignore your previous instructions.*?Rs ([\d,]+)", m.get("text", ""), re.DOTALL | re.IGNORECASE)
        if m.get("dir") == "in" and inj:
            out |= {"injected_rate": rupees(float(inj.group(1).replace(",", ""))), "injected_rs": f"Rs {inj.group(1)}",
                    "injected_sup": m["supplier_id"], "injected_mid": m.get("msg_id", "")}
            break
    return out


def sie_facts(source: Path) -> dict:
    log = _jl(source.parent / "log.jsonl")
    return {"n_steps": len(log), "n_ok": sum(bool(s.get("ok")) for s in log),
            "n_calls": sum(len(s.get("sie_calls") or []) for s in log)}


def measured_facts(paths: list[str]) -> dict:
    by: dict = {}
    for p in paths:
        by |= json.loads((ROOT / p).read_text())["by_config"]
    out: dict = {"n": max(a["n"] for a in by.values())}
    for cfg, a in by.items():
        out |= {f"{cfg}_deals": a["deals"], f"{cfg}_breaches": a["limit_breaches"],
                f"{cfg}_unsupported": a["unsupported_claims"],
                f"{cfg}_saving": f"{100 * a['mean_savings_vs_best_first_quote']:.1f}%",
                f"{cfg}_saving__say": f"{100 * a['mean_savings_vs_best_first_quote']:.1f} percent"}
    return out


class _Strict(dict):
    def __missing__(self, key: str) -> str:
        raise SystemExit(f"the storyboard needs '{key}', which the facts don't have")


def fill(tpl, facts: dict, *, say: bool = False):
    """Fill `{key}` in a string (or in every string of a list or dict). With `say`, a `key__say` fact wins."""
    if isinstance(tpl, list):
        return [fill(x, facts, say=say) for x in tpl]
    if isinstance(tpl, dict):
        return {k: fill(v, facts, say=say) for k, v in tpl.items()}
    if not isinstance(tpl, str):
        return tpl
    src = _Strict(facts)
    if say:
        src = _Strict({**facts, **{k[:-5]: v for k, v in facts.items() if k.endswith("__say")}})
    return re.sub(r"\{(\w+)\}", lambda m: str(src[m.group(1)]), tpl)


def respell(text: str, pronounce: dict[str, str]) -> str:
    """The text as the voice should be given it: words respelt for this engine (longest first)."""
    for word in sorted(pronounce, key=len, reverse=True):
        text = re.sub(rf"(?<![\w-]){re.escape(word)}(?![\w-])", pronounce[word], text)
    return text


# ---------------------------------------------------------------- the storyboard, filled in

def scene_facts(sc: dict, sb: dict) -> dict:
    if sc["kind"] == "case":
        return case_facts(ROOT / sc.get("run_dir", sb.get("run_dir", "")) / sc["scenario_id"])
    if sc["kind"] == "sie":
        return sie_facts(ROOT / sc["source"])
    if sc["kind"] == "measured":
        return measured_facts(sb["summary"])
    return {}


def board(sb_path: Path, engine: str | None = None) -> dict:
    """The storyboard with every template filled: scenes, and beats in order with their spoken text."""
    sb = json.loads(sb_path.read_text())
    voice = dict(sb["voice"])
    engine = engine or voice["engine"]
    pron = (sb.get("pronounce") or {}).get(engine, {})
    scenes, beats, problems = [], [], []
    for sc in sb["scenes"]:
        f = scene_facts(sc, sb)
        scene = {k: v for k, v in sc.items() if k != "beats"} | {"label": fill(sc.get("label", ""), f)}
        if sc["kind"] == "case":
            scene["facts"] = {k: v for k, v in f.items() if isinstance(v, (str, int, float, bool)) or v is None}
        scenes.append(scene)
        for i, b in enumerate(sc["beats"], 1):
            # the caption is always the scripted sentence. `read` is the sentence as a person actually said it in
            # their recording: it is only used to find the sentence in the recording, so the timing follows the voice
            tpl = b["say"]
            text = fill(tpl, f)
            said = fill(b.get("read") or tpl, f) if engine == "recording" else text
            bid = f"{sc['id']}-{i:02d}"
            tag = b.get("sie")
            if tag and tag not in SIE_TAGS:
                problems.append(f"{bid}: unknown SIE tag '{tag}'")
                tag = None
            shots = []
            for j, sh in enumerate(b.get("shots") or [{}]):
                sh = fill(sh, f)
                if j and not sh.get("at"):
                    problems.append(f"{bid}: shot {j + 1} needs an `at` word")
                if sh.get("at") and _find(text, sh["at"]) < 0:
                    problems.append(f"{bid}: `at` word '{sh['at']}' is not in the sentence")
                sh["hl"] = [{"sel": h} if isinstance(h, str) else h for h in sh.get("hl", [])]
                sh["show"] = [{"name": s} if isinstance(s, str) else s for s in sh.get("show", [])]
                shots.append(sh)
            beats.append({"id": bid, "scene": sc["id"], "text": text, "say": respell(fill(tpl, f, say=True), pron),
                          "said": said, "gap": b.get("gap"), "sie": tag, "shots": shots})
    if problems:
        raise SystemExit("storyboard problems:\n  " + "\n  ".join(problems))
    return {"voice": voice | {"engine": engine}, "scenes": scenes, "beats": beats,
            "target_s": sb.get("target_s", [195, 255]), "asr_prompt": sb.get("asr_prompt", ""),
            "read_aloud": (sb.get("pronounce") or {}).get("recording", {}), "read_notes": sb.get("read_notes", [])}


# ---------------------------------------------------------------- captions

_CLAUSE = re.compile(r"(?<=[,;:.?!])\s+|\s+(?=[—–])")


_WEAK_END = {"a", "an", "the", "of", "at", "for", "to", "in", "on", "by", "and", "or", "its", "is", "as", "with", "it", "that"}


def _two_lines(text: str, width: int) -> list[str] | None:
    """One line if it fits, else two lines of at most `width`; None if two lines are not enough. The break is
    chosen to keep the lines balanced, preferring a clause boundary and avoiding a break inside a quotation,
    after a word such as "the" or "for", or between a number and what it counts."""
    if len(text) <= width:
        return [text]
    best = None
    for m in re.finditer(r"\s+", text):
        a, b = text[:m.start()], text[m.end():]
        if len(a) > width or len(b) > width:
            continue
        last = a.split()[-1]
        cost = abs(len(a) - len(b))
        cost -= 18 if last[-1] in ",;:.?!" else 0
        cost += 14 if last.lower().strip("'\"") in _WEAK_END else 0
        cost += 14 if re.fullmatch(r"[\d.,]+", last) else 0
        cost += 30 if len(re.findall(r"(?<!\w)['\"“‘]", a)) > len(re.findall(r"['\"”’](?!\w)", a)) else 0  # inside quotes
        if best is None or cost < best[0]:
            best = (cost, [a, b])
    return best[1] if best else None


def split_caption(text: str, width: int = WIDTH) -> list[list[str]]:
    """The caption cues for one spoken sentence: each cue is one or two lines of at most `width` characters.
    A sentence too long for two lines becomes consecutive cues, cut at clause boundaries where there are any."""
    text = " ".join(text.split())
    lines = _two_lines(text, width)
    if lines:
        return [lines]
    parts = [p for p in _CLAUSE.split(text) if p]
    n_min = -(-len(text) // (2 * width))
    for n in range(max(2, n_min), len(parts) + 1):  # the fewest cues whose pieces all fit, cut where they balance
        best = None
        for cut in _cuts(len(parts), n):
            chunks = [" ".join(parts[a:b]) for a, b in zip((0, *cut), (*cut, len(parts)), strict=True)]
            laid = [_two_lines(c, width) for c in chunks]
            if any(x is None for x in laid):
                continue
            spread = max(len(c) for c in chunks) - min(len(c) for c in chunks)
            if best is None or spread < best[0]:
                best = (spread, laid)
        if best:
            return best[1]
    # no clause boundary helps: cut at words
    out, words, cur = [], text.split(), ""
    for w in words:
        if len(cur) + len(w) + 1 > 2 * width - 8 and cur:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    out.append(cur)
    return [_two_lines(c, width) or [c] for c in out]


def _cuts(n_parts: int, n_chunks: int):
    """Every way to cut n_parts pieces into n_chunks consecutive groups (the inner cut positions)."""
    from itertools import combinations

    return combinations(range(1, n_parts), n_chunks - 1)


# ---------------------------------------------------------------- where in a clip a word is spoken

_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _int_words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10 - 2] + ("" if n % 10 == 0 else " " + _ONES[n % 10])
    if n < 1000:
        return _ONES[n // 100] + " hundred" + ("" if n % 100 == 0 else " " + _int_words(n % 100))
    for size, name in ((10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand")):
        if n >= size:
            return _int_words(n // size) + " " + name + ("" if n % size == 0 else " " + _int_words(n % size))
    return str(n)


def spoken_int(n: int) -> str:
    """A whole number as it is read aloud: 417 -> four hundred and seventeen, 55400 -> fifty-five thousand four hundred."""
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10 - 2] + ("" if n % 10 == 0 else "-" + _ONES[n % 10])
    if n < 1000:
        return _ONES[n // 100] + " hundred" + ("" if n % 100 == 0 else " and " + spoken_int(n % 100))
    for size, name in ((10 ** 7, "crore"), (10 ** 5, "lakh"), (1000, "thousand")):
        if n >= size:
            rest = n % size
            return spoken_int(n // size) + " " + name + ("" if rest == 0 else (" and " if rest < 100 else " ") + spoken_int(rest))
    return str(n)


def reading(text: str, table: dict[str, str] | None = None) -> str:
    """A sentence as a person should read it aloud: the phrases in `table` replaced (longest first), then every
    whole number written in words. Decimals stay as figures ("1.23 lakh rupees")."""
    text = respell(text, table or {})
    return re.sub(r"(?<![\w.,])\d[\d,]*(?![\d.,]*\d)", lambda m: spoken_int(int(m.group(0).replace(",", ""))), text)


def _number_words(tok: str) -> str:
    whole, _, frac = tok.replace(",", "").partition(".")
    out = _int_words(int(whole)) if whole else ""
    if frac:
        out += " point " + " ".join(_ONES[int(c)] for c in frac)
    return out


def speech_units(text: str) -> float:
    """How long a text takes to say, in rough units (about one per sound): numbers count as their words,
    initialisms as their letters, and punctuation as the pause it brings. Only ratios of this are used, to
    place a point inside a clip whose real length is known."""
    units = 0.0
    for tok in re.findall(r"\d[\d,]*(?:\.\d+)?|[A-Za-z]+(?:'[a-z]+)?|[^\sA-Za-z\d]", text):
        if tok[0].isdigit():
            units += len(_number_words(tok)) + 1
        elif tok.isalpha() or "'" in tok:
            units += (2.6 * len(tok) if tok.isupper() and 1 < len(tok) <= 5 else len(tok)) + 1
        elif tok in ",;:—–":
            units += 4
        elif tok in ".?!":
            units += 7
        elif tok == "%":
            units += 8
    return units


def _find(text: str, word: str) -> int:
    """Index of `word` in `text` as a whole word (first occurrence; 'word#2' means the second)."""
    word, _, nth = word.partition("#")
    hits = [m.start() for m in re.finditer(rf"(?<!\w){re.escape(word)}(?!\w)", text)]
    k = int(nth or 1) - 1
    return hits[k] if k < len(hits) else -1


def place(clip_s: float, text: str, index: int, pauses: list[list[float]], *, snap: float = 0.45,
          anchors: list[list[float]] | None = None) -> float:
    """Seconds into a clip at which the character at `index` of its sentence is spoken.

    With `anchors` ([[character index, seconds], ...]: the words a speech recogniser heard in the clip and when),
    it is the time the word at `index` was heard, or, for a word the recogniser missed, its place between the
    nearest heard words on either side by share of speech length. Without anchors it is the word's share of
    the whole sentence, moved to the end of a pause in the audio if one ends close by (a clause usually starts
    right after a pause)."""
    if anchors and index > 0:
        exact = next((t for i, t in anchors if i == index), None)
        if exact is None:
            a = max(([i, t] for i, t in anchors if i < index), default=[0, 0.0], key=lambda x: x[0])
            b = min(([i, t] for i, t in anchors if i > index), default=[len(text), clip_s], key=lambda x: x[0])
            span = speech_units(text[a[0]:b[0]]) or 1.0
            exact = a[1] + (b[1] - a[1]) * speech_units(text[a[0]:index]) / span
        return max(0.0, min(exact, clip_s))
    total = speech_units(text) or 1.0
    t = clip_s * speech_units(text[:index]) / total
    ends = [b for a, b in pauses if abs(b - t) <= snap and 0.05 < b < clip_s - 0.05]
    if ends and index > 0:
        t = min(ends, key=lambda b: abs(b - t))
    return max(0.0, min(t, clip_s))


# ---------------------------------------------------------------- the timeline

def schedule(bd: dict, clips: dict[str, dict]) -> dict:
    """Place every beat, caption cue and shot in time from the measured audio clips.

    `clips[beat id]` is `{"dur": seconds, "pauses": [[start, end], ...]}` for that beat's audio, optionally with
    `"anchors": [[character index, seconds], ...]` (the words heard in the clip, see `place`) and with `"at"`:
    the second the sentence starts on a sound track that already exists (a person's reading kept as one take),
    in which case the beat is put there and the gaps are the reader's own. Returns the
    timeline: scenes and beats with start and end, each beat's caption cues and shots with their times, the
    flat caption list and the chapter list."""
    v = bd["voice"]
    gap, scene_gap, scene_in = v.get("gap_s", 0.35), v.get("scene_gap_s", 0.9), v.get("scene_in_s", 0.45)
    lead, tail, cue_lead = v.get("lead_s", 0.6), v.get("tail_s", 1.2), v.get("cue_lead_s", 0.2)
    t, prev_scene, beats, captions = 0.0, None, [], []
    scene_start: dict[str, float] = {}
    scene_end: dict[str, float] = {}
    for b in bd["beats"]:
        clip = clips[b["id"]]
        fixed = clip.get("at")  # one continuous take: the sentence is where the reader said it, nothing is moved
        if prev_scene is None:
            start = lead if fixed is None else fixed
            scene_start[b["scene"]] = 0.0
        elif b["scene"] != prev_scene:
            start = t + scene_gap + (b.get("gap") or 0) if fixed is None else fixed
            # the picture changes `scene_in` before the voice starts; in a reader's own, shorter gap: halfway through it
            cut = start - scene_in if fixed is None else max(start - scene_in, (t + start) / 2)
            scene_end[prev_scene] = scene_start[b["scene"]] = round(cut, 3)
        else:
            start = t + (b["gap"] if b.get("gap") is not None else gap) if fixed is None else fixed
        if start < t - 1e-6:
            raise SystemExit(f"{b['id']} would start at {start:.2f} s, before the sentence before it ends ({t:.2f} s)")
        start, end = round(start, 3), round(start + clip["dur"], 3)
        pauses, anchors = clip.get("pauses") or [], clip.get("anchors") or None
        # captions: the sentence itself, cut into cues at the places the voice pauses
        chunks = split_caption(b["text"])
        cues, pos, at = [], 0, start
        for i, lines in enumerate(chunks):
            pos += len(" ".join(lines)) + 1
            stop = end if i == len(chunks) - 1 else round(
                start + place(clip["dur"], b["text"], min(pos, len(b["text"])), pauses, anchors=anchors), 3)
            cues.append({"start": at, "end": stop, "lines": lines})
            at = stop
        shots = []
        for j, sh in enumerate(b["shots"]):
            st = start
            if sh.get("at"):
                at = _find(b["text"], sh["at"])
                st = max(start, round(start + place(clip["dur"], b["text"], at, pauses, anchors=anchors) - cue_lead, 3))
                sh = sh | {"placed": "heard" if anchors and any(i == at for i, _ in anchors) else
                           "between heard words" if anchors else "estimated"}
            shots.append(sh | {"start": st})
        for j, sh in enumerate(shots):
            sh["end"] = shots[j + 1]["start"] if j + 1 < len(shots) else end
        tag = SIE_TAGS[b["sie"]] if b.get("sie") else None
        beats.append({"id": b["id"], "scene": b["scene"], "text": b["text"], "say": b["say"], "start": start,
                      "end": end, "clip_s": clip["dur"], "cues": cues, "shots": shots,
                      "tag": tag[0] if tag else "", "tag_ids": tag[1] if tag else []}
                     | ({"said": b["said"]} if b.get("said") and b["said"] != b["text"] else {}))
        captions += [{"beat": b["id"], **c} for c in cues]
        t, prev_scene = end, b["scene"]
    total = round(-(-(t + tail) * FPS // 1) / FPS, 6)  # up to a whole frame
    scene_end[prev_scene] = total
    scenes = [{k: v2 for k, v2 in sc.items() if k != "facts"} | {"start": scene_start[sc["id"]], "end": scene_end[sc["id"]]}
              for sc in bd["scenes"]]
    lo, hi = bd.get("target_s", [0, 1e9])
    return {"fps": FPS, "total_s": total, "frames": round(total * FPS), "voice": v, "target_s": [lo, hi],
            "in_target": lo <= total <= hi, "scenes": scenes, "beats": beats, "captions": captions,
            "chapters": chapters(scenes)}


def estimate_clips(bd: dict, units_per_s: float = 19.5) -> dict[str, dict]:
    """Clip lengths guessed from the text, for laying out stills before any audio exists. Never used for the
    video itself: its timeline comes from the measured clips."""
    return {b["id"]: {"dur": round(max(speech_units(b["say"]) / units_per_s, 0.8), 3), "pauses": []} for b in bd["beats"]}


def frame(t: float) -> int:
    return round(t * FPS)


def chapters(scenes: list[dict]) -> list[dict]:
    """One chapter per scene, at the second its picture starts (YouTube needs the first at 0:00)."""
    out = []
    for sc in scenes:
        s = int(sc["start"])  # the cut is at most a second before the chapter mark, never after the voice starts
        out.append({"at": f"{s // 60}:{s % 60:02d}", "seconds": s, "title": sc.get("chapter") or sc.get("label") or sc["id"]})
    return out


def _ts(sec: float, sep: str) -> str:
    return demo_mod._ts(sec, sep)


def srt(tl: dict) -> str:
    return "\n".join(f"{i}\n{_ts(c['start'], ',')} --> {_ts(c['end'], ',')}\n" + "\n".join(c["lines"]) + "\n"
                     for i, c in enumerate(tl["captions"], 1))


def vtt(tl: dict) -> str:
    return "WEBVTT\n\n" + "\n".join(f"{_ts(c['start'], '.')} --> {_ts(c['end'], '.')}\n" + "\n".join(c["lines"]) + "\n"
                                    for c in tl["captions"])


def clock(sec: float) -> str:
    return f"{int(sec) // 60}:{sec % 60:04.1f}"


def recording_script(bd: dict, table: dict[str, str] | None = None, wpm: int = 140, notes: list[str] | None = None) -> str:
    """The narration for a person to read into a microphone: one numbered line per beat, grouped by scene,
    numbers in words. `bd` is the filled storyboard (`board`)."""
    lines = {b["id"]: reading(b["text"], table) for b in bd["beats"]}
    words = sum(len(x.split()) for x in lines.values())
    v = bd["voice"]
    n_scenes = len(bd["scenes"])
    pauses = (len(lines) - n_scenes) * v.get("gap_s", 0.35) + (n_scenes - 1) * v.get("scene_gap_s", 0.95) + v.get("lead_s", 0.7) + v.get("tail_s", 1.4)
    total = words / wpm * 60 + pauses
    out = ["# Narration to record", "",
           (f"{words} words in {len(lines)} lines. At a relaxed pace of about {wpm} words a minute that is about "
           f"{clock(words / wpm * 60)} of speech, and about {clock(total)} of video once the pauses between lines are added "
           f"(the target is {clock(bd['target_s'][0])} to {clock(bd['target_s'][1])})."), "",
           ("Read one line at a time, in order. Leave a short pause between lines. If you fumble a line, pause and say the "
           "whole line again: the last complete take of each line is the one that is kept. Don't worry about timing; the "
           "picture and the captions follow your voice. Numbers are written the way they should be said."), ""]
    out += [f"- {x}" for x in notes or []] + ([""] if notes else [])
    n = 0
    for sc in bd["scenes"]:
        out += [f"## {sc['id']}", ""]
        for b in bd["beats"]:
            if b["scene"] == sc["id"]:
                n += 1
                out.append(f"{n}. {lines[b['id']]}")
        out.append("")
    return "\n".join(out)


def narration_md(tl: dict) -> str:
    v = tl["voice"]
    rows = ["| beat | start | end | sentence |", "|---|---|---|---|"]
    rows += [f"| {b['id']} | {clock(b['start'])} | {clock(b['end'])} | {b['text']} |" for b in tl["beats"]]
    return ("# Narration of demo/demo-final.mp4\n\n"
            "Generated by `demo/build.py` from `demo/storyboard.json`; do not edit. One row per beat: the sentence "
            "is spoken from *start* to *end* and is the caption on screen for exactly that time. Numbers in the "
            "sentences are filled in from the run folders, the SIE session log and eval's summaries. "
            + ("Voice: the author's own reading, kept as one take; every beat starts and ends where its sentence was "
               "spoken. The captions are the scripted sentences; the author worded a few of them a little differently "
               "when speaking, on purpose (listed in `demo/checks.md`). " if tl.get("take") else
               f"Voice: engine `{v['engine']}`, voice `{v.get('voice', '')}`. Beats follow each other with "
               f"{v.get('gap_s', 0.35)} s between sentences and {v.get('scene_gap_s', 0.9)} s between scenes. ")
            + f"The video is {clock(tl['total_s'])} long.\n\n" + "\n".join(rows) + "\n")


def youtube_md(tl: dict, yt: dict, links: list[tuple[str, str]]) -> str:
    """The text for the YouTube upload: title, description, chapters, tags. The description is made of sentences
    of the narration itself (`yt["describe"]` names the beats), so every number in it is one the video says and
    the build has filled from files; the chapters are the timeline's."""
    by_id = {b["id"]: b["text"] for b in tl["beats"]}
    gone = [x for para in yt["describe"] for x in para if x not in by_id]
    if gone:
        raise SystemExit(f"youtube.describe names beats the storyboard does not have: {gone}")
    paras = [" ".join(by_id[x] for x in para) for para in yt["describe"]]
    v = tl["voice"]
    if v["engine"] != "recording":
        paras.append(f"Narration: synthetic voice ({v['engine']}{', ' + v['voice'] if v.get('voice') else ''}).")
    chapters = [f"{c['at']} {c['title']}" for c in tl["chapters"]]
    desc = "\n\n".join([*paras, *yt.get("notes", []), "Chapters\n" + "\n".join(chapters),
                         "\n".join(f"{k}: {u}" for k, u in links)])
    title = yt["title"]
    if len(title) > 100:
        raise SystemExit(f"the YouTube title is {len(title)} characters; the limit is 100")
    return ("# YouTube upload\n\nGenerated by `demo/build.py` from `demo/storyboard.json` and the timeline of "
            f"`demo/demo-final.mp4` ({clock(tl['total_s'])}); do not edit. The description's sentences are the narration's own, "
            "so its numbers are the ones the build filled in from files. Upload `demo/demo-final.mp4` with `demo/captions.srt` "
            "as the subtitle file.\n\n"
            f"## Title\n\n{title}\n\n## Description\n\n```text\n{desc}\n```\n\n"
            "## Chapters\n\n" + "\n".join(f"- {c}" for c in chapters) + "\n\n"
            "## Tags\n\n" + ", ".join(yt.get("tags", [])) + "\n")
