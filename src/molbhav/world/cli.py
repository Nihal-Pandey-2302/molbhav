"""`molbhav world generate --seed N --n K --out DIR`: seeded scenario generator (W5)."""

from __future__ import annotations

from pathlib import Path


def _gen(args) -> int:
    from molbhav.world.generate import generate

    ids = generate(args.seed, args.n, Path(args.out), prefix=args.prefix)
    print("\n".join(ids))
    return 0


def register(sub) -> None:
    p = sub.add_parser("world", help="world commands").add_subparsers(dest="world_cmd")
    g = p.add_parser("generate", help="generate fresh scenarios from a seed")
    g.add_argument("--seed", type=int, required=True)
    g.add_argument("--n", type=int, default=10)
    g.add_argument("--out", required=True)
    g.add_argument("--prefix", default="g")
    g.set_defaults(func=_gen)
