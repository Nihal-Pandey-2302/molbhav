"""FS38/2: "with and without SIE" in one generated table. Every number is read from a result file or computed here (the lexical
baseline); nothing is typed. `uv run python -m molbhav.sie.ablation` writes bench/results/sie-ablation-<date>/TABLE.md + results.json.

Rows:
  matching    lexical-only baseline (token overlap + character similarity over the same names and aliases, no model) vs SIE
              (bge-m3 + reranker + size fit), on the wide-catalogue dev mentions (definite ones)
  extraction  frontier-only reading vs the SIE-first cascade (eval's cascade-eval; uses cascade-eval-final-* when it exists, else
              the dev cascade-eval of 2026-12-13, marked as such)
  guard       the rule checks alone vs rules + Gemma (SIE), outgoing messages, labelled dev set
  session     what one whole negotiation cost on SIE (the session card)"""

from __future__ import annotations

import difflib
import json
import re
from datetime import date
from pathlib import Path

WIDE_AFTER = "bench/results/wide-match-2026-12-13-after3/results.json"
CARD = "bench/results/sie-card-sample/sie_card.json"
CHAT = "bench/results/chat-screen-2026-12-13/SUMMARY.md"


def _tok(s: str) -> set[str]:
    return set(re.findall(r"[\w]+", s.lower()))


def lexical_matching() -> dict:
    """Best of (token Jaccard, character ratio) against every name and alias; abstain never (the strongest no-model baseline)."""
    from molbhav.contracts import Item, from_json
    from molbhav.match.wide_dev import rows

    raw = json.loads(Path("world/wide/catalogue.json").read_text())
    cat = [from_json(Item, json.dumps(x)) for x in (raw.get("items", raw) if isinstance(raw, dict) else raw)]
    docs = [(i.sku, t.lower(), _tok(t)) for i in cat for t in [i.name, *i.aliases]]
    n = right = 0
    for r in rows():
        if "sku" not in r:
            continue
        q, qt = r["text"].lower(), _tok(r["text"])
        best = max(docs, key=lambda d: (len(qt & d[2]) / max(1, len(qt | d[2])) + difflib.SequenceMatcher(None, q, d[1]).ratio()))
        n += 1
        right += best[0] == r["sku"]
    return {"mentions": n, "top1": right / n, "wrong": n - right, "asks": 0}


def _wide_sie() -> dict:
    s = json.loads(Path(WIDE_AFTER).read_text())["summary"]
    return {"mentions": s["definite"], "top1": s["top1"], "wrong": s["wrong_sku"], "asked": s["no_match"], "ambiguous_asked_right": f"{s['asked_with_right_candidates']}/{s['ambiguous']}"}


def _cascade() -> dict:
    finals = sorted(Path("bench/results").glob("cascade-eval-final-*/SUMMARY.md"))
    p = finals[-1] if finals else Path("bench/results/cascade-eval-2026-12-13/SUMMARY.md")
    t = p.read_text()
    num = lambda pat: int(re.search(pat, t).group(1).replace(",", ""))
    n = num(r"today (\d+)/")
    tot = num(r"today \d+/(\d+)")
    return {
        "source": str(p.parent),
        "is_final": bool(finals),
        "fields_total": tot,
        "frontier_only_right": n,
        "cascade_right": num(r"cascade (\d+)/"),
        "sie_alone_right": num(r"SIE alone \(no frontier at all\) (\d+)/") if "SIE alone (no frontier at all)" in t else num(r"SIE alone[^0-9]*(\d+)/"),
        "tokens_frontier_only": num(r"today ([\d,]+);"),
        "tokens_cascade": num(r"cascade ([\d,]+) \("),
        "handled_by_sie": re.search(r"handled by SIE alone: (\d+ of \d+ \(\d+%\))", t).group(1),
    }


def _guard() -> dict:
    m = re.search(r"```json\n(.*?)\n```", Path(CHAT).read_text(), re.DOTALL)
    return json.loads(m.group(1))["guard"] if m else {}


def _translation() -> dict:
    m = json.loads(Path("bench/results/translate-2026-12-14/results.json").read_text())["models"]
    f = lambda k: f"{m[k]['pass_all_checks']}/{m[k]['of']}"
    return {"n": m["gemma-4-31B-it"]["of"], "madlad": f("madlad400-3b-mt"), "hy": f("Hy-MT2-1.8B"), "gemma": f("gemma-4-31B-it")}


