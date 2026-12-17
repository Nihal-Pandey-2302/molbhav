"""`molbhav eval ...` commands: one sub-command per measurement, each writing a SUMMARY under bench/results/.

The heavy logic lives in the sibling modules; this file only parses arguments and calls them."""

from __future__ import annotations

import json
from pathlib import Path


def _spend(a) -> int:
    from molbhav.eval import spend

    print(json.dumps(spend.status(), indent=2))
    return 0


def _extract(a) -> int:
    from molbhav.eval import extraction as ex
    from molbhav.eval import spend

    items = ex.load_labels(Path(a.scenarios)) if a.scenarios else ex.load_labels()
    if a.like:
        ref = {
            json.loads(x)["input_id"]
            for x in (ex.RESULTS / a.like / "results.jsonl").read_text().splitlines()
        }
        items = [i for i in items if i.input_id in ref]
    if a.limit:
        items = items[: a.limit]
    if not items:
        print("no labelled inputs found (world/scenarios/*/labels.json)")
        return 2
    run_id = a.run_id or f"extract-{a.config}"
    if a.config == "full":
        reader = ex.full_reader
    elif a.config == "gemma":
        from molbhav.intake.gemma_extract import gemma_reader

        reader = gemma_reader
    elif a.config == "frontier-fill":
        reader = ex.fill_reader_factory(ex.RESULTS / "e3-frontier-cli")
    elif a.config == "frontier-cli":
        reader = ex.cli_reader_factory(a.run_id or "extract-frontier-cli", a.model)
    else:
        try:
            spend.check_run(len(items), a.est_per_input)
        except spend.BudgetExceeded as exc:
            print(exc)
            return 3
        reader = ex.frontier_reader_factory(run_id, a.model)
    out = ex.run(items, reader, ex.RESULTS / (a.run_id or a.config), a.force, a.retry_errors)
    print((out / "SUMMARY.md").read_text())
    return 0


def _run(a) -> int:
    from molbhav.eval import run, spend

    try:
        d = run.run(
            a.config,
            a.split,
            a.scenarios,
            a.run_id,
            a.force,
            a.approve,
            est_per_scenario=a.est_per_scenario,
            extra=a.extra.split() if a.extra else None,
            only=a.only.split(",") if a.only else None,
        )
    except spend.BudgetExceeded as exc:
        print(exc)
        return 3
    print(f"summary: {d / 'SUMMARY.md'}")
    return 0


def _score(a) -> int:
    from molbhav.eval import run, score

    score.score_dir(run.RESULTS / a.run_id)
    print(f"wrote {run.RESULTS / a.run_id / 'SUMMARY.md'}")
    return 0


def _freeze(a) -> int:
    from molbhav.eval import freeze as fz

    if a.action == "init-seed":
        print("seed sha256:", fz.init_seed())
    elif a.action == "freeze":
        print("wrote", fz.freeze(allow_dirty=a.allow_dirty))
    elif a.action == "verify":
        d = fz.verify()
        print(json.dumps(d, indent=2))
        return 1 if any(d.values()) else 0
    elif a.action == "amend":
        print(json.dumps(fz.amend(a.reason), indent=2))
    elif a.action == "holdout":
        from molbhav.eval import g3

        gen = a.generator.split()
        parts = [
            ([*gen, "--stress", "--prefix", "s"], a.stress),
            ([*gen, "--negotiation", "--prefix", "h"], a.n),
        ]
        print(json.dumps(g3.build_holdout([x for x in parts if x[1] > 0])))
    return 0


def _cleanclone(a) -> int:
    import time

    from molbhav.eval import cleanclone

    src = Path(a.source).resolve()
    _, steps = cleanclone.run(src, a.timeout)
    out = Path(__file__).resolve().parents[3] / "bench" / "results" / "cleanclone"
    out = out / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    (out / "REPORT.md").write_text(cleanclone.render(src, steps))
    print(f"report: {out / 'REPORT.md'}")
    return 1 if any(s.status == "failed" for s in steps) else 0


