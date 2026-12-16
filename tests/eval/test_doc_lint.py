from molbhav.eval import doc_lint as dl


def test_slug_and_problems(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "R.md").write_text("# Results: `full` vs. baseline\n## Voice\n")
    (tmp_path / "pic.png").write_bytes(b"x")
    rd = tmp_path / "README.md"
    rd.write_text(
        "## Limits\n"
        "[ok](#limits) [bad](#nope) [r](docs/R.md#results-full-vs-baseline) [rb](docs/R.md#gone) [m](docs/none.md)\n"
        "![A screenshot of the console](pic.png) ![pic.png](pic.png) ![](pic.png) <img src=\"pic.png\">\n"
        "```\n[skipped](#nothing)\n```\n"
        "[ext](https://example.com/x#y)\n"
    )
    got = [t for _, t in dl.lint_file(rd, tmp_path)]
    assert any("#nope" in t for t in got) and any("#gone" in t for t in got) and any("none.md" in t for t in got)
    assert sum("no real alt" in t for t in got) == 2 and any("<img>" in t for t in got)
    assert not any("#limits" in t or "results-full" in t or "nothing" in t or "example.com" in t for t in got)
