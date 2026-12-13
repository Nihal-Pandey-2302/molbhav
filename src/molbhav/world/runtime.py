"""What the agent side may see of a scenario, and the supplier replies that come back.

The agent imports this module, never `molbhav.sim`. Hidden floors and personas stay inside the
simulator objects built here; nothing `load_scenario` returns except the opaque `sims` holds them.

    s = load_scenario("demo1-hinglish-tmt-counter", backend="scripted")
    s["buyer"], s["catalogue"], s["suppliers"], s["requirement"]   # buyer-visible only
    s["sims"][supplier_id].reply(out_message, ts) -> InboundMessage | None
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from molbhav.contracts import InboundMessage
from molbhav.world.loaders import load_buyer, load_catalogue, load_suppliers

ROOT = Path(__file__).resolve().parents[3]
SCEN = ROOT / "world/scenarios"


def _spoken_text(label: dict) -> str:
    """What a scripted non-text reply says, for the live simulator's view of the thread."""
    if label.get("slip_text"):
        return " ".join(label["slip_text"])
    return label.get("transcript") or "(quote sent as an attachment)"


class _Sim:
    __slots__ = ("reply",)

    def __init__(self, reply):
        self.reply = reply


def _make_sim(scripted: list[tuple[InboundMessage, str]], live, state: Path | None = None):
    """`state`: a json file that keeps the thread between process lifetimes (a resumed session continues the same
    conversation). The supplier's whole position (price, rounds, walk) is a function of the thread, so the thread is
    all that is stored; written after every reply, atomically. Missing file = a fresh supplier."""
    thread: list[dict] = []
    queue = list(scripted)
    if state is not None and state.exists():
        try:
            saved = json.loads(state.read_text())
            thread.extend(saved["thread"])
            del queue[:saved.get("scripted_used", 0)]
        except (ValueError, KeyError, OSError):
            pass  # a damaged file starts the supplier fresh rather than failing the session
    used = [len(scripted) - len(queue)]

    def save() -> None:
        if state is None:
            return
        state.parent.mkdir(parents=True, exist_ok=True)
        tmp = state.with_suffix(".tmp")
        tmp.write_text(json.dumps({"thread": thread, "scripted_used": used[0]}, ensure_ascii=False))
        tmp.replace(state)

    def reply(out, ts: str):
        thread.append({"role": "buyer", "text": out.text})
        if queue:
            msg, said = queue.pop(0)
            used[0] += 1
            msg = InboundMessage(**{**msg.__dict__, "thread_id": out.thread_id})
            thread.append({"role": "supplier", "text": said})
            save()
            return msg
        if live is None:
            return None
        m = live.reply(thread, ts=datetime.fromisoformat(ts) if ts else None)
        thread.append({"role": "supplier", "text": live.last_text})
        save()
        return InboundMessage(**{**m.__dict__, "thread_id": out.thread_id})

    return _Sim(reply)


