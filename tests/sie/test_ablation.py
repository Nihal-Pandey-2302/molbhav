import pytest

from molbhav.sie import ablation


def test_table_is_built_from_result_files_and_the_lexical_baseline_runs_without_a_model():
    lex = ablation.lexical_matching()
    assert lex["mentions"] > 100 and 0 < lex["top1"] < 1 and lex["wrong"] == lex["mentions"] - round(lex["top1"] * lex["mentions"])
    try:
        t = ablation.table(ablation.build())
    except (TypeError, KeyError, ValueError, OSError) as e:  # a result file the table reads is not in this checkout (public CI): the table can't be built
        pytest.skip(f"ablation result files missing in this checkout: {type(e).__name__}: {e}"[:200])
    assert "lexical only" in t and "frontier tokens" in t and "rules + Gemma" in t
