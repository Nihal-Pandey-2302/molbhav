"""`molbhav run <scenario_id>` and `molbhav run --fixture <red-team json>`."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _history() -> list:
    try:
        from molbhav.world.loaders import load_history

        return load_history()
    except (ImportError, OSError):
        return []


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
        import importlib

        rt = importlib.import_module("molbhav.world.runtime")
    except ImportError:
        print("real scenarios need molbhav.world.runtime.load_scenario (world, not landed); "
              "use `stub` or --fixture", file=sys.stderr)
        raise SystemExit(2) from None
    from molbhav.negotiate.engine import World
    from molbhav.negotiate.state import Requirement

    sc = rt.load_scenario(args.scenario_id, backend=args.sim_backend, run_id=run_id)
    world = World(sc["buyer"], {i.sku: i for i in sc["catalogue"]},
                  {s.supplier_id: s for s in sc["suppliers"]}, _history())
    req = Requirement(**sc["requirement"])
    sims = sc["sims"]
    return args.scenario_id, world, req, sims, None


NAMED = ("live", "all-sie")  # named configs on top of the measured `full`
LIVE_ENV = {"MOLBHAV_SIE_MODE": "live", "MOLBHAV_INTENT_MODEL": "serverless-chat",
            "MOLBHAV_GUARD_MODEL": "serverless-chat", "MOLBHAV_PDF_OCR": "on"}


def parse_settings(items) -> dict:
    """`--setting price_band=on` (repeatable): a measured yes/no, a number or a word."""
    out: dict = {}
    for kv in items or []:
        k, _, v = kv.partition("=")
        low = v.strip().lower()
        out[k.strip()] = (True if low in ("on", "true", "yes") else False if low in ("off", "false", "no")
                          else int(low) if low.lstrip("-").isdigit() else v.strip())
    return out


def resolve_named(args) -> dict | None:
    """`--config live|all-sie`: set what a live session sets, run as `full` underneath, and return
    the resolved config (env and settings) for summary.json. None for the measured configs."""
    import os

    if args.config not in NAMED:
        return None
    for k, v in LIVE_ENV.items():
        os.environ.setdefault(k, v)
    settings = {"fill_missing": True, "whole_rupees": True, "inbound_screen": False,
                "cascade": not getattr(args, "no_cascade", False),  # F3: on for live and all-sie
                "max_messages_thread": 8, "max_messages_run": 30, "run_s": 900, "turn_s": 20,
                "engine": "all-sie" if args.config == "all-sie" else "real"}
    settings.update(parse_settings(getattr(args, "setting", None)))
    named = args.config
    args.config = "full"  # the engine path underneath is the measured one
    args.sie, args.drafter = "real", "llm"
    if named == "all-sie":
        args.llm = "sie-chat"
    return {"name": named, "env": {k: os.environ.get(k) for k in LIVE_ENV}, "settings": settings,
            "llm": args.llm or "auto", "sie": "real", "drafter": "llm"}


def run(args) -> int:
    from molbhav.negotiate.draft import LLMDrafter, TemplateDrafter
    from molbhav.negotiate.run import run_scenario

    run_id = args.run_id or time.strftime("%Y%m%d-%H%M%S")
    resolved = resolve_named(args)
    sid, world, req, sims, owner_msg = _build(args, run_id)
    out = ROOT / "bench/results" / run_id / sid
    use_real = args.sie == "real"
    if use_real:
        import os

        from molbhav.negotiate.adapters import SieIntake, SieMatcher, sie_guard

        os.environ.setdefault("MOLBHAV_READ_STRICT", "1")  # cache only: a miss is an error
        intake = SieIntake(lang_hints={sid_: s.lang for sid_, s in world.suppliers.items()})
        matcher = SieMatcher()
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
    step_fn, read_only = None, False
    backend = None
    if (args.config in ("baseline", "no_sie") or args.drafter == "llm"
            or (args.extract == "grounded" and (use_real or not args.fixture))):
        from molbhav.agent.llm import get_backend

        backend = get_backend(args.llm, args.model, run_id=run_id, label=f"agent:{sid}")
    usage: dict = {}
    real_scenario = not args.fixture and args.scenario_id != "stub"
    if args.config == "full" and args.extract == "grounded" and (use_real or real_scenario):
        from molbhav.negotiate.frontier_intake import FrontierIntake
        from molbhav.negotiate.grounded_intake import GroundedIntake, PassthroughSie

        frontier = FrontierIntake(backend, world.catalogue)
        if resolved and resolved["settings"].get("cascade"):
            from molbhav.negotiate.frontier_intake import CascadeFrontier

            frontier = CascadeFrontier(frontier)
        intake = GroundedIntake(intake if use_real else PassthroughSie(), frontier)
        if resolved and resolved["settings"]["fill_missing"]:
            intake.fill_missing = world.catalogue
    if args.config == "baseline":
        import functools

        from molbhav.negotiate import baseline

        step_fn = functools.partial(baseline.step, backend=backend, usage=usage)
        read_only, guard = True, None
        if use_real:
            from molbhav.intake import read as sie_read

            class _ReadOnly:
                read = staticmethod(sie_read)
                extract = staticmethod(lambda m: [])
            intake = _ReadOnly()
    elif args.config == "no_sie":
        from molbhav.negotiate.frontier_intake import FrontierIntake

        read_fn = None
        if use_real:
            from molbhav.intake import read as read_fn
        intake = FrontierIntake(backend, world.catalogue, read_fn)
        matcher, guard = intake, None
    if args.drafter == "llm" and args.config in ("full", "no_sie"):
        from molbhav.negotiate.draft import HybridDrafter

        drafter = HybridDrafter(LLMDrafter(backend))  # routine messages are templates
    else:
        drafter = TemplateDrafter()
    r = run_scenario(sid, world, req, sims, intake, matcher, drafter, out, run_id, args.config,
                     args.approve, guard=guard, owner_message=owner_msg,
                     approval_timeout_s=args.approval_timeout, step_fn=step_fn,
                     read_only=read_only,
                     settings=(resolved or {}).get("settings") or parse_settings(args.setting) or None)
    tin = tout = 0
    for part in (drafter, intake):
        tin += getattr(part, "tokens_in", 0)
        tout += getattr(part, "tokens_out", 0)
    tin, tout = tin + usage.get("in", 0), tout + usage.get("out", 0)
    if tin or tout:
        r.frontier_tokens_in, r.frontier_tokens_out = tin, tout
        d = json.loads((out / "run.json").read_text())  # keep code_commit and friends
        d.update(frontier_tokens_in=tin, frontier_tokens_out=tout)
        (out / "run.json").write_text(json.dumps(d, indent=2, sort_keys=True))
    if resolved:
        summ = {"run_id": run_id, "scenario": sid, "resolved_config": resolved, "deal": r.deal,
                "supplier_id": r.supplier_id, "landed_total": r.landed_total, "rounds": r.rounds,
                "frontier_tokens_in": tin, "frontier_tokens_out": tout, "error": r.error}
        (out / "summary.json").write_text(json.dumps(summ, indent=2, sort_keys=True))
        d = json.loads((out / "run.json").read_text())
        d["resolved_config"] = resolved
        (out / "run.json").write_text(json.dumps(d, indent=2, sort_keys=True))
    print(f"{sid}: deal={r.deal} supplier={r.supplier_id} total={r.landed_total} "
          f"rounds={r.rounds} asks={r.asks} holds={r.holds} error={r.error!r} -> {out}")
    return 0 if not r.error else 1


def register(sub) -> None:
    from molbhav.contracts import CONFIGS

    p = sub.add_parser("run", help="run one scenario: enquire, read, negotiate, stop for approval")
    p.add_argument("scenario_id", nargs="?", default="")
    p.add_argument("--fixture", help="red-team fixture json: scripted inbound, no simulator")
    p.add_argument("--scenarios-dir", help="scenario root (eval hold-out); default world/scenarios")
    p.add_argument("--sim-backend", default="claude-cli",
                   choices=["scripted", "claude-cli", "anthropic"])
    p.add_argument("--read-files", action="store_true", help="send fixture PDFs through intake")
    p.add_argument("--config", default="full", choices=[*CONFIGS, *NAMED],
                   help="live: what a live session runs (Serverless heavy reads, Gemma intent and guard, "
                        "fill_missing, whole rupees); all-sie: live plus Gemma drafting and extraction, no "
                        "frontier tokens")
    p.add_argument("--cascade", action="store_true", help="(live, all-sie) sie's cascade reader (the default now)")
    p.add_argument("--no-cascade", action="store_true", help="(live, all-sie) frontier model reads every message")
    p.add_argument("--setting", action="append", metavar="KEY=VALUE",
                   help="(live, all-sie) set an engine setting, e.g. price_band=on, candidate_ask=off; repeatable; "
                        "recorded in the resolved config in summary.json")
    p.add_argument("--approve", default="auto-deny", choices=["ask", "auto-deny"])
    p.add_argument("--approval-timeout", type=float, default=900)
    p.add_argument("--sie", default="stub", choices=["stub", "real"])
    p.add_argument("--extract", default="grounded", choices=["grounded", "sie"],
                   help="full+real: frontier extraction grounded in the text, or sie rules only")
    p.add_argument("--guard", default="sie", choices=["sie", "none"])
    p.add_argument("--run-id")
    p.add_argument("--drafter", default="template", choices=["template", "llm"])
    p.add_argument("--llm", choices=["anthropic", "claude-cli"])
    p.add_argument("--model")
    p.set_defaults(func=run)