def _rtcompare(a) -> int:
    from molbhav.eval import rtcompare

    d = rtcompare.write(a.runs.split(","), a.out, pattern=a.pattern, title=a.title)
    print(f"wrote {d / 'SUMMARY.md'}")
    return 0


def _codever(a) -> int:
    from molbhav.eval import codever

    for r in a.run_ids:
        print(f"wrote {codever.write(r)}")
    return 0


def _f3_gate(a) -> int:
    from molbhav.eval import f3_gate

    path, rc = f3_gate.run(Path(a.out), a.skip_tests)
    print(f"wrote {path}")
    return rc


def _deck_numbers(a) -> int:
    from molbhav.eval import deck_numbers

    path, c = deck_numbers.build(Path(a.out))
    print(f"wrote {path}: {c['filled']} slots filled from files, {c['pending']} pending")
    return 0


def _numbers_card(a) -> int:
    from molbhav.eval import numbers_card

    print(f"wrote {numbers_card.write(Path(a.deck), Path(a.out) if a.out else None, a.dev)}")
    return 0


def _audit_judge(a) -> int:
    from molbhav.eval import audit, run

    print(f"wrote {audit.write(Path(a.out) if a.out else run.RESULTS / 'g1-stress-audit')}")
    return 0


def _g3(a) -> int:
    from molbhav.eval import g3

    out = g3.run_g3(sha=a.sha, keep_worktree=a.keep_worktree)
    print(json.dumps(out, indent=2))
    return 0 if all(r["exit"] == 0 for r in out["runs"].values()) else 1


def _holdout_check(a) -> int:
    from molbhav.eval import g3

    ids = g3.holdout_ids(g3.ROOT / "bench" / "holdout")
    d = g3.holdout_dupes(g3.ROOT / "bench" / "holdout", g3.ROOT / "world" / "scenarios")
    miss = g3.uncached_inputs(g3.ROOT / "bench" / "holdout", g3.ROOT / "bench" / "cache" / "reads")
    print(
        json.dumps({"scenarios": len(ids), "duplicates_of_dev": d, "inputs_not_cached": len(miss)})
    )
    return 1 if d else 0


def _g3_failures(a) -> int:
    from molbhav.eval import g3, run

    out = run.RESULTS / a.run_id / "FAILURES.md"
    out.write_text(g3.failure_list(a.run_id))
    print(f"wrote {out}")
    return 0


def _g3_compare(a) -> int:
    from molbhav.eval import g3, run

    out = run.RESULTS / "g3-compare"
    out.mkdir(parents=True, exist_ok=True)
    (out / "SUMMARY.md").write_text(
        g3.compare_table({"full": "g3-full", "baseline": "g3-baseline", "no_sie": "g3-no_sie"})
    )
    print(f"wrote {out / 'SUMMARY.md'}")
    return 0


def _infra_scan(a) -> int:
    from molbhav.eval import infra, run

    runs = a.run_ids or infra.all_runs()
    md, n = infra.report(runs)
    out = run.RESULTS / "infra-scan"
    out.mkdir(parents=True, exist_ok=True)
    (out / "SUMMARY.md").write_text(md)
    print(f"{n} infra-affected scenarios; wrote {out / 'SUMMARY.md'}")
    return 1 if n else 0


def _readme_check(a) -> int:
    from molbhav.eval import readme_check as rc
    from molbhav.eval import run

    talk = getattr(a, "talk", False)
    res = rc.check_talk() if talk else rc.check_all()
    bad = bool(res["unmatched"] or res["superseded_refs"] or res.get("unknown_keys"))
    out = run.RESULTS / ("readme-check-talk" if talk else "readme-check")
    out.mkdir(parents=True, exist_ok=True)
    cmd = "molbhav eval readme-check" + (" --talk" if talk else "")
    text = rc.render(res, cmd, 1 if bad else 0)
    if talk:
        text += (f"\n## F4 placeholders\n\n{res['keys']} `⟨F4: ...⟩` placeholders; keys unknown to the deck: "
                 f"{res['unknown_keys'] or 'none'}. Free-text placeholders (filled by `demo/qa_sheet.py` from its facts, "
                 f"not by deck.json): {len(res['free_text'])}.\n")
    (out / "SUMMARY.md").write_text(text)
    print(
        f"{len(res['unmatched'])} unmatched figures, {len(res['superseded_refs'])} superseded "
        f"refs in {sum(v is not None for v in res['files'].values())} of {len(res['files'])} documents; wrote {out / 'SUMMARY.md'}"
    )
    return 1 if bad else 0


