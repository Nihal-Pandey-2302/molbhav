"""FH52 accessibility pass: what the browser probe (demo/review_states.py --a11y, the keyboard probe) found and fixed,
pinned so a later edit can't quietly undo it."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "src" / "molbhav" / "ui" / "static"


def _page(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def test_one_live_region_says_each_new_notice_once():
    html = _page("console.html")
    assert '<div id="sr" class="sr" aria-live="polite"></div>' in html
    assert "function announceNew()" in html and "workStrip();sie();announceNew()}" in html
    # the re-rendered banners lose their own live role, so a screen reader never hears the same notice twice
    body = html[html.index("function announceNew()"):]
    assert "removeAttribute('role')" in body[:600] and "removeAttribute('aria-live')" in body[:600]
    # FA58's "Send anyway?" box is announced through the same region, not as a fresh role=alert on every render
    i = html.index("function confirmBubble(")
    cb = html[i:html.index("\n", html.index("Send anyway')", i))]
    assert "role:'alert'" not in cb and "class:'confirmq" in cb


def test_a_re_render_keeps_the_keyboard_where_it_was():
    html = _page("console.html")
    assert "{const fk=focusKey();render(v,qs.filter(x=>x.answer==null));refocus(fk)}" in html
    assert "function focusKey()" in html and "function refocus(k)" in html


def test_supplier_page_reads_a_new_agent_message_once_and_not_on_first_load():
    html = _page("supplier.html")
    assert '<div id="sr" class="sr" aria-live="polite"></div>' in html
    assert "let HEARD=-1;" in html and "if(HEARD>=0&&ag.length>HEARD)" in html


def test_tap_targets_are_44_px_on_a_phone():
    con, sup = _page("console.html"), _page("supplier.html")
    phone = re.search(r"@media \(max-width:520px\)\{\.btn\{min-height:44px!important\}.*?\}\}", con, re.DOTALL)
    assert phone, "the console's phone block is gone"
    # FH54: Anek's metrics made selects 43 px, so every phone select and input is held at 44 px, and the SIE chips'
    # invisible frame grew to 10 px above and below
    for rule in ("select.input,#navsel,.sentence .input{min-height:44px!important}", "summary{min-height:44px;padding-block:10px}",
                 "button.sie::after{content:'';position:absolute;top:-10px;bottom:-10px"):
        assert rule in phone[0], rule
    # the 20 px supplier checkbox sits in a 44 px label
    assert "card.append(el('label',{class:'ckhit'},ck)" in con and ".sup .ckhit{display:flex;align-items:center;justify-content:center;width:44px;height:44px" in con
    assert "@media (max-width:520px){summary{min-height:44px;padding-block:10px}}" in sup


def test_voice_note_players_show_the_focus_ring():
    for page in ("console.html", "supplier.html"):
        assert re.search(r"audio:focus-visible\{outline:3px solid var\(--(green|brand)\)", _page(page)), page  # FH54: neel ring


def test_review_script_audits_targets_and_live_regions():
    src = (ROOT / "demo" / "review_states.py").read_text(encoding="utf-8")
    assert "return JSON.stringify({contrast:out,unnamed,order,small,live})" in src


def test_supplier_copy_reads_the_way_a_pune_or_delhi_supplier_writes():
    """FH52(3): no formal or machine-translated words in the supplier page's fixed strings, the brand in Latin (in
    Devanagari it reads as the word 'haggling'), and the failure line the same for a photo, a PDF or a voice note."""
    html = _page("supplier.html")
    block = html[html.index("const L={"):html.index("}};", html.index("const L={"))]
    for formal in ("संदेश", "कनेक्शन", "मोलभाव", "अनुमति", "परवानगी", "उपलब्ध", "सामान्य से", "{k} nahi gaya", "{k} गेला नाही", "{k} नहीं गया"):
        assert formal not in block, formal
    for line in ("{k} भेजने में दिक्कत: नेटवर्क नहीं है।", "{k} पाठवताना अडचण: नेटवर्क नाही.", "{k} bhejne mein dikkat: network nahi hai.",
                 "आपके मैसेज पहुँच गए हैं।", "तुमचे मेसेज पोहोचले आहेत."):
        assert line in block, line
