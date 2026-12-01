"""`molbhav` command. Coordinator-owned; don't edit.

Each area adds its own commands in `src/molbhav/<area>/cli.py` by defining
`register(subparsers)` and setting `func=<callable(args) -> int>` on its parsers.
"""

from __future__ import annotations

import argparse
import importlib

AREAS = [
    "world", "sim", "sie", "intake", "match",
    "ledger", "negotiate", "policy", "store", "agent",
    "eval", "ui",
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="molbhav")
    sub = parser.add_subparsers(dest="command")
    for area in AREAS:
        name = f"molbhav.{area}.cli"
        try:
            mod = importlib.import_module(name)
        except ModuleNotFoundError as exc:
            if exc.name not in (name, f"molbhav.{area}"):  # a real import error inside an area
                raise
            continue
        mod.register(sub)
    args = parser.parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        parser.print_help()
        return 2
    return int(func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