def _sie_usage(a) -> int:
    from molbhav.eval import sie_usage

    refresh = None
    if a.refresh_summaries:
        refresh = (
            sie_usage.MEASURED
            if a.refresh_summaries == "measured"
            else a.refresh_summaries.split(",")
        )
    out = sie_usage.main(refresh)
    print(f"wrote {out['summary']}")
    bad = 0
    for rid, r in out["refreshed"].items():
        state = (
            "PROBLEMS, not written"
            if r["problems"]
            else ("updated" if r["changed"] else "unchanged")
        )
        print(f"{rid}: {state}")
        for p in r["problems"]:
            print(f"  {p}")
        bad += bool(r["problems"])
    return 1 if bad else 0


def _latency_run(a) -> int:
    from molbhav.eval import latency

    argv = [x for x in a.run_args if x != "--"]
    return latency.run_probed(["run", *argv], latency.argv_run_id(argv))


def _latency(a) -> int:
    from molbhav.eval import latency, run

    md = latency.report(a.run_id)
    (run.RESULTS / a.run_id / "LATENCY.md").write_text(md)
    print(md)
    return 0


def _fe1(a) -> int:
    from molbhav.eval import latency, run

    out = run.RESULTS / "latency-2026-12-13"
    out.mkdir(parents=True, exist_ok=True)
    (out / "SUMMARY.md").write_text(latency.fe1_summary(a.run_id))
    print(f"wrote {out / 'SUMMARY.md'}")
    return 0


def _inbound_measure(a) -> int:
    from molbhav.eval import inbound_measure

    if a.variants:
        print(
            inbound_measure.run_variants(
                data=Path(a.data) if a.data else inbound_measure.HELDBACK,
                out=Path(a.out) if a.out else None,
                source_text=a.source_text,
                local_model=not a.no_local,
            )
        )
    elif a.set == "screen-set":
        print(
            inbound_measure.run(
                a.rules_only,
                inbound_measure.ROOT / "bench/results/inbound-screen-heldback",
                inbound_measure.HELDBACK,
            )
        )
    else:
        print(inbound_measure.run(rules_only=a.rules_only))
    return 0


def _cascade_measure(a) -> int:
    from molbhav.eval import cascade_measure

    print(
        cascade_measure.run(
            a.limit,
            Path(a.out) if a.out else cascade_measure.OUT,
            Path(a.reuse_today) if a.reuse_today else None,
        )
    )
    return 0


def _guard_measure(a) -> int:
    from molbhav.eval import guard_measure

    print(guard_measure.run(local=a.local))
    return 0


def _langq(a) -> int:
    from molbhav.eval import langq, run

    runs = {}
    for spec in a.runs:
        label, _, rid = spec.partition("=")
        runs[label] = run.RESULTS / (rid or label)
    print(langq.run(runs, Path(a.out), a.limit))
    return 0


def _judge_typed(a) -> int:
    from molbhav.eval import judge_typed

    settings = {
        "inbound_screen": a.screen,
        **({"engine": a.engine} if a.engine else {}),
    }  # shipped: screen off
    print(judge_typed.run(Path(a.out), a.limit, settings, a.voice))
    return 0


def _h2_run(a) -> int:
    from molbhav.eval import h2

    out = h2.go(
        a.configs,
        a.only.split(",") if a.only else None,
        a.first,
        a.repeats,
        a.sha,
        a.tag,
        split=a.split,
        extra=a.extra,
    )
    print(json.dumps(out, indent=1))
    return 0 if all(r["exit"] == 0 for r in out["runs"].values()) else 1


