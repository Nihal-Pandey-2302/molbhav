"""Turn a request (item, quantity, limits, suppliers) into what the engine runs on: a world, a
requirement, one answerer per supplier (simulator or a person), and the reading/drafting parts."""

from __future__ import annotations

from dataclasses import dataclass, field

from molbhav.negotiate.engine import World
from molbhav.negotiate.state import Requirement


class Human:
    """A supplier played by a person on the supplier page: never answers by itself."""

    human = True


@dataclass
class Plan:
    world: World
    req: Requirement
    modes: dict[str, str]
    sims: dict = field(default_factory=dict)
    intake: object = None
    matcher: object = None
    drafter: object = None
    guard: object = None
    note: str = ""
    screen: object = None  # screen(text, lang) -> InboundScreen (SIE), or None


_NOTIFY: dict = {}  # run_id -> notifier: one plain line for the owner per outage (a basket runs several sessions in one process)


_OK: dict = {}  # FA57: run_id -> "a call of this step succeeded" (the live session closes an upstream episode)


def set_notifier(fn, run_id: str = "") -> None:
    _NOTIFY[run_id] = fn
    _OK[run_id] = getattr(fn, "ok", None) or (lambda step: None)


def _notify(run_id: str, code, detail) -> None:
    (_NOTIFY.get(run_id) or (lambda c, d: None))(code, detail)


def _ok(run_id: str, step) -> None:
    (_OK.get(run_id) or (lambda s: None))(step)


def _backend(settings: dict, run_id: str):
    from molbhav.agent.llm import get_backend

    name = settings.get("llm", "auto")
    if settings.get("engine") == "all-sie":
        name = "sie-chat"  # zero frontier tokens: Gemma on SIE does drafting, extraction, parsing
    if name == "auto":
        from molbhav.agent.llm import api_key_available

        name = "anthropic" if api_key_available() else "claude-cli"
    kw = {"effort": settings.get("effort", "low")} if name == "anthropic" else {}
    primary = get_backend(name, settings.get("model"), run_id=run_id, label="live", **kw)
    if name == "sie-chat":
        return primary
    from molbhav.agent.fault import FallbackBackend
    from molbhav.agent.llm import ClaudeCLIBackend, SieChatBackend

    chain = [primary]
    if name == "anthropic":
        chain.append(ClaudeCLIBackend("sonnet", run_id=run_id, label="live"))
    chain.append(SieChatBackend(None, run_id=run_id, label="live"))  # Gemma on SIE: no frontier tokens
    def _cb(c, d):
        _notify(run_id, c, d)

    _cb.ok = lambda step: _ok(run_id, step)  # type: ignore[attr-defined]
    fb = FallbackBackend(chain, on_fallback=_cb)
    return fb


def need_clarification(request: dict) -> str | None:
    """What is missing for a structured request, in one question, or None."""
    if request.get("items"):  # a basket: every item needs its own matched sku, qty and unit
        bad = [i for i in request["items"] if not (i.get("sku") and i.get("qty") and i.get("unit"))]
        return None if len(request["items"]) >= 2 and not bad and not request.get("items_pending") else (
            "How much of each item do you need, and in what unit?")
    item = request.get("item") or {}
    if not (item.get("sku") or item.get("name")):
        return "Which item do you want to buy?"
    if not request.get("qty") or not request.get("unit"):
        return "How much do you need, and in what unit?"
    return None