def load_scenario(scenario_id: str, backend: str = "scripted", run_id: str = "dev") -> dict:
    from molbhav.sim import Supplier  # simulator internals stay on this side

    d = SCEN / scenario_id
    spec = json.loads((d / "scenario.json").read_text())
    labels = {l["msg_id"]: l for l in json.loads((d / "labels.json").read_text())}
    req = spec["requirement"]
    line = req["lines"][0]
    scripted: dict[str, list] = {}
    for r in sorted(spec.get("scripted_replies", []), key=lambda x: x["ts"]):
        lab = labels.get(r["msg_id"], {})
        path = d / r["file"]
        is_text = r["kind"] == "text"
        msg = InboundMessage(
            msg_id=r["msg_id"], thread_id=f"T-{scenario_id}-{r['supplier_id']}",
            supplier_id=r["supplier_id"], ts=r["ts"], kind=r["kind"],
            raw_path=None if is_text else str(path.resolve()),
            raw_text=path.read_text().strip() if is_text else None)
        said = msg.raw_text if is_text else _spoken_text(lab)
        scripted.setdefault(r["supplier_id"], []).append((msg, said))
    live = {}
    for ls in spec.get("live_sim", []):
        sup = Supplier.from_world(
            ls["supplier_id"], ls["sku"], backend=backend, run_id=run_id,
            out_dir=Path(ROOT / "bench/sim_out" / scenario_id))
        for r in spec.get("scripted_replies", []):  # carry on from the supplier's own first quote
            lab = labels.get(r["msg_id"], {})
            for ln in lab.get("lines", []):
                same = ln.get("sku") == ls["sku"] or ls["sku"] in (lab.get("candidates") or [])
                if r["supplier_id"] != ls["supplier_id"] or not same or not ln.get("rate"):
                    continue
                cat_item = next(i for i in load_catalogue() if i.sku == ls["sku"])
                per_quote_unit = ln["rate"] * (1000 if ln.get("rate_unit") == "kg" and sup.unit == "tonne"
                                               else 1)
                if ln.get("rate_unit") == "brass" and sup.unit == "tonne":
                    per_quote_unit = ln["rate"] * cat_item.to_unit["tonne"]  # per brass -> per tonne
                elif ln.get("rate_unit") not in (sup.unit, "kg"):
                    continue
                # the scripted quote is what the supplier really said: the simulator keeps to it
                if ln.get("gst_included") is not None:
                    sup.gst = "incl" if ln["gst_included"] else "extra"
                    sup.params.pop("hide_gst_until_asked", None)
                gr = 1 + (ln.get("gst_rate") or sup.gst_rate) if sup.gst == "incl" else 1
                if ln.get("freight") in ("included", "extra_actual", "extra_fixed", "buyer_pickup"):
                    sup.freight = ln["freight"]
                # terms the quote does not state were not offered: no advance, no credit
                sup.advance_pct = ln.get("advance_pct") or 0
                sup.credit_days = ln.get("credit_days") or 0
                step = 50 if sup.unit == "tonne" else 1
                sup.opening = round(per_quote_unit / gr / step) * step
                sup.floor = min(sup.floor, round(sup.opening * 0.97 / step) * step)
        if sup.freight == "extra_actual" and sup.unit == "tonne":
            # per tonne: steel 1000 (median S01 freight in history, see demo3 facts); bulk aggregate
            # and sand are cheap per tonne
            sup.freight_amount = 1000.0 if ls["sku"].startswith("TMT") else 200.0
        elif sup.freight == "extra_actual":  # per bag, piece or kg quoted: a small amount per unit
            sup.freight_amount = FREIGHT_PER_UNIT.get(sup.unit, 1.0)
        live[ls["supplier_id"]] = sup
    ids = sorted(set(scripted) | set(live))
    return {
        "buyer": load_buyer(), "catalogue": load_catalogue(),
        "suppliers": load_suppliers(),
        "requirement": {"sku": line["sku"], "qty": line["qty"], "unit": line["unit"],
                        "need_by": req.get("need_by"), "site": req.get("deliver_to"),
                        "supplier_ids": ids},
        "sims": {sid: _make_sim(scripted.get(sid, []), live.get(sid)) for sid in ids},
    }


FREIGHT_PER_UNIT = {"bag": 3.0, "piece": 1.0, "kg": 1.0, "brass": 600.0}  # what a simulator answers per quote unit
MODES = {"haiku": "anthropic", "scripted": "scripted", "cli": "claude-cli"}


