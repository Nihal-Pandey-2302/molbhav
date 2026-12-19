"""deck-numbers refuses to mix arms: value.json's engine must equal MOLBHAV_FINAL_ENGINE (2026-12-19)."""
import json

import pytest

from molbhav.eval import deck_numbers as dn


def test_value_figures_refuse_another_engine(tmp_path, monkeypatch):
    f = tmp_path / "value.json"
    f.write_text(json.dumps({"engine": "live", "arms": {"all-sie": {}}}))
    monkeypatch.setattr(dn, "VALUE_FILE", f)
    monkeypatch.setattr(dn, "FINAL_ENGINE", "all-sie")
    with pytest.raises(SystemExit, match="rerun value-metrics"):
        dn.value_figures()
