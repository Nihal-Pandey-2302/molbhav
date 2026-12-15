from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _load(path: str | None, fallback):
    p = Path(path) if path else None
    if p and p.exists():
        return json.loads(p.read_text())
    return fallback


def _serve(a: argparse.Namespace) -> int:
    from molbhav.store.store import default_path
    from molbhav.ui import fixture
    from molbhav.ui.server import serve

    db = a.db or default_path()
    buyer = _load(a.buyer or str(ROOT / "world/buyer.json"), fixture.BUYER)
    cat = _load(a.catalogue or str(ROOT / "world/catalogue.json"), fixture.CATALOGUE)
    if isinstance(cat, dict):
        cat = cat.get("items", [])
    serve(db, buyer, cat, ROOT, a.run, a.port, (Path(db).resolve().parent / "media",), host=a.host)
    return 0


def _fixture(a: argparse.Namespace) -> int:
    from molbhav.ui import fixture

    run = fixture.build(a.db)
    fixture.media(a.db)
    print(f"fixture run {run} in {a.db}; serve with: uv run molbhav ui serve --db {a.db} --run {run}\n"
          f"then open http://127.0.0.1:8765/console?run={run}")
    return 0


def _demo(a: argparse.Namespace) -> int:
    from molbhav.ui.demo import build

    return build(Path(a.storyboard), Path(a.out), strict=not a.allow_problems)


def _export(a: argparse.Namespace) -> int:
    from molbhav.ui.export import export

    ids = export(Path(a.out))
    print(f"static replay of {', '.join(ids)} written to {a.out}")
    return 0


def _deck_finals(a: argparse.Namespace) -> int:
    from molbhav.ui.deck_finals import build

    index, open_slots = build(Path(a.out), Path(a.pdf) if a.pdf else None)
    print(f"finals deck written to {index}; {len(open_slots)} number slots still open (see placeholders.json)")
    return 0


def _deck(a: argparse.Namespace) -> int:
    from molbhav.ui.deck import build

    index = build(Path(a.out), None if a.no_pdf else Path(a.pdf), refresh_shot=a.refresh_shot)
    print(f"deck written to {index}" + ("" if a.no_pdf else f" and {a.pdf}"))
    return 0


def _readme(a: argparse.Namespace) -> int:
    from molbhav.ui.readme import inputs, not_committed, update

    if a.list_inputs:
        for f in inputs():
            print(f.relative_to(ROOT).as_posix() if f.is_relative_to(ROOT) else f)
        return 0
    ok = update(Path(a.readme), check=a.check)
    code = 0
    if a.check:
        bad = not_committed()
        if bad:
            print("the README reads files a clean clone would not have; commit them:")
            for b in bad:
                print(f"  - {b}")
            code = 1
        if not ok:
            print("README generated blocks are stale; run `molbhav ui readme`")
            code = 1
        if code == 0:
            print("README generated blocks are current")
    return code


def _public(a: argparse.Namespace) -> int:
    from molbhav.ui.public import serve

    if not a.run and not a.follow:
        raise SystemExit("give --run <run_id> or --follow")
    serve(a.run, a.upstream, a.port, a.rate, a.posts, follow=a.follow, budget_usd=a.budget_usd, hours=a.hours)
    return 0


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("ui", help="the owner's screen")
    s = p.add_subparsers(dest="ui_cmd", required=True)
    v = s.add_parser("serve", help="serve the screen on 127.0.0.1")
    v.add_argument("--db")
    v.add_argument("--run")
    v.add_argument("--buyer")
    v.add_argument("--catalogue")
    v.add_argument("--port", type=int, default=8765)
    v.add_argument("--host", default="127.0.0.1",
                   help="127.0.0.1 (default) or 0.0.0.0 so judges' phones on the same Wi-Fi can open /judge")
    v.set_defaults(func=_serve)
    g = s.add_parser("public", help="guard that passes only one negotiation's supplier side (no tunnel is started)")
    g.add_argument("--run", help="pin one negotiation")
    g.add_argument("--follow", action="store_true", help="pass whichever live negotiation is running (final day)")
    g.add_argument("--budget-usd", type=float, default=10.0,
                   help="frontier spend the public link may cause; sets the session's message cap")
    g.add_argument("--hours", type=float, default=8.0, help="the link's code expires after this long")
    g.add_argument("--upstream", type=int, default=8765, help="port of `molbhav ui serve`")
    g.add_argument("--port", type=int, default=8780)
    g.add_argument("--rate", type=int, default=40, help="requests per 10 s per client")
    g.add_argument("--posts", type=int, default=12, help="messages and uploads per minute per client")
    g.set_defaults(func=_public)
    f = s.add_parser("fixture", help="write a fake run for trying the screen")
    f.add_argument("--db", default=str(Path(tempfile.gettempdir()) / "molbhav-ui-fixture" / "fixture.db"))
    f.set_defaults(func=_fixture)
    d = s.add_parser("demo", help="check demo/storyboard.json against the run folders it quotes; print problems")
    d.add_argument("--storyboard", default="demo/storyboard.json")
    d.add_argument("--out", default="demo/out")
    d.add_argument("--allow-problems", action="store_true")
    d.set_defaults(func=_demo)
    e = s.add_parser("export", help="write a static, read-only replay of the recorded demo runs")
    e.add_argument("--out", default="docs/site")
    e.set_defaults(func=_export)
    k = s.add_parser("deck", help="the pitch deck: HTML slides from bench/results, printed to PDF")
    k.add_argument("--out", default="docs/deck")
    k.add_argument("--pdf", default="docs/molbhav-deck.pdf")
    k.add_argument("--no-pdf", action="store_true")
    k.add_argument("--refresh-shot", action="store_true", help="make the screen image again from demo/deck-still.png")
    k.set_defaults(func=_deck)
    kf = s.add_parser("deck-finals", help="the finals deck (draft): console design, numbers as slots until freeze 2")
    kf.add_argument("--out", default="docs/deck-finals")
    kf.add_argument("--pdf", default=None)
    kf.set_defaults(func=_deck_finals)
    r = s.add_parser("readme", help="refresh the README's generated result blocks")
    r.add_argument("--readme", default="README.md")
    r.add_argument("--check", action="store_true",
                   help="exit 1 if blocks are stale or read files that are not committed")
    r.add_argument("--list-inputs", action="store_true", help="print every file the generated blocks read")
    r.set_defaults(func=_readme)
    from molbhav.ui import replay

    replay.register(s)
