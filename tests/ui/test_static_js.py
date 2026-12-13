"""Every inline script in the console's static pages must parse: one bad line leaves the whole page blank."""
import json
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


def test_el_drops_false_boolean_attributes():
    """el('button',{disabled:false}) must leave the button enabled: setAttribute('disabled', false) disables it."""
    import shutil
    import subprocess

    if not shutil.which("node"):
        pytest.skip("node not installed")
    for page in ("console.html", "supplier.html", "judge.html"):
        html = (STATIC / page).read_text()
        i = html.index("function el(")
        fn = html[i:html.index("\n", i)]
        js = ("class N{constructor(t){this.t=t;this.at={}}setAttribute(k,v){this.at[k]=String(v)}append(){}};"
              "globalThis.Node=N;const document={createElement:(t)=>new N(t),createTextNode:(x)=>x};"
              + fn + ";const a=el('button',{disabled:false}),b=el('button',{disabled:true});"
              "console.log(JSON.stringify([a.at,b.at]))")
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
        assert json.loads(out) == [{}, {"disabled": ""}], page
