import importlib
import pkgutil

import molbhav.eval as pkg


def test_every_eval_module_imports():
    failed = []
    for m in pkgutil.iter_modules(pkg.__path__):
        try:
            importlib.import_module(f"molbhav.eval.{m.name}")
        except Exception as e:  # noqa: BLE001
            failed.append(f"{m.name}: {type(e).__name__}: {e}")
    assert not failed, failed
