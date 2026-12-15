"""The Approve/Reject reach probe flags a bar pushed off-screen and a covered button, and passes a good bar."""

import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from molbhav.eval.approve_reach import REACH_JS

CHROME = shutil.which("google-chrome")
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs headless Chrome")

BAR = ('<div id="pobar" style="position:fixed;left:0;right:0;{pos}"><button aria-label="Reject this purchase">✕</button>'
       "<button>✓ Approve</button></div>")


def probe(body: str) -> str:
    html = f"<body style='margin:0'>{body}<pre id=o></pre><script>document.getElementById('o').textContent={REACH_JS}</script>"
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "p.html"
        f.write_text(html)
        r = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", "--window-size=390,700", f"--user-data-dir={d}/u",
                            "--dump-dom", f"file://{f}"], capture_output=True, text=True, timeout=60, check=False)
    return r.stdout.split('<pre id="o">')[1].split("</pre>")[0]


def test_bar_inside_the_viewport_passes():
    assert probe(BAR.format(pos="bottom:0")) == ""


def test_bar_pushed_off_screen_is_flagged():
    assert "outside the viewport" in probe(BAR.format(pos="top:5000px"))


def test_button_covered_by_another_element_is_flagged():
    cover = '<div style="position:fixed;inset:0;z-index:9">overlay</div>'
    assert "covered by" in probe(BAR.format(pos="bottom:0") + cover)
