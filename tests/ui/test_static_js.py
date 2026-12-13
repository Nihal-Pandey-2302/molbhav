"""Every inline script in the console's static pages must parse: one bad line leaves the whole page blank."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "src" / "molbhav" / "ui" / "static"


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
@pytest.mark.parametrize("page", sorted(p.name for p in STATIC.glob("*.html")))
def test_inline_scripts_parse(page, tmp_path):
    scripts = re.findall(r"<script>(.*?)</script>", (STATIC / page).read_text(encoding="utf-8"), re.DOTALL)
    js = tmp_path / "page.js"
    js.write_text("\n".join(scripts), encoding="utf-8")
    r = subprocess.run(["node", "--check", str(js)], check=False, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[:600]