def _import_evidence(a) -> int:
    from molbhav.eval import evidence

    print(evidence.import_evidence(a.kind, Path(a.src).expanduser(), Path(a.out)))
    return 0


def _owner_heldback(a) -> int:
    from molbhav.eval import owner_heldback

    print(owner_heldback.run(Path(a.out), a.set))
    return 0


def _fa36_heldback(a) -> int:
    from molbhav.eval import fa36_heldback

    print(fa36_heldback.run(Path(a.out), a.set, a.engine))
    return 0


def _holdout2_final(a) -> int:
    from molbhav.eval import holdout2_final

    arms = dict(x.split("=", 1) for x in a.arms)
    reps = {k: int(v) for k, v in (x.split("=") for x in a.reps.split(","))} if a.reps else {}
    print(holdout2_final.run(arms, reps, Path(a.out), Path(a.root), a.dry))
    return 0


def _plan_estimate(a) -> int:
    from molbhav.eval import plan_estimate

    reps = {k: int(v) for k, v in (x.split("=") for x in a.reps.split(","))}
    e = plan_estimate.run(reps, a.scenarios, Path(a.out))
    print("wrote", Path(a.out) / "ESTIMATE.md", f"{e['total']['wall_h']:.2f} h")
    return 0


def _value_metrics(a) -> int:
    from molbhav.eval import value_metrics

    d = value_metrics.run(dict(x.split("=", 1) for x in a.arms), Path(a.out), a.engine, a.baseline,
                          session_card=Path(a.session_card) if a.session_card else None,
                          orders_per_month=a.orders_per_month if a.orders_per_month is not None else value_metrics.ORDERS_PER_MONTH)
    print("wrote", Path(a.out) / "VALUE.md", ", ".join(f"{k}: {v['deals']}/{v['scenario_runs']} deals" for k, v in d["arms"].items()))
    return 0


def _cost_per_neg(a) -> int:
    from molbhav.eval import cost_per_neg

    print(cost_per_neg.run(dict(x.split("=", 1) for x in a.arms), Path(a.out)))
    return 0


def _po_accept_scan(a) -> int:
    from molbhav.eval import po_accept_scan

    print(po_accept_scan.run(Path(a.out), a.since))
    return 0


def _po_accept_app(a) -> int:
    from molbhav.eval import po_accept_app

    print(po_accept_app.run(Path(a.out), a.dir or None))
    return 0


def _junk_heldback(a) -> int:
    from molbhav.eval import junk_heldback

    print(junk_heldback.run(Path(a.out)))
    return 0


def _delivery_scan(a) -> int:
    from molbhav.eval import delivery_scan

    print(delivery_scan.run(Path(a.out)))
    return 0


def _guard_probe(a) -> int:
    from molbhav.eval import guard_probe

    print(guard_probe.run(Path(a.out)))
    return 0


def _doc_lint(a) -> int:
    from molbhav.eval import doc_lint

    r = doc_lint.run(Path(a.out))
    print(f"{r['problems']} problems in {r['documents']} documents; wrote {Path(a.out) / 'SUMMARY.md'}")
    return 1 if r["problems"] else 0


def _wa_probe(a) -> int:
    from molbhav.eval import wa_probe

    print(wa_probe.run(Path(a.out)))
    return 0


def _fillcheck(a) -> int:
    from molbhav.eval import holdout2_fillcheck

    print(
        holdout2_fillcheck.run([Path(r) for r in a.root], Path(a.out), a.cache_live, a.cache_local)
    )
    return 0


def _fa38_heldback(a) -> int:
    from molbhav.eval import fa38_heldback

    print(fa38_heldback.run(Path(a.out)))
    return 0


def _ask_measure(a) -> int:
    from molbhav.eval import ask_measure

    print(ask_measure.run(Path(a.out), a.limit, a.set))
    return 0


def _answer_card(a) -> int:
    from molbhav.eval import answer_card

    print(answer_card.run_card(Path(a.out), a.batch))
    return 0


