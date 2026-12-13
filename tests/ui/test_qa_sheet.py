"""FH28: the Q&A sheet's numbers come from the result files, and every answer is at most two sentences."""
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("qa_sheet", ROOT / "demo" / "qa_sheet.py")
qa_sheet = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qa_sheet)


def test_twelve_answers_each_with_a_source_and_two_sentences():
    f, src = qa_sheet.facts()
    items = qa_sheet.qa(f)
    assert len(items) == 12
    for key, _q, answer in items:
        assert src[key], key
        assert len(re.findall(r"(?<=[.?!])\s+(?=[A-Z])", answer)) <= 1, key
        assert "{" not in answer and "None" not in answer, key


def test_sheet_numbers_match_their_files(tmp_path):
    f, _ = qa_sheet.facts()
    card = (ROOT / "bench/results/answer-card-2026-12-14/SUMMARY.md").read_text()
    assert f"| `max_rounds` | {f['max_rounds']} |" in card
    assert f["guard_bad"] <= f["guard_bad_n"] and f["guard_pd"] <= f["guard_pd_n"]
    qa_sheet.main(["--out", str(tmp_path), "--no-pdf"])
    md = (tmp_path / "QA.md").read_text()
    assert md.count("Source: ") == 12 and f"{f['typed_ok']} of {f['typed_n']}" in md
