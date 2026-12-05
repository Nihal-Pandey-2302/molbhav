// The recording stage: added to every page of the video by demo/record_all.py (before the page's own scripts).
// It draws the frame around the content: a header with the scene label and the SIE model tag, the caption strip,
// a veil for fades, and the highlight (rings, dimming of the rest). Nothing here runs on a timer: the recorder
// sets every value per frame with __stage.set(), so capture speed cannot change what a frame shows.
(() => {
const TOP = 48, BOTTOM = 112, W = () => innerWidth, H = () => innerHeight;
const CSS = `
:root{--stage-top:${TOP}px;--stage-bottom:${BOTTOM}px}
*,*::before,*::after{transition:none!important;animation:none!important;scroll-behavior:auto!important;caret-color:transparent!important}
#st-head,#st-cap,#st-veil,#st-dim,#st-card,.st-ring,.st-lab{position:fixed;pointer-events:none;box-sizing:border-box;font-family:"Noto Sans","Noto Sans Devanagari",sans-serif}
#st-head{left:0;top:0;right:0;height:${TOP}px;z-index:100;background:#111b21;border-bottom:1px solid #222d34;display:flex;align-items:center;gap:12px;padding:0 40px;color:#e9edef;font-size:18px;line-height:1}
#st-head .brand{font-weight:700;letter-spacing:.01em}#st-head .dot{width:9px;height:9px;border-radius:50%;background:#25d366}
#st-head .sep{color:#3b4a54}#st-head .label{color:#c6d0d6;font-weight:500}
#st-tag{margin-left:auto;font-size:15px;font-weight:600;color:#25d366;border:1px solid #1f7a45;border-radius:999px;padding:6px 14px;background:#0b141a;white-space:nowrap}
#st-tag:empty{display:none}
#st-cap{left:0;right:0;bottom:0;height:${BOTTOM}px;z-index:100;background:#05090c;border-top:1px solid #222d34;display:flex;flex-direction:column;align-items:center;justify-content:center;color:#fff;font-size:26px;line-height:36px;font-weight:500;text-align:center;padding:0 60px}
#st-cap div{white-space:nowrap}
#st-veil{left:0;right:0;top:${TOP}px;bottom:${BOTTOM}px;z-index:90;background:#0b141a;opacity:0}
#st-dim{left:0;right:0;top:${TOP}px;bottom:${BOTTOM}px;z-index:70;background:#05090c;opacity:0}
.st-ring{z-index:80;border:3px solid #ffd24a;border-radius:10px;box-shadow:0 0 0 1px rgba(0,0,0,.55),0 0 18px rgba(255,210,74,.35)}
.st-lab{z-index:81;background:#ffd24a;color:#111;font-size:15px;font-weight:700;line-height:1;padding:5px 9px;border-radius:6px;white-space:nowrap}
#st-card{z-index:75;right:40px;top:${TOP + 76}px;width:372px;background:#111b21;border:1px solid #2a3942;border-radius:12px;padding:16px 18px;color:#e9edef;font-size:17px;line-height:1.4;opacity:0}
#st-card h4{margin:0 0 10px;font-size:15px;font-weight:600;color:#8696a0;text-transform:uppercase;letter-spacing:.05em}
#st-card .row{display:flex;justify-content:space-between;gap:16px;padding:5px 0;border-top:1px solid #222d34}
#st-card .row:first-of-type{border-top:0}#st-card .row b{font-weight:700;white-space:nowrap}
#st-card .src{margin-top:10px;font-size:15px;color:#8696a0;overflow-wrap:anywhere}
html.st-card-on.rec section>*,html.st-card-on.rec section>.b{margin-left:0;max-width:770px}
`;
let head, tag, label, cap, veil, dim, card, rings = [], labs = [], cur = {hl: [], ring: 0, dim: 0};

function build() {
  const st = document.createElement('style'); st.textContent = CSS; document.head.append(st);
  const mk = (id, html) => { const d = document.createElement('div'); d.id = id; d.innerHTML = html || ''; document.body.append(d); return d; };
  head = mk('st-head', '<span class="dot"></span><span class="brand">Molbhav</span><span class="sep">·</span><span class="label"></span><span id="st-tag"></span>');
  label = head.querySelector('.label'); tag = head.querySelector('#st-tag');
  cap = mk('st-cap'); veil = mk('st-veil'); dim = mk('st-dim'); card = mk('st-card');
  veil.style.opacity = 1;
}

// ---- locating what a shot points at
function visible(e) { return !!(e && e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden'); }
function textRange(root, text, whole) {
  const want = text.toLowerCase(), w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = w.nextNode())) {
    const s = n.nodeValue, i = s.toLowerCase().indexOf(want);
    if (i < 0 || !visible(n.parentElement)) continue;
    let a = i, b = i + text.length;
    if (whole) { a = s.lastIndexOf('\n', i) + 1; const e = s.indexOf('\n', b); b = e < 0 ? s.length : e;
      while (a < b && /\s/.test(s[a])) a++; while (b > a && /\s/.test(s[b - 1])) b--; }
    const r = document.createRange(); r.setStart(n, a); r.setEnd(n, b); return r;
  }
  return null;
}
function union(rects) {
  rects = rects.filter(r => r.width > 0 && r.height > 0);
  if (!rects.length) return null;
  const x0 = Math.min(...rects.map(r => r.left)), y0 = Math.min(...rects.map(r => r.top));
  const x1 = Math.max(...rects.map(r => r.right)), y1 = Math.max(...rects.map(r => r.bottom));
  return {left: x0, top: y0, right: x1, bottom: y1, width: x1 - x0, height: y1 - y0};
}
// A locator is {sel, nth?, text?, line?, label?}: the elements matching `sel` (all of them, or the nth), or the
// text `text` inside them (`line`, the default: the whole line that contains it). Returns the box to ring, its text, and the elements it lives in.
function locate(loc) {
  let els = [...document.querySelectorAll(loc.sel)].filter(visible);
  if (loc.nth !== undefined) els = els.slice(loc.nth).slice(0, 1);  // nth: 0 the first match, -1 the last
  if (!els.length) return null;
  if (loc.text) {
    for (const e of els) { const r = textRange(e, loc.text, loc.line !== false);
      if (r) return {rect: union([...r.getClientRects()]), text: r.toString(), els: [r.startContainer.parentElement], font: [r.startContainer.parentElement]}; }
    return null;
  }
  const text = els.map(e => (e.innerText || '') + ' ' + [e, ...e.querySelectorAll('img')].filter(i => i.tagName === 'IMG').map(i => i.alt).join(' ')).join('\n');
  return {rect: union(els.map(e => e.getBoundingClientRect())), text, els, font: els};
}
function scroller(e) {
  for (let p = e.parentElement; p && p !== document.documentElement; p = p.parentElement) {
    const o = getComputedStyle(p).overflowY;
    if ((o === 'auto' || o === 'scroll' || o === 'hidden') && p.scrollHeight > p.clientHeight + 1 && p !== document.body) return p;
  }
  return null;
}
function minFont(els) {
  let min = Infinity, where = '';
  for (const e of els) {
    const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT); let n, any = false;
    while ((n = w.nextNode())) { if (!n.nodeValue.trim() || !visible(n.parentElement)) continue; any = true;
      const f = parseFloat(getComputedStyle(n.parentElement).fontSize); if (f < min) { min = f; where = n.nodeValue.trim().slice(0, 40); } }
    if (!any) { const f = parseFloat(getComputedStyle(e).fontSize); if (f < min) { min = f; where = '<' + e.tagName.toLowerCase() + '>'; } }
  }
  return {min, where};
}

// space between a target and its ring: a line of text gets a tight ring so that it does not touch its neighbours
const padOf = loc => loc.pad !== undefined ? loc.pad : loc.text ? 4 : 7;

// ---- drawing
function draw() {
  const found = cur.hl.map(locate), quiet = cur.quiet;
  while (rings.length < found.length) { const r = document.createElement('div'); r.className = 'st-ring'; document.body.append(r); rings.push(r);
    const l = document.createElement('div'); l.className = 'st-lab'; document.body.append(l); labs.push(l); }
  const holes = [];
  rings.forEach((r, i) => {
    const f = found[i], l = labs[i];
    if (!f || !f.rect || quiet || cur.ring <= 0) { r.style.display = 'none'; l.style.display = 'none'; return; }
    const p = padOf(cur.hl[i]), b = f.rect;
    Object.assign(r.style, {display: 'block', left: (b.left - p) + 'px', top: (b.top - p) + 'px', width: (b.width + 2 * p) + 'px', height: (b.height + 2 * p) + 'px', opacity: cur.ring});
    holes.push([b.left - p, b.top - p, b.width + 2 * p, b.height + 2 * p]);
    const text = cur.hl[i].label;
    if (text) { l.textContent = text; const side = cur.hl[i].side === 'right';  // beside the ring, or above its left corner
      Object.assign(l.style, {display: 'block', left: (side ? b.right + p + 8 : b.left - p) + 'px', top: (side ? b.top + b.height / 2 - 13 : b.top - p - 29) + 'px', opacity: cur.ring}); } else l.style.display = 'none';
  });
  // dim everything in the content area except the ringed boxes (one overlay, holes cut with an even-odd path)
  const top = TOP, hgt = H() - TOP - BOTTOM;
  if (holes.length && cur.dim > 0 && !quiet) {
    let d = `M0 0H${W()}V${hgt}H0Z`;
    for (const [x, y, w, h] of holes) d += `M${x} ${y - top}h${w}v${h}h${-w}Z`;
    dim.style.clipPath = `path(evenodd,"${d}")`; dim.style.opacity = cur.dim;
  } else dim.style.opacity = 0;
}

window.__stage = {
  TOP, BOTTOM,
  // every value a frame needs; called once per changed frame
  set(s) {
    if (!head) build();
    if ('label' in s) label.textContent = s.label || '';
    if ('tag' in s) tag.textContent = s.tag || '';
    if ('cap' in s) cap.replaceChildren(...(s.cap || []).map(t => { const d = document.createElement('div'); d.textContent = t; return d; }));
    if ('veil' in s) veil.style.opacity = s.veil;
    if ('card' in s) {
      document.documentElement.classList.toggle('st-card-on', !!s.card);
      if (s.card) { const c = s.card; card.innerHTML = ''; const h = document.createElement('h4'); h.textContent = c.title || ''; card.append(h);
        for (const [k, v] of c.rows || []) { const r = document.createElement('div'); r.className = 'row'; const a = document.createElement('span'); a.textContent = k; const b = document.createElement('b'); b.textContent = v; r.append(a, b); card.append(r); }
        if (c.source) { const x = document.createElement('div'); x.className = 'src';  // a path may wrap after a slash
          c.source.split('/').forEach((part, i, a) => x.append(part + (i < a.length - 1 ? '/' : ''), document.createElement('wbr'))); card.append(x); } }
    }
    if ('cardA' in s) card.style.opacity = s.cardA;
    for (const [name, p] of Object.entries(s.anim || {})) this.anim(name, p);
    for (const sc of s.scroll || []) { const e = document.querySelector(`[data-st-scroll="${sc.id}"]`); if (e) e.scrollTop = sc.top; }
    if ('hl' in s) cur.hl = s.hl || [];
    if ('quiet' in s) cur.quiet = !!s.quiet;
    if ('ring' in s) cur.ring = s.ring;
    if ('dim' in s) cur.dim = s.dim;
    draw();
    return true;
  },
  // a named reveal at progress p (0..1): the page's own handler first, then the default (fade, optional rise)
  anim(name, p) {
    if (window.__page && __page.anim && __page.anim(name, p) === true) return;
    for (const e of document.querySelectorAll(`[data-anim="${name}"]`)) {
      if (e.dataset.flow !== undefined) e.style.display = p > 0 ? '' : 'none';
      e.style.opacity = p;
      if (e.dataset.rise !== undefined) e.style.transform = `translateY(${(1 - p) * +(e.dataset.rise || 18)}px)`;
    }
  },
  // where to scroll so the shot's targets are in view: in the middle of their pane, or (mode 'min', for a
  // thread or a terminal that grows downwards) moved only as far as needed
  plan(locs, mode) {
    const found = locs.map(locate).filter(f => f && f.rect);
    if (!found.length) return null;
    const sc = scroller(found[0].els[0]);
    if (!sc) return null;
    const mine = found.filter(f => scroller(f.els[0]) === sc), u = union(mine.map(f => f.rect));
    const box = sc.getBoundingClientRect(), top = Math.max(box.top, TOP), bottom = Math.min(box.bottom, H() - BOTTOM), room = bottom - top;
    const y = u.top - top + sc.scrollTop;  // the targets' top in the pane's scroll coordinates
    let to = u.height + 40 <= room ? y - (room - u.height) / 2 : y - 20;
    if (mode === 'min') {
      const above = (locs.some(l => l.label && l.side !== 'right') ? 30 : 0) + 20, below = 20;
      const lo = y + u.height + below - room, hi = y - above;  // scroll positions that show the bottom, the top
      to = lo <= hi ? Math.min(Math.max(sc.scrollTop, lo), hi) : hi;
    }
    to = Math.round(Math.max(0, Math.min(to, sc.scrollHeight - sc.clientHeight)));
    if (!sc.dataset.stScroll) sc.dataset.stScroll = 's' + (document.querySelectorAll('[data-st-scroll]').length + 1);
    return {id: sc.dataset.stScroll, from: Math.round(sc.scrollTop), to};
  },
  // the check run in the middle of every beat: the ringed thing is there, fully in view above the caption
  // strip, in type of at least `minPx`, and it shows the strings the sentence relies on
  check(expect, minPx, ids) {
    const out = {ok: true, problems: [], targets: []};
    const bad = m => { out.ok = false; out.problems.push(m); };
    const found = cur.hl.map(locate);
    if (!cur.hl.length) bad('no highlighted element');
    let all = '';
    found.forEach((f, i) => {
      const name = cur.hl[i].sel + (cur.hl[i].text ? ' :: ' + cur.hl[i].text : '');
      if (!f || !f.rect) { bad('not found: ' + name); return; }
      const r = f.rect, pad = cur.quiet ? 0 : padOf(cur.hl[i]);
      if (r.left - pad < 0 || r.right + pad > W() || r.top - pad < TOP || r.bottom + pad > H() - BOTTOM) bad(`outside the frame above the caption strip: ${name} [${Math.round(r.left)},${Math.round(r.top)},${Math.round(r.right)},${Math.round(r.bottom)}]`);
      for (const e of f.els) for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) {
        const o = getComputedStyle(p).overflowY; if (o === 'visible') continue;
        const b = p.getBoundingClientRect(); if (r.top < b.top - 1 || r.bottom > b.bottom + 1 || r.left < b.left - 1 || r.right > b.right + 1) { bad('clipped by its pane: ' + name); break; }
      }
      const mf = minFont(f.font);
      if (mf.min < minPx) bad(`type ${mf.min}px under ${minPx}px in ${name} ("${mf.where}")`);
      if (parseFloat(getComputedStyle(f.els[0]).opacity) < 1) bad('not fully shown yet: ' + name);
      all += '\n' + f.text;
      out.targets.push({sel: name, rect: [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)], font: mf.min});
    });
    const flat = all.replace(/\s+/g, ' ');
    for (const x of expect || []) if (!flat.includes(x.replace(/\s+/g, ' '))) bad('expected text not in the highlighted element: ' + x);
    if (!cur.quiet && cur.hl.length && cur.ring < 1) bad('highlight still fading in (ring ' + cur.ring + ')');
    if (parseFloat(veil.style.opacity || 0) > 0) bad('content still veiled');
    // the SIE tag must name a model that this page names (the run's own screen, any pane of it, or the session log)
    const page = [...document.body.children].filter(e => !/^st-/.test(e.id) && !/^st-/.test(e.className)).map(e => e.textContent || '').join('\n');
    for (const id of ids || []) if (!page.includes(id)) bad('SIE tag names a model the page does not name: ' + id);
    const capBox = cap.getBoundingClientRect(), capFont = parseFloat(getComputedStyle(cap).fontSize);
    for (const d of cap.children) { const b = d.getBoundingClientRect(); if (b.left < 8 || b.right > W() - 8) bad('caption line wider than the frame: ' + d.textContent); }
    if (cap.children.length > 2) bad('caption has more than two lines');
    out.caption = [...cap.children].map(d => d.textContent); out.captionFont = capFont; out.captionTop = Math.round(capBox.top);
    out.tag = tag.textContent;
    return out;
  },
};
document.addEventListener('DOMContentLoaded', () => { if (!head) build(); });
})();
