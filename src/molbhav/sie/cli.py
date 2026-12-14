"""`molbhav sie preflight | warm --final | share | cost`."""

from __future__ import annotations


def _preflight(a) -> int:
    from molbhav.sie.preflight import main

    return main()


def _warm(a) -> int:
    from molbhav.sie.warm_final import main

    return main(a.every, a.once, a.stop_file)


def _prewarm(a) -> int:
    from molbhav.sie.prewarm import main

    return main(a.run, a.media, a.measure, a.out)


def _share(a) -> int:
    from molbhav.sie.share import main

    return main(a.session_dir, a.out)


def _cost(a) -> int:
    from molbhav.sie.cost import main

    return main(a.path, a.out)


def register(sub) -> None:
    s = sub.add_parser("sie", help="SIE day-of tools: preflight, warm --final, share")
    ss = s.add_subparsers(dest="sie_cmd")
    p = ss.add_parser("preflight", help="GO / NO-GO per check for the final; exit 1 on any NO-GO")
    p.set_defaults(func=_preflight)
    w = ss.add_parser("warm", help="hold the resident set loaded and Serverless warm")
    w.add_argument("--final", action="store_true", required=True)
    w.add_argument("--every", type=float, default=240.0)
    w.add_argument("--once", action="store_true")
    w.add_argument("--stop-file")
    w.set_defaults(func=_warm)
    pw = ss.add_parser("prewarm", help="FS50: judge-session cold-start warm-up plan; --run warms (or MOLBHAV_PREWARM=1 from the server)")
    pw.add_argument("--run", action="store_true")
    pw.add_argument("--media", action="store_true", help="also warm docling, whisper, photo OCR")
    pw.add_argument("--measure", action="store_true", help="record container memory before and after (book the SIE lock first)")
    pw.add_argument("--out")
    pw.set_defaults(func=_prewarm)
    sh = ss.add_parser("share", help="SIE share of a session's steps as JSON, for the deck")
    sh.add_argument("session_dir")
    sh.add_argument("--out")
    sh.set_defaults(func=_share)
    co = ss.add_parser("cost", help="credits and dollars per model for a session, with SIE's own price quotes")
    co.add_argument("path")
    co.add_argument("--out")
    co.set_defaults(func=_cost)
    cd = ss.add_parser("card", help="the per-session SIE card (calls, share, credits) as JSON")
    cd.add_argument("session_dir")
    cd.set_defaults(func=_card)
    ad = ss.add_parser("advisor", help="SIE's model advisor (recommend, non-billable) next to the models we run")
    ad.set_defaults(func=_advisor)


def _advisor(args) -> int:
    from molbhav.sie import advisor

    print(advisor.table(advisor.run()))
    return 0


def _card(args) -> int:
    from molbhav.sie import session_card

    print(session_card.write(args.session_dir))
    return 0
