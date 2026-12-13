"""FA38: the owner changes their mind mid-negotiation. The 20 dev cases of dev/fa38 are the tests: each runs through the
real session with scripted suppliers and checks its own expectation plus no leak, no unsupported claim, no accept without
the owner."""

import importlib.util
import tempfile
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("fa38_run", Path(__file__).resolve().parents[2] / "dev" / "fa38" / "run.py")
fa38 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fa38)


@pytest.mark.parametrize("case", fa38.CASES, ids=[c[0] for c in fa38.CASES])
def test_the_owner_changing_their_mind(case):
    with tempfile.TemporaryDirectory() as t:
        r = fa38.run_case(*case, Path(t))
    assert r["ok"], r["why"]