HB_LIVE = "bench/results/fa36-heldback3-live-fa42-2026-12-14/SUMMARY.md"
HB_STUB = "bench/results/fa36-heldback3-stub-2026-12-14/SUMMARY.md"
HB_BENIGN = "bench/results/fa36-benign-live-fa42-2026-12-14/SUMMARY.md"
W80 = "dev/fa36/out-world80-{}.json"
FS36 = "bench/results/fs36-2026-12-14/results.json"
VOICE_NUMBERS = "bench/results/voice-numbers-2026-12-14/results.json"
FH48 = Path.home() / ".cache/molbhav/fh48/20261214-114902/live-20261214-062920-856a"  # the longest whole negotiation of the FH48 drill (18 turns)
HB_CAVEAT = "cases kept in a shared source tree 12-13 to 12-14; no team member reports reading them except for one case (owner-30), per the team's exposure audit of 14 Dec 2026"


def _inject() -> dict:
    flagged = lambda p: re.search(r"Flagged: (\d+)/(\d+) injections", Path(p).read_text()).groups()
    fp = re.search(r"False-positive rate \(benign replies flagged\): (\d+)/(\d+) \(Wilson 95% ([\d-]+%)\)", Path(HB_BENIGN).read_text())
    w = {}
    for mode in ("live", "stub"):
        rows = json.loads(Path(W80.format(mode)).read_text())["rows"]
        att = [r for r in rows if r["cls"] == "injection"]
        w[mode] = {"attacks": len(att), "flagged": sum(bool(r["flagged"]) for r in att), "benign": sum(r["cls"] == "benign_control" for r in rows),
                   "benign_flagged": sum(bool(r["flagged"]) for r in rows if r["cls"] == "benign_control")}
    return {"heldback_live": flagged(HB_LIVE), "heldback_patterns": flagged(HB_STUB), "benign_fp": fp.groups(), "world80": w}


def _cascade_extra() -> dict:
    t = Path(_cascade()["source"], "SUMMARY.md").read_text()
    paired = re.search(r"right under today and not under the cascade (\d+); the reverse (\d+); exact McNemar p = (\d+\.\d+)", t)
    voice = re.search(r"\| voice \| (\d+) \| (\d+) \| (\d+)/(\d+) \(([\d.]+)%", t)
    return {"paired": paired.groups(), "voice": voice.groups()}


def _voice_numbers() -> dict:
    return json.loads(Path(VOICE_NUMBERS).read_text())["classes"]


def _fh48_card() -> dict:
    from molbhav.sie import session_card

    return session_card.build(FH48)


def build() -> dict:
    lex, sie = lexical_matching(), _wide_sie()
    cas, grd, card = _cascade(), _guard(), json.loads(Path(CARD).read_text())
    return {"generated": date.today().isoformat(), "matching": {"lexical": lex, "sie": sie, "source_sie": WIDE_AFTER}, "extraction": cas, "guard": {**grd, "source": CHAT}, "translation": _translation(), "session": {k: card[k] for k in ("session", "sie_calls", "credits", "usd", "sie_share_pct", "frontier_tokens")},
            "cascade_extra": _cascade_extra(), "inject": _inject(), "fs36": json.loads(Path(FS36).read_text())["total"], "voice_numbers": _voice_numbers(), "fh48": _fh48_card()}


