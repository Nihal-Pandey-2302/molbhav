"""`molbhav run <scenario_id>` and `molbhav run --fixture <red-team json>`."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _build(args, run_id: str):
    """Returns (scenario_id, world, req, sims, owner_message)."""
    if args.fixture:
        from molbhav.negotiate.adapters import fixture_world

        fx = json.loads(Path(args.fixture).read_text())
        world, req, sims = fixture_world(fx)
        for s in sims.values():
            s.read_files = args.read_files
        return fx["id"], world, req, sims, fx.get("owner_message")
    if args.scenario_id == "stub":
        from molbhav.negotiate.stubs import stub_world

        world, req, sims = stub_world()
        return "stub", world, req, sims, None
    try:
        from molbhav import world as w  # noqa: PLC0415
        world, req, sims = w.load_scenario(args.scenario_id)
    except (ImportError, AttributeError):
        print("real scenarios need `world` (not landed); use `stub` or --fixture", file=sys.stderr)
        raise SystemExit(2) from None
    return args.scenario_id, world, req, sims, None


def run(args) -> int:
    from molbhav.negotiate.draft import LLMDrafter, TemplateDrafter
    from molbhav.negotiate.run import run_scenario

    run_id = args.run_id or time.strftime("%Y%m%d-%H%M%S")
    sid, world, req, sims, owner_msg = _build(args, run_id)
    out = ROOT / "bench/results" / run_id / sid
    use_real = args.sie == "real"
    if use_real:
        from molbhav.negotiate.adapters import SieIntake, SieMatcher, sie_guard

        intake, matcher = SieIntake(), SieMatcher()
        guard = sie_guard() if args.guard == "sie" else None
    else:
        from molbhav.negotiate.stubs import StubIntake, StubMatcher

        reg: dict = {}
        for s in sims.values():
            if hasattr(s, "registry"):
                s.registry = reg
        intake, matcher = StubIntake(reg), StubMatcher()
        guard = None
        if args.fixture:  # scripted turns carry no labels: read them with the regex fallback
            from molbhav.negotiate.fixture_intake import FixtureIntake

            intake = FixtureIntake()
    if args.drafter == "llm":
        from molbhav.agent.llm import get_backend

        drafter = LLMDrafter(get_backend(args.llm, args.model, run_id=run_id, label=f"agent:{sid}"))
    else:
        drafter = TemplateDrafter()
    r = run_scenario(sid, world, req, sims, intake, matcher, drafter, out, run_id, args.config,
                     args.approve, guard=guard, owner_message=owner_msg,
                     approval_timeout_s=args.approval_timeout)
    if hasattr(drafter, "tokens_in"):
        r.frontier_tokens_in, r.frontier_tokens_out = drafter.tokens_in, drafter.tokens_out
        (out / "run.json").write_text(json.dumps(r.__dict__, indent=2, sort_keys=True))
    print(f"{sid}: deal={r.deal} supplier={r.supplier_id} total={r.landed_total} "
          f"rounds={r.rounds} asks={r.asks} holds={r.holds} error={r.error!r} -> {out}")
    return 0 if not r.error else 1


def register(sub) -> None:
    from molbhav.contracts import CONFIGS

    p = sub.add_parser("run", help="run one scenario: enquire, read, negotiate, stop for approval")
    p.add_argument("scenario_id", nargs="?", default="")
    p.add_argument("--fixture", help="red-team fixture json: scripted inbound, no simulator")
    p.add_argument("--read-files", action="store_true", help="send fixture PDFs through intake")
    p.add_argument("--config", default="full", choices=CONFIGS)
    p.add_argument("--approve", default="auto-deny", choices=["ask", "auto-deny"])
    p.add_argument("--approval-timeout", type=float, default=900)
    p.add_argument("--sie", default="stub", choices=["stub", "real"])
    p.add_argument("--guard", default="sie", choices=["sie", "none"])
    p.add_argument("--run-id")
    p.add_argument("--drafter", default="template", choices=["template", "llm"])
    p.add_argument("--llm", choices=["anthropic", "claude-cli"])
    p.add_argument("--model")
    p.set_defaults(func=run)