def build(request: dict, settings: dict, run_id: str, run_dir=None) -> Plan:
    from molbhav.contracts import Limits
    from molbhav.world.loaders import load_buyer, load_catalogue, load_history, load_suppliers

    cat = {i.sku: i for i in load_catalogue()}
    sku = (request.get("item") or {}).get("sku")
    if sku not in cat:
        raise ValueError(f"unknown item {sku!r}")
    buyer = load_buyer()
    lim = request.get("limits") or {}
    for k in ("max_advance_pct", "large_order_rupees", "min_history_orders_for_large"):
        if lim.get(k) is not None:  # this run only: `load_buyer()` is a fresh object, nothing is saved
            setattr(buyer, k, type(getattr(buyer, k))(lim[k]))
    row = next((x for x in buyer.limits if x["sku"] == sku), None)
    if lim or row is None:
        base = row or {"sku": sku, "target": lim["target"], "walk_away": lim["walk_away"],
                       "need_by": None}
        merged = {**base, **{k: lim[k] for k in ("target", "walk_away") if k in lim}}
        merged["target"] = min(merged["target"], merged["walk_away"])  # a lone ceiling below the saved target
        new = Limits(**merged)
        buyer.limits = [x for x in buyer.limits if x["sku"] != sku] + [new.__dict__]
    sups = {s.supplier_id: s for s in load_suppliers()}
    modes = dict(request.get("suppliers") or {})
    if not modes:  # "auto": everyone in the directory who sells this item, simulated
        from molbhav.world.runtime import live_sims

        ids = live_sims(sku, backend="scripted", supplier_ids=None, run_id=run_id)["supplier_ids"]
        modes = {s: "sim" for s in ids}
    unknown = [s for s in modes if s not in sups]
    if unknown:
        raise ValueError(f"unknown suppliers {unknown}")
    from molbhav.agent import history as hist

    past = hist.history_rows() if settings.get("use_history", True) else []
    for s in modes:  # an approved purchase through this agent counts as a past order
        sups[s].past_orders += hist.supplier_record(s)["approved_orders"] if past else 0
    world = World(buyer, {sku: cat[sku]}, {s: sups[s] for s in modes}, load_history() + past)
    req = Requirement(sku, float(request["qty"]), request["unit"], request.get("need_by"),
                      request.get("site") or buyer.site_address, list(modes))
    plan = Plan(world, req, modes)
    engine = "real" if settings.get("engine") == "all-sie" else settings.get("engine", "real")
    if engine == "stub":
        from molbhav.negotiate.draft import TemplateDrafter
        from molbhav.negotiate.stubs import StubIntake, StubMatcher, StubSupplier

        reg: dict = {}
        plan.intake, plan.matcher, plan.drafter = StubIntake(reg), StubMatcher(), TemplateDrafter()
        for i, (s, m) in enumerate(modes.items()):
            if m == "human":
                plan.sims[s] = Human()
            else:  # an in-memory supplier with a hidden floor, for tests and dry runs
                plan.sims[s] = StubSupplier(s, floor=float(request.get("stub_floor", 52000)) + 1500 * i, qty=float(request["qty"]),
                                            markup=1.12 + 0.03 * i, registry=reg)
        plan.note = "stub engine"
        return plan
    from molbhav.negotiate.adapters import SieIntake, SieMatcher, sie_guard
    from molbhav.negotiate.draft import HybridDrafter, LLMDrafter
    from molbhav.negotiate.frontier_intake import FrontierIntake
    from molbhav.negotiate.grounded_intake import GroundedIntake

    backend = _backend(settings, run_id)
    sie = SieIntake(lang_hints={s: sups[s].lang for s in modes})
    frontier = FrontierIntake(backend, world.catalogue)
    if settings.get("cascade", True):  # F3: SIE-first reading of text and PDFs, frontier model only when doubted
        from molbhav.negotiate.frontier_intake import CascadeFrontier

        frontier = CascadeFrontier(frontier)
        frontier.combined = bool(settings.get("combined_read"))
    plan.intake = GroundedIntake(sie, frontier)
    if settings.get("fill_missing"):
        plan.intake.fill_missing = world.catalogue
    plan.intake.parallel = True  # the live path overlaps sie's rules with the frontier call
    plan.intake.context_item = world.catalogue[sku].name if sku in world.catalogue else None
    from molbhav.agent.fault import HardenedIntake, HardenedMatcher, hardened_guard

    def down(code, detail):
        _notify(run_id, code, detail)

    down.ok = lambda step: _ok(run_id, step)  # type: ignore[attr-defined]

    plan.intake = HardenedIntake(plan.intake, down)
    plan.matcher, plan.guard = HardenedMatcher(SieMatcher(), down), hardened_guard(sie_guard(), down, skip_model=bool(settings.get("guard_skip")))
    from molbhav.sie.inbound import screen_inbound

    plan.screen = screen_inbound
    plan.drafter = HybridDrafter(LLMDrafter(backend))
    plan.drafter.llm.live_wording = True  # live prompt: greeting words only, no item name
    plan.drafter.speculative = bool(settings.get("speculative_wording"))
    sim_ids = [s for s, m in modes.items() if m != "human"]
    if sim_ids:
        from molbhav.world.runtime import live_sims  # the only place sims are built

        r = live_sims(sku, modes={s: ("human" if m == "human" else settings.get("sim", "haiku"))
                                  for s, m in modes.items()}, backend=settings.get("sim", "haiku"),
                      mix=float(settings.get("sim_mix", 0.25)), run_id=run_id, supplier_ids=list(modes),
                      cast=settings.get("cast"), persist_dir=run_dir)  # FA28: a simulator keeps its thread across a restart
        plan.sims.update(r["sims"])
    plan.sims.update({s: Human() for s, m in modes.items() if m == "human"})
    return plan


def default_parser(settings: dict, run_id: str):
    """`parser(text, today) -> Parsed` with SIE's matcher and the frontier model."""
    from molbhav.agent.live.parse import parse_request
    from molbhav.negotiate.adapters import SieMatcher
    from molbhav.world.loaders import load_buyer, load_catalogue

    cat = {i.sku: i for i in load_catalogue()}
    backend, matcher, buyer = _backend(settings, run_id), SieMatcher(), load_buyer()
    return lambda text, today: parse_request(text, today, backend, matcher, cat, buyer)


def merge_settings(user: dict | None) -> dict:
    from molbhav.agent.live.settings import merge

    return merge(user)
