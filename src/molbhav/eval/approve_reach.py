"""Approve and Reject must be reachable in every approval state at phone, tablet and desktop widths.

    uv run python -m molbhav.eval.approve_reach [--sizes 390x844,700x900,1440x900] [--out DIR]

Why: on 2026-12-15 an approval-hero change pushed Approve and Reject off-screen at 700 px and
two review sweeps (screenshots and a contrast/name/overflow audit) did not notice. This check runs ship's
`demo/review_states.py` unchanged (same staged states, offline, no SIE or model) and swaps its per-state overflow probe for one that
also looks at every Approve / Reject button: a button in the fixed `#pobar` must be fully inside the viewport, and every such
button, after scrolling it into view, must be the topmost element at its centre (not covered) and not zero-sized.
Findings print as `REACH <state> <width>px: ...`; the exit code is 1 when there is any, and `reach.txt` in --out lists them.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SIZES = "390x844,700x900,1440x900"

REACH_JS = r"""(()=>{const out=[],W=innerWidth,H=innerHeight;
 const name=e=>(e.getAttribute('aria-label')||e.textContent||'').trim().replace(/\s+/g,' ').slice(0,24);
 const isAct=e=>/^(✓\s*)?Approve/i.test(e.textContent.trim())||/^(✕\s*)?Reject/i.test(e.textContent.trim())||/(Approve|Reject) this purchase/i.test(e.getAttribute('aria-label')||'');
 const btns=[...document.querySelectorAll('button,[role=button],a.btn')].filter(e=>isAct(e)&&!e.disabled&&e.getAttribute('aria-disabled')!=='true');
 const bar=document.querySelector('#pobar');
 const barOn=bar&&bar.getBoundingClientRect().height>2;
 if(barOn&&!btns.some(e=>bar.contains(e)&&/approve/i.test(e.textContent)))out.push('#pobar has no Approve button');
 for(const e of btns){let r=e.getBoundingClientRect();
  if(r.width<2||r.height<2||!e.offsetParent&&getComputedStyle(e).position!=='fixed')continue;  // not rendered: this is not an approval state
  if(getComputedStyle(e).visibility==='hidden')continue;
  const inBar=bar&&bar.contains(e);
  if(inBar&&(r.left<-1||r.top<-1||r.right>W+1||r.bottom>H+1))out.push(name(e)+': outside the viewport '+[r.left,r.top,r.right,r.bottom].map(Math.round).join(','));
  if(!inBar)e.scrollIntoView({block:'center'});r=e.getBoundingClientRect();
  const x=r.left+r.width/2,y=r.top+r.height/2;
  if(x<0||y<0||x>W||y>H){out.push(name(e)+': centre off-screen after scrolling '+Math.round(x)+','+Math.round(y));continue}
  const t=document.elementFromPoint(x,y);
  if(t&&!inBar&&t.closest('.pop,.drawer,[role=dialog]'))continue;  // an open drawer or popover over a card's own buttons is on purpose
  if(!t||!(e===t||e.contains(t)))out.push(name(e)+': covered by '+(t?(t.id?'#'+t.id:t.tagName.toLowerCase()+'.'+String(t.className).split(' ')[0]):'nothing')+' (button in '+(e.closest('[id]')||{}).id+')')}
 window.scrollTo(0,0);
 return out.map(s=>'REACH:'+s).join(' | ')})()"""


def _load_review():
    spec = importlib.util.spec_from_file_location("review_states", ROOT / "demo/review_states.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["review_states"] = mod
    spec.loader.exec_module(mod)
    return mod


def run(sizes: str, out: Path, only: str = "") -> list[str]:
    """Run the staged states and return the REACH finding lines (empty: every approval control is reachable)."""
    rs = _load_review()
    # review_states formats OVERFLOW_JS with `% width`; give it a format string that ignores the width and runs our probe
    rs.OVERFLOW_JS = "(()=>{const _w=%d;return " + REACH_JS.replace("%", "%%") + "})()"
    out.mkdir(parents=True, exist_ok=True)
    argv = ["--sizes", sizes, "--out", str(out / "shots")]
    if only:
        argv += ["--only", only]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rs.main(argv)
    text = buf.getvalue()
    found = [ln.strip() for ln in text.splitlines() if "REACH:" in ln]
    states = [ln.split()[1] for ln in text.splitlines() if ln.startswith("ok ")]
    lines = [re.sub(r"^overflow ", "REACH ", ln).replace("REACH:", "") for ln in found]
    (out / "reach.txt").write_text(f"states swept: {len(states)}; sizes: {sizes}\nfindings: {len(lines)}\n" + "\n".join(lines) + "\n")
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--sizes", default=DEFAULT_SIZES)
    ap.add_argument("--out", default=str(ROOT / "demo/out/ui-review/approve-reach"))
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    lines = run(a.sizes, Path(a.out), a.only)
    print("\n".join(lines) or "approve/reach: every Approve and Reject is inside the viewport and uncovered")
    return 1 if lines else 0


if __name__ == "__main__":
    raise SystemExit(main())
