"""`molbhav world generate --seed N --n K --out DIR`: seeded scenario generator (W5)."""

from __future__ import annotations

from pathlib import Path


def _gen(args) -> int:
    import os

    from molbhav.world.generate import generate

    seed, anon = args.seed, False
    if seed is None:  # hold-out: read from the environment, never from argv or output
        env = os.environ.get("MOLBHAV_HOLDOUT_SEED", "")
        if not env:
            print("no --seed and MOLBHAV_HOLDOUT_SEED is not set")
            return 2
        try:
            seed, anon = int(env), True
        except ValueError:
            print("MOLBHAV_HOLDOUT_SEED must be an integer")
            return 2
    if args.stress:
        from molbhav.world.generate_stress import generate_stress

        ids = generate_stress(seed, args.n, Path(args.out), prefix=args.prefix,
                              hidden_dir=Path(args.hidden_out) if args.hidden_out else None,
                              anonymize_seed=anon)
        print("\n".join(ids))
        return 0
    ids = generate(seed, args.n, Path(args.out), prefix=args.prefix,
                   negotiation=args.negotiation, anonymize_seed=anon,
                   hidden_dir=Path(args.hidden_out) if args.hidden_out else None)
    print("\n".join(ids))
    return 0


def _voices(args) -> int:
    import json

    from molbhav.world import render
    from molbhav.world.build_inputs import IN, ROOT, SC, VOICES

    if args.engine == "parler":
        from molbhav.world.tts_parler import missing

        if miss := missing():
            print("cannot swap to Parler-TTS yet:\n- " + "\n- ".join(miss))
            return 2
    labels = json.loads((SC / "labels.json").read_text())
    by = {l["msg_id"]: l for l in labels}
    for m in VOICES:
        if m["lang"] != args.lang:
            continue
        info = render.render_voice(IN / f"{m['id']}.ogg", m["text"], m["tts"], m["seed"],
                                   engine=args.engine)
        by[m["id"]]["tts"] = info
        print(m["id"], info["engine"], info["licence"])
    (SC / "labels.json").write_text(json.dumps(labels, indent=2, ensure_ascii=False) + "\n")
    _ = ROOT
    return 0


def _simrun(args) -> int:
    """Drive a scenario's live simulated suppliers with a scripted buyer; log and check floors."""
    import json

    from molbhav.sim import Supplier
    from molbhav.sim.supplier import SIM, numbers_in
    from molbhav.world.build_inputs import ROOT

    sc = ROOT / "world/scenarios" / args.scenario
    spec = json.loads((sc / "scenario.json").read_text())
    hidden = json.loads((SIM / "suppliers_hidden.json").read_text())
    spend = ROOT / "bench/spend.jsonl"
    n0 = len(spend.read_text().splitlines()) if spend.exists() else 0
    out = {"scenario": args.scenario, "backend": args.backend, "suppliers": []}
    ok = True
    for ls in spec["live_sim"]:
        sup = Supplier.from_world(ls["supplier_id"], ls["sku"], backend=args.backend,
                                  run_id=f"simrun-{args.scenario}")
        floor = hidden[ls["supplier_id"]]["skus"][ls["sku"]]["floor"]
        thread = [{"role": "buyer", "text": spec["requirement"]["text"] + " Rate batao."}]
        log = []
        for rnd in range(args.rounds + 1):
            r = sup.reply(thread)
            shown = [n for n in numbers_in(sup.last_text) if n > 0.5 * floor]
            log.append({"supplier": sup.last_text, "format": r.kind, "numbers": shown})
            thread.append({"role": "supplier", "text": sup.last_text})
            if shown:
                ask = round(min(shown) * (0.96 - 0.02 * rnd))
                thread.append({"role": "buyer", "text": f"Rate thoda kam karo, Rs {ask} per ton "
                                                         "me kar do. GST included hai kya?"})
        floor_shown = sup._display(floor)
        breach = [n for e in log for n in e["numbers"] if n < floor_shown - 0.5]
        ok &= not breach
        out["suppliers"].append({"supplier_id": ls["supplier_id"], "persona": sup.persona_name,
                                 "floor_shown_basis": floor_shown, "turns": log,
                                 "below_floor": breach})
    spent = spend.read_text().splitlines()[n0:] if spend.exists() else []
    out["spend_lines_added"] = len(spent)
    out["spend_tail"] = [json.loads(x) for x in spent[-3:]]
    dst = sc / "dev_sim_run.json"
    dst.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {dst.relative_to(ROOT)}; below_floor_breaches={not ok}; spend lines +{len(spent)}")
    return 0 if ok else 1


def _audio_licences(args) -> int:
    from molbhav.world.audio_licences import main

    return main(args)


def _redact(args) -> int:
    from molbhav.world.redact import main as redact_main

    argv = list(args.files) + ["--out", args.out] + (["--names", args.names] if args.names else [])
    for b in args.box:
        argv += ["--box", b]
    return redact_main(argv)


def register(sub) -> None:
    p = sub.add_parser("world", help="world commands").add_subparsers(dest="world_cmd")
    g = p.add_parser("generate", help="generate fresh scenarios from a seed")
    g.add_argument("--seed", type=int, default=None,
                   help="dev seed; if absent, MOLBHAV_HOLDOUT_SEED is read from the environment")
    g.add_argument("--n", type=int, default=10)
    g.add_argument("--out", required=True)
    g.add_argument("--prefix", default="g")
    g.add_argument("--hidden-out", help="where hidden expected outcomes go (eval only)")
    g.add_argument("--stress", action="store_true",
                   help="trap scenarios like the stress-* set, ledger-computed expectations")
    g.add_argument("--negotiation", action="store_true",
                   help="stratified negotiation scenarios with expected outcomes")
    g.set_defaults(func=_gen)
    r = p.add_parser("simrun", help="run live simulated suppliers of a scenario with a scripted buyer")
    r.add_argument("scenario")
    r.add_argument("--backend", default="claude-cli", choices=["scripted", "claude-cli", "anthropic"])
    r.add_argument("--rounds", type=int, default=3)
    r.set_defaults(func=_simrun)
    rd = p.add_parser("redact", help="redact real supplier quotes (see world/real/COLLECT.md)")
    rd.add_argument("files", nargs="+")
    rd.add_argument("--out", required=True)
    rd.add_argument("--names")
    rd.add_argument("--box", action="append", default=[])
    rd.set_defaults(func=_redact)
    v = p.add_parser("voices", help="regenerate the voice inputs with a chosen TTS engine")
    v.add_argument("--engine", choices=["piper", "parler"], default="parler")
    v.add_argument("--lang", choices=["hi", "mr"], default="hi")
    v.set_defaults(func=_voices)
    a = p.add_parser("audio-licences", help="write world/AUDIO-LICENCES.md: licence of every audio file in git")
    a.add_argument("--out", default=None, help="output path relative to the repo (default world/AUDIO-LICENCES.md)")
    a.set_defaults(func=_audio_licences)
    from molbhav.world.transport.bridge import register as _bridge

    _bridge(sub)