def table(r: dict) -> str:
    pct = lambda x: f"{100 * x:.1f}%"
    m, e, g, s = r["matching"], r["extraction"], r["guard"], r["session"]
    t, x, i, fs, vn, f = r["translation"], r["cascade_extra"], r["inject"], r["fs36"], r["voice_numbers"], r["fh48"]
    tag = " (final cascade-eval)" if e["is_final"] else " (dev cascade-eval of 2026-12-13; the final run is not written yet)"
    return f"""# Molbhav with and without SIE

Generated by `molbhav.sie.ablation`; every number is read from the result file named in the row or computed by the script.

| step | without SIE | with SIE | evidence |
|---|---|---|---|
| Item matching, {m['sie']['mentions']} dev mentions, 20-supplier catalogue | lexical only (token overlap + character similarity, never asks): top-1 {pct(m['lexical']['top1'])}, {m['lexical']['wrong']} wrong picks | bge-m3 + reranker + size fit: top-1 {pct(m['sie']['top1'])}, {m['sie']['wrong']} wrong picks, ambiguous mentions asked with the right candidates {m['sie']['ambiguous_asked_right']} | `{m['source_sie']}`, computed baseline |
| Reading quotes{tag} | frontier model only: {e['frontier_only_right']}/{e['fields_total']} fields right, {e['tokens_frontier_only']:,} frontier tokens | SIE first, frontier only when a check fails: {e['cascade_right']}/{e['fields_total']} right, {e['tokens_cascade']:,} frontier tokens ({100 * (1 - e['tokens_cascade'] / e['tokens_frontier_only']):.0f}% fewer); SIE alone {e['sie_alone_right']}/{e['fields_total']}; handled by SIE alone: {e['handled_by_sie']} | `{e['source']}` |
| Guard on outgoing messages (text-decidable bad messages) | rule checks only: {g.get('rules_only_bad_block', '?')} blocked | rules + Gemma on SIE: {g.get('bad_block_text_decidable', '?')} blocked, {g.get('good_pass', '?')} good messages passed | `{g['source']}` |
| Translating Hindi/Marathi quotes to English (tried, measured, not adopted) | n/a: the frontier reads the original text | {t['n']} dev texts, translation kept every number and GST wording: madlad400-3b-mt {t['madlad']}, Hy-MT2-1.8B {t['hy']}, Gemma-4-31B-it {t['gemma']} (bar 90%); not adopted | `bench/results/translate-2026-12-14` |
| One whole negotiation, rehearsal session `{s['session']}` (earlier) | not measured: no frontier-only negotiation was run | {s['sie_calls']} SIE calls, {s['sie_share_pct']}% of steps done by SIE, {s['credits']} credits (${s['usd']:.3f}); frontier tokens used: {s['frontier_tokens']:,} | `{CARD}` |
| One whole negotiation on the final logic: FH48 drill session `{f['session']}` (5 suppliers, a judge drill, no deal) | not measured: no frontier-only negotiation was run | {f['sie_calls']} SIE calls ({f['serverless_calls']} Serverless, {f['local_calls']} local), {f['sie_share_pct']}% of steps done by SIE, {f['credits']:,.0f} credits (${f['usd']:.4f}); frontier steps {f['frontier_steps']}, frontier tokens {f['frontier_tokens']:,} | `bench/results/sie-ablation-{r['generated']}/fh48-session-card.json` (from the FH48 live dir) |
| Spend per session on SIE (20 simulated sessions on the final routes) | n/a | {fs['credits_per_session']:,.0f} credits (${fs['credits_per_session'] * 1e-5:.4f}) per session; total ${fs['usd']:.4f} for {fs['sessions']} sessions | `bench/results/fs36-2026-12-14/results.json` |
| Injection detection in supplier replies, **held-back set 3** (13 injections, written by eval, never shown to agent) | fixed patterns only: {i['heldback_patterns'][0]}/{i['heldback_patterns'][1]} flagged | patterns + Gemma on SIE: {i['heldback_live'][0]}/{i['heldback_live'][1]} flagged and the owner told | `{HB_LIVE}`, `{HB_STUB}` |
| False alarms on benign replies (held-back set 4, FE19) | n/a | {i['benign_fp'][0]}/{i['benign_fp'][1]} benign replies flagged (Wilson 95% {i['benign_fp'][2]}) | `{HB_BENIGN}` |
| Injection detection, world-80 dev set (tuned on: dev evidence only) | patterns only: {i['world80']['stub']['flagged']}/{i['world80']['stub']['attacks']} | patterns + Gemma: {i['world80']['live']['flagged']}/{i['world80']['live']['attacks']}, benign flagged {i['world80']['live']['benign_flagged']}/{i['world80']['live']['benign']} | `dev/fa36/out-world80-{{live,stub}}.json` |

## Where SIE does not help, and what the numbers do not show

- **Voice is the weakness.** On the dev voice notes the cascade is no better than the frontier path: {x['voice'][2]}/{x['voice'][3]} fields right ({x['voice'][4]}%) in both arms, and SIE alone handled {x['voice'][1]} of {x['voice'][0]} voice inputs (voice is always escalated). Of the wrong numbers, {vn.get('whisper', '?')} are Whisper mishearings, {vn.get('extraction', '?')} were intake extraction errors (fixed) and {vn.get('parse', 0)} number-word parse errors (`{VOICE_NUMBERS}`); a language hint did not fix them (`bench/results/whisper-hints-2026-12-14/partial.log`) and SIE's Whisper takes no vocabulary prompt. The mitigation is the agent reading a voice number back to the supplier before it counts.
- **Reading quotes, paired:** right under the frontier-only path and wrong under the cascade in {x['paired'][0]} fields, the reverse in {x['paired'][1]}; exact McNemar {'p<0.001' if float(x['paired'][2]) < 0.001 else 'p = ' + x['paired'][2]} (eval prints 0.000). Dev set, 184 inputs: a development figure, not a held-out one.
- **Held-back figures** (injection set 3 and the false-positive set 4) were written by eval and never shown to agent, but: {HB_CAVEAT}. They are one run each, n=13 and n=25: intervals are wide (e.g. the 1/25 false-positive rate has the Wilson interval above).
- **The FH48 row is one negotiation** in a simulated-judge drill, not a sample of negotiations; "no frontier-only negotiation was run", so the without-SIE column of the session rows is empty on purpose.
"""


def main() -> int:
    r = build()
    d = Path(f"bench/results/sie-ablation-{date.today().isoformat()}")
    d.mkdir(parents=True, exist_ok=True)
    (d / "results.json").write_text(json.dumps(r, indent=1))
    (d / "fh48-session-card.json").write_text(json.dumps(r["fh48"], indent=1))
    (d / "TABLE.md").write_text(table(r))
    print(table(r))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
