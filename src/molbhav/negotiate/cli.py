"""`molbhav run <scenario_id>`. `stub` runs against in-memory world/sie stand-ins."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _file_approver(out_dir: Path, timeout_s: float = 900):
    def ask(po) -> bool:
        f = out_dir / "approval.json"
        f.unlink(missing_ok=True)
        (out_dir / "po.pending.json").write_text(json.dumps(po.__dict__, ensure_ascii=False))
        end = time.time() + timeout_s
        while time.time() < end:
            if f.exists():
                try:
                    return json.loads(f.read_text()).get("decision") == "approve"
                except json.JSONDecodeError:
                    pass
            time.sleep(1)
        return False

    return ask


def run(args) -> int:
    from molbhav.negotiate.draft import LLMDrafter, TemplateDrafter
    from molbhav.negotiate.run import run_scenario

    run_id = args.run_id or time.strftime("%Y%m%d-%H%M%S")
    out = ROOT / "bench/results" / run_id / args.scenario_id
    if args.scenario_id == "stub":
        from molbhav.negotiate.stubs import StubIntake, StubMatcher, stub_world

        world, req, sims = stub_world()
        reg: dict = {}
        for s in sims.values():
            s.registry = reg
        intake, matcher = StubIntake(reg), StubMatcher()
    else:
        print("real scenarios need world + sie (not landed yet); use `stub`", file=sys.stderr)
        return 2
    if args.drafter == "llm":
        from molbhav.agent.llm import get_backend

        drafter = LLMDrafter(get_backend(args.llm, args.model, run_id=run_id,
                                         label=f"agent:{args.scenario_id}"))
    else:
        drafter = TemplateDrafter()
    approver = _file_approver(out) if args.approve == "ask" else None
    r = run_scenario(args.scenario_id, world, req, sims, intake, matcher, drafter, out, run_id,
                     args.config, args.approve, approver=approver)
    if hasattr(drafter, "tokens_in"):
        r.frontier_tokens_in, r.frontier_tokens_out = drafter.tokens_in, drafter.tokens_out
        (out / "run.json").write_text(json.dumps(r.__dict__, indent=2, sort_keys=True))
    print(f"{args.scenario_id}: deal={r.deal} supplier={r.supplier_id} total={r.landed_total} "
          f"rounds={r.rounds} asks={r.asks} error={r.error!r} -> {out}")
    return 0 if r.deal and not r.error else 1


def register(sub) -> None:
    from molbhav.contracts import CONFIGS

    p = sub.add_parser("run", help="run one scenario: enquire, read, negotiate, stop for approval")
    p.add_argument("scenario_id")
    p.add_argument("--config", default="full", choices=CONFIGS)
    p.add_argument("--approve", default="auto-deny", choices=["ask", "auto-deny"])
    p.add_argument("--run-id")
    p.add_argument("--drafter", default="template", choices=["template", "llm"])
    p.add_argument("--llm", choices=["anthropic", "claude-cli"])
    p.add_argument("--model")
    p.set_defaults(func=run)