def live_sims(sku: str, modes: dict | None = None, backend: str = "haiku", mix: float = 0.25,
              seed: int = 0, run_id: str = "live", out_dir: Path | None = None,
              supplier_ids: list[str] | None = None, hi_voice: bool = False,
              cast: str | dict | None = None, persist_dir: Path | None = None) -> dict:
    """Simulated suppliers for a LIVE request (any catalogue SKU, no scenario file).

    Each supplier that quotes `sku` answers the first enquiry with its own opening quote, then
    concedes toward its hidden floor. `modes` picks how each one answers: "haiku" (claude-haiku-5-5
    phrases the message, metered, template on error or timeout), "cli" (claude -p, dev), "scripted"
    (templates, instant, free) or "human" (nobody simulated: a person answers from the supplier
    page). Rich replies (a Marathi/English voice note, a slip photo or a PDF) show up with chance
    `mix` per reply after the first.

    `cast` (e.g. "finals", see world/cast.py) applies a demo cast's per-supplier overrides: fixed reply
    formats, a full-advance stranger, a planted instruction.

    `persist_dir` (crash resume): each simulator keeps its thread in `<persist_dir>/sim-<sid>-<sku>.json` and picks it up
    again when the same directory is passed after a restart. None (the default) keeps nothing, as before.

    Returns {"supplier_ids", "sims": {sid: obj with .reply(out, ts)}, "humans": [sid], "modes"}.
    """
    from molbhav.sim import Supplier
    from molbhav.sim.supplier import sellers_of

    cast = cast or os.environ.get("MOLBHAV_CAST") or None  # a live worker is a subprocess: the env reaches it
    ids = [s for s in (supplier_ids or sellers_of(sku))]
    modes = {**{sid: backend for sid in ids}, **(modes or {})}
    sims, humans = {}, []
    out = Path(out_dir or ROOT / "bench/sim_out" / run_id)
    for sid in ids:
        m = modes[sid]
        if m == "human":
            humans.append(sid)
            continue
        sup = Supplier.from_world(sid, sku, backend=MODES[m], run_id=run_id, out_dir=out,
                                  mix=mix, seed=seed, hi_voice=hi_voice)
        if cast:
            from molbhav.world.cast import apply

            apply(cast, sid, sup)
        sims[sid] = _make_sim([], sup, Path(persist_dir) / f"sim-{sid}-{sku}.json" if persist_dir else None)
    return {"supplier_ids": ids, "sims": sims, "humans": humans, "modes": modes}


def load_basket(scenario_id: str, backend: str = "scripted", run_id: str = "dev") -> dict:
    """A basket scenario (world/scenarios/basket-dev/<id>): buyer-visible parts and one simulator per (supplier, item).

    {"buyer", "catalogue", "suppliers", "requirement": {"lines": [{"sku","qty","unit"}...], "need_by", "site", "supplier_ids"},
     "first_replies": {supplier_id: InboundMessage}   # the supplier's scripted opening reply (one text, one line per item it stocks)
     "sims": {(supplier_id, sku): obj with .reply(out, ts)}   # live simulators, per item, hidden floors inside}
    Wide-world items: run with MOLBHAV_WORLD=wide so the loaders return the wide catalogue and limits."""
    from molbhav.sim import Supplier

    d = SCEN / "basket-dev" / scenario_id
    spec = json.loads((d / "scenario.json").read_text())
    req = spec["requirement"]
    first = {}
    for r in spec["scripted_replies"]:
        first[r["supplier_id"]] = InboundMessage(
            msg_id=r["msg_id"], thread_id=f"T-{scenario_id}-{r['supplier_id']}", supplier_id=r["supplier_id"], ts=r["ts"],
            kind="text", raw_text=(d / r["file"]).read_text().strip())
    sims = {}
    for ls in spec["live_sim"]:
        sup = Supplier.from_world(ls["supplier_id"], ls["sku"], backend=MODES.get(backend, backend), run_id=run_id,
                                  out_dir=Path(ROOT / "bench/sim_out" / scenario_id))
        if sup.freight == "extra_actual":
            sup.freight_amount = (1000.0 if ls["sku"].startswith("TMT") else 200.0) if sup.unit == "tonne" \
                else FREIGHT_PER_UNIT.get(sup.unit, 1.0)
        sims[(ls["supplier_id"], ls["sku"])] = _make_sim([], sup)
    return {"buyer": load_buyer(), "catalogue": load_catalogue(), "suppliers": load_suppliers(),
            "requirement": {"lines": req["lines"], "need_by": req.get("need_by"), "site": req.get("deliver_to"),
                            "supplier_ids": sorted(first)},
            "first_replies": first, "sims": sims}