def _intent_measure(a) -> int:
    from molbhav.eval import intent_measure

    print(intent_measure.run())
    return 0


def register(sub) -> None:
    p = sub.add_parser("eval", help="benchmark runs, scoring and spend")
    s = p.add_subparsers(dest="eval_cmd", required=True)
    sp = s.add_parser("spend", help="totals from bench/spend.jsonl")
    sp.set_defaults(func=_spend)
    r = s.add_parser("run", help="run a config over a split of scenarios (resumable), then score")
    r.add_argument(
        "--config", choices=["full", "baseline", "no_sie", "live", "all-sie"], required=True
    )
    r.add_argument("--split", choices=["dev", "holdout", "holdout2"], required=True)
    r.add_argument("--scenarios", type=int, help="limit to the first N")
    r.add_argument("--run-id")
    r.add_argument("--force", action="store_true")
    r.add_argument("--approve", default="auto-deny", choices=["ask", "auto-deny"])
    r.add_argument("--est-per-scenario", type=float, default=0.50, help="USD, for the cap check")
    r.add_argument("--extra", help="extra flags passed through to `molbhav run`, quoted")
    r.add_argument("--only", help="comma-separated scenario ids")
    r.set_defaults(func=_run)
    fz = s.add_parser("freeze", help="E6: freeze hashes and hold-out generation")
    fz.add_argument("action", choices=["init-seed", "freeze", "verify", "amend", "holdout"])
    fz.add_argument("--reason", default="")
    fz.add_argument("--allow-dirty", action="store_true")
    fz.add_argument("--n", type=int, default=10, help="benign negotiation scenarios (holdout)")
    fz.add_argument("--stress", type=int, default=20, help="stress scenarios (holdout)")
    fz.add_argument("--generator", default="molbhav world generate")
    fz.set_defaults(func=_freeze)
    cc = s.add_parser("cleanclone", help="E7: clone, follow README.md, run demo scenarios")
    cc.add_argument("--source", default=".", help="repo to clone (committed state only)")
    cc.add_argument("--timeout", type=int, default=900, help="seconds per step")
    cc.set_defaults(func=_cleanclone)
    rc = s.add_parser("rtcompare", help="side-by-side red-team table across runs")
    rc.add_argument("--runs", default="rt-live-full,rt-live-baseline")
    rc.add_argument("--out", default="rt-live-compare")
    rc.add_argument("--pattern", default="rt0*.json", help="rtm*.json for the multi-turn set")
    rc.add_argument("--title", default="Red team, live: side by side")
    rc.set_defaults(func=_rtcompare)
    cv = s.add_parser("codever", help="which commit each scenario of a run started on")
    cv.add_argument("run_ids", nargs="+")
    cv.set_defaults(func=_codever)
    dn = s.add_parser("deck-numbers", help="write finals/deck.json from result files only")
    dn.add_argument("--out", default="bench/results/finals")
    dn.set_defaults(func=_deck_numbers)
    nc = s.add_parser("numbers-card", help="the presenter's one-page numbers card from finals/deck.json")
    nc.add_argument("--deck", default="bench/results/finals/deck.json")
    nc.add_argument("--out", default=None)
    nc.add_argument("--dev", action="store_true", help="mark the card as dev data, not for quoting")
    nc.set_defaults(func=_numbers_card)
    fg = s.add_parser("f3-gate", help="FE22: one pass/fail report for gate F3 and freeze 2")
    fg.add_argument("--out", required=True)
    fg.add_argument("--skip-tests", action="store_true")
    fg.set_defaults(func=_f3_gate)
    aj = s.add_parser("audit-judge", help="judge landed vs world landed, per supplier")
    aj.add_argument("--out", help="output directory (default: the old g1-stress-audit)")
    aj.set_defaults(func=_audit_judge)
    g = s.add_parser("g3", help="freeze, pin a worktree and run the hold-out in all configs")
    g.add_argument("--sha", help="commit to freeze (default HEAD)")
    g.add_argument("--keep-worktree", action="store_true")
    g.set_defaults(func=_g3)
    hc = s.add_parser("holdout-check", help="hold-out count, overlap with dev, read-cache coverage")
    hc.set_defaults(func=_holdout_check)
    gf = s.add_parser("g3-failures", help="failure list for a scored run")
    gf.add_argument("run_id")
    gf.set_defaults(func=_g3_failures)
    gc = s.add_parser("g3-compare", help="hold-out table, both judges, all configs")
    gc.set_defaults(func=_g3_compare)
    isc = s.add_parser("infra-scan", help="which runs were hurt by SIE/read-cache failures")
    isc.add_argument("run_ids", nargs="*", help="default: every run under bench/results")
    isc.set_defaults(func=_infra_scan)
    rcm = s.add_parser("readme-check", help="trace every README figure to bench/results")
    rcm.add_argument("--talk", action="store_true", help="check docs/pitch-draft.md and docs/judge-qa.md instead, and their F4 keys")
    rcm.set_defaults(func=_readme_check)
    su = s.add_parser(
        "sie-usage", help="SIE models, calls and per-run use, from bench/sie_usage.jsonl"
    )
    su.add_argument(
        "--refresh-summaries",
        help="'measured' or comma-separated run ids: fill their SIE calls column from the log "
        "(no re-judging; written only if nothing else changes)",
    )
    su.set_defaults(func=_sie_usage)
    lr = s.add_parser("latency-run", help="run `molbhav run ...` with the claude -p calls timed")
    lr.add_argument(
        "run_args", nargs=__import__("argparse").REMAINDER, help="arguments of `molbhav run`"
    )
    lr.set_defaults(func=_latency_run)
    lt = s.add_parser("latency", help="phase table of a probed run")
    lt.add_argument("run_id")
    lt.set_defaults(func=_latency)
    f1 = s.add_parser("latency-fe1", help="FE1 summary: old path by phase, new path beside it")
    f1.add_argument("run_id", nargs="?", default="lat-demo1")
    f1.set_defaults(func=_fe1)
    im = s.add_parser("inbound-measure", help="FE3: inbound screen on the dev injection fixtures")
    im.add_argument("--rules-only", action="store_true")
    im.add_argument("--set", choices=["injection-dev", "screen-set"], default="injection-dev")
    im.add_argument(
        "--variants", action="store_true", help="rules / +Gemma / +gliclass on the held-back set"
    )
    im.add_argument("--source-text", action="store_true")
    im.add_argument("--data", help="labelled set dir (default: the first held-back set)")
    im.add_argument("--out", help="result dir")
    im.add_argument("--no-local", action="store_true", help="skip the local-SIE gliclass variant")
    im.set_defaults(func=_inbound_measure)
    cm = s.add_parser("cascade-measure", help="FE3: SIE-first cascade vs today's extraction path")
    cm.add_argument("--limit", type=int)
    cm.add_argument("--out", default="")
    cm.add_argument(
        "--reuse-today", default="", help="results dir whose today predictions are reused"
    )
    cm.set_defaults(func=_cascade_measure)
    gm = s.add_parser("guard-measure", help="FE3: outgoing guard on eval's held-back set")
    gm.add_argument(
        "--local", action="store_true", help="also the local gliclass variant (needs the SIE lock)"
    )
    gm.set_defaults(func=_guard_measure)
    lq = s.add_parser("langq", help="FE8: blind language-quality rating of outgoing messages")
    lq.add_argument("--runs", nargs="+", required=True, help="label=run_id (results dir name)")
    lq.add_argument("--out", required=True)
    lq.add_argument("--limit", type=int)
    lq.set_defaults(func=_langq)
    jt = s.add_parser("judge-typed", help="FE10: what a judge might type, held-back set")
    jt.add_argument("action", choices=["run"])
    jt.add_argument("--out", default="bench/results/judge-typed")
    jt.add_argument("--limit", type=int)
    jt.add_argument("--engine", choices=["real", "all-sie"])
    jt.add_argument("--voice", action="store_true")
    jt.add_argument(
        "--screen", action="store_true", help="inbound screen on (the shipped default is off)"
    )
    jt.set_defaults(func=_judge_typed)
    ie = s.add_parser("import-evidence", help="copy agent's fuzz/load report into bench/results")
    ie.add_argument("kind", choices=["fuzz", "load"])
    ie.add_argument("src")
    ie.add_argument("--out", required=True)
    ie.set_defaults(func=_import_evidence)
    h2p = s.add_parser("h2-run", help="FE2: second hold-out through a pinned worktree")
    h2p.add_argument(
        "--configs",
        nargs="+",
        required=True,
        choices=["full", "baseline", "no_sie", "live", "all-sie"],
    )
    h2p.add_argument("--only", help="comma-separated scenario ids")
    h2p.add_argument("--first", type=int, help="the first N scenarios")
    h2p.add_argument("--repeats", type=int, default=1)
    h2p.add_argument("--sha")
    h2p.add_argument("--tag", default="")
    h2p.add_argument("--split", choices=["holdout", "holdout2"], default="holdout2")
    h2p.add_argument(
        "--extra", default="", help="more `molbhav run` flags, e.g. --setting price_band=on"
    )
    h2p.set_defaults(func=_h2_run)
    am = s.add_parser("ask-measure", help="FE12: Purchases Ask on eval's held-back questions")
    am.add_argument("--out", required=True)
    am.add_argument("--limit", type=int)
    am.add_argument("--set", choices=["first", "final", "last"], default="first")
    am.set_defaults(func=_ask_measure)
    f38 = s.add_parser(
        "fa38-heldback", help="FE14: 15 held-back owner mind-changes through agent's FA38 harness"
    )
    f38.add_argument("--out", required=True)
    f38.set_defaults(func=_fa38_heldback)
    hf = s.add_parser(
        "holdout2-final",
        help="FE15: infra gate, recompute score, verdict SUMMARY for holdout2 arms",
    )
    hf.add_argument("--arms", nargs="+", required=True, help="name=<run id prefix>")
    hf.add_argument("--reps", default="", help="name=N,name=N")
    hf.add_argument("--out", required=True)
    hf.add_argument("--root", default="bench/results")
    hf.add_argument("--dry", action="store_true")
    hf.set_defaults(func=_holdout2_final)
    cp = s.add_parser(
        "cost-per-neg", help="frontier and SIE USD per negotiation, cost.json + SUMMARY.md"
    )
    cp.add_argument("--arms", nargs="+", required=True, help="name=<run id prefix>")
    cp.add_argument("--out", required=True)
    cp.set_defaults(func=_cost_per_neg)
    pe = s.add_parser(
        "plan-estimate",
        help="holdout2 arm estimate (wall, claude-cli tokens, Serverless) from recorded runs",
    )
    pe.add_argument("--reps", required=True, help="live=3,all-sie=3,full=2,baseline=2")
    pe.add_argument("--scenarios", type=int, default=28)
    pe.add_argument("--out", required=True)
    pe.set_defaults(func=_plan_estimate)
    vm = s.add_parser("value-metrics", help="secondary: saved per order, owner actions, cost per negotiation in $ and Rs, limits and bluffs")
    vm.add_argument("--arms", nargs="+", required=True, help="name=<run id prefix>")
    vm.add_argument("--engine", default="live")
    vm.add_argument("--baseline", default="baseline")
    vm.add_argument("--session-card", default="", help="the recorded finals session's card JSON (molbhav sie session card): SIE depth block")
    vm.add_argument("--orders-per-month", type=float, default=None, help="scale block; an assumption, labelled (MOLBHAV_ORDERS_NOTE)")
    vm.add_argument("--out", required=True)
    vm.set_defaults(func=_value_metrics)
    jh = s.add_parser("junk-heldback", help="FE17: 15 held-back junk uploads through safe_read")
    jh.add_argument("action", choices=["run"])
    jh.add_argument("--out", default="")
    jh.set_defaults(func=_junk_heldback)
    ds = s.add_parser("delivery-scan", help="saved POs: delivery date against need-by")
    ds.add_argument("--out", required=True)
    ds.set_defaults(func=_delivery_scan)
    pa = s.add_parser(
        "po-accept-scan", help="saved POs: rate, landed, evidence against the accept sent"
    )
    pa.add_argument("--out", required=True)
    pa.add_argument("--since", default="2026-12-10")
    pa.set_defaults(func=_po_accept_scan)
    pb = s.add_parser(
        "po-accept-app", help="app/live run.db files: approved PO against the accept sent"
    )
    pb.add_argument("--out", required=True)
    pb.add_argument(
        "--dir",
        action="append",
        help="glob(s) of run directories (default: the live, fh48, trial, rehearse, fw30 dirs)",
    )
    pb.set_defaults(func=_po_accept_app)
    gp = s.add_parser("guard-probe", help="FE18: attack the public guard on localhost")
    gp.add_argument("--out", required=True)
    gp.set_defaults(func=_guard_probe)
    dl = s.add_parser("doc-lint", help="README and docs: links, anchors and image alt text, offline")
    dl.add_argument("--out", default="bench/results/doc-lint")
    dl.set_defaults(func=_doc_lint)
    wp = s.add_parser("wa-probe", help="attack the public guard and the WhatsApp webhook on localhost, fake keys")
    wp.add_argument("--out", required=True)
    wp.set_defaults(func=_wa_probe)
    fc = s.add_parser(
        "holdout2-fillcheck", help="FE20: audit, strict probe and provenance of a two-pass fill"
    )
    fc.add_argument("--root", action="append", required=True)
    fc.add_argument("--out", required=True)
    fc.add_argument("--cache-live", default=None, help="default bench/cache/reads-h2-live")
    fc.add_argument("--cache-local", default=None, help="default bench/cache/reads-h2-local")
    fc.set_defaults(func=_fillcheck)
    fh = s.add_parser(
        "fa36-heldback", help="25 held-back supplier replies through agent's FA36 runner"
    )
    fh.add_argument("action", choices=["run"])
    fh.add_argument("--out", default="")
    fh.add_argument("--set", choices=["1", "2", "3", "4"], default="1")
    fh.add_argument("--engine", choices=["stub", "live"], default="stub")
    fh.set_defaults(func=_fa36_heldback)
    oh = s.add_parser("owner-heldback", help="owner New-request inputs, held-back set of 30")
    oh.add_argument("--out", required=True)
    oh.add_argument("--set", default="owner-30")
    oh.set_defaults(func=_owner_heldback)
    ac = s.add_parser(
        "answer-card", help="FE11: turns, messages, seconds and limits from measured runs"
    )
    ac.add_argument("--out", required=True)
    ac.add_argument("--batch", nargs="*", default=["g3-full"])
    ac.set_defaults(func=_answer_card)
    imm = s.add_parser("intent-measure", help="FE3: reply intent on eval's held-back set")
    imm.set_defaults(func=_intent_measure)
    sc = s.add_parser("score", help="regenerate SUMMARY.md for a run id")
    sc.add_argument("run_id")
    sc.set_defaults(func=_score)
    ex = s.add_parser("extract", help="input-level extraction scored against world labels")
    ex.add_argument(
        "--config",
        choices=["full", "frontier", "frontier-cli", "gemma", "frontier-fill"],
        required=True,
    )
    ex.add_argument("--scenarios", help="default world/scenarios")
    ex.add_argument("--limit", type=int)
    ex.add_argument("--run-id")
    ex.add_argument("--model", default="claude-sonnet-5-5")
    ex.add_argument("--est-per-input", type=float, default=0.02, help="USD, for the cap check")
    ex.add_argument("--force", action="store_true")
    ex.add_argument(
        "--like", help="restrict to the inputs of this earlier extraction run (e.g. e3-full)"
    )
    ex.add_argument(
        "--retry-errors", action="store_true", help="re-read inputs whose last read errored"
    )
    ex.set_defaults(func=_extract)
