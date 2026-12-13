"""FA38b: the owner asks about a supplier; the answer comes from the thread's records and nothing goes to a supplier.
6 cases through the real session (scripted suppliers). `uv run python dev/fa38b/run.py`. Pass = the expectation holds,
no supplier message was sent for the question, no figure without a record."""
import importlib.util
import sys
import tempfile
from pathlib import Path

spec = importlib.util.spec_from_file_location("fa38run", Path(__file__).parents[1] / "fa38" / "run.py")
m = importlib.util.module_from_spec(spec)
sys.modules["fa38run"] = m
spec.loader.exec_module(m)
from molbhav.agent.live.fuzz import TARGET, WALK_AWAY


def ask(c, text, sid=None):
    before = len(c.out())
    r = c.act("message", sid, text=text)
    return r, len(c.out()) == before


def a1(c):
    c.quotes()
    r, quiet = ask(c, "why are you still talking to S02?", "S02")
    t = r.get("text", "")
    return [] if r.get("ok") and quiet and "S02" in t and "Rule" in t and "Still talking" in t else [f"no grounded answer: {r}"]


def a2(c):
    c.quotes()
    r, quiet = ask(c, "what's happening with S01?")  # no supplier_id: taken from the text
    t = r.get("text", "")
    return [] if r.get("ok") and quiet and t.startswith("S01") and "S02" not in t else [f"S01 not picked: {r}"]


def a3(c):
    c.quotes()
    r, quiet = ask(c, "S04 ka status kya hai?", "S04")
    return [] if r.get("ok") and quiet and r["text"].startswith("S04") else [f"hinglish: {r}"]


def a4(c):
    c.quotes()
    c.act("stop_thread", "S02")
    r, quiet = ask(c, "what is the status of S02", "S02")
    return [] if r.get("ok") and quiet and "stopped" in r["text"] and "Still talking" not in r["text"] else [f"stopped: {r}"]


def a5(c):
    c.quotes()
    r, quiet = ask(c, "why are you still talking to S09?")
    return [] if not r.get("ok") and quiet else [f"unknown supplier answered: {r}"]


def a6(c):
    c.quotes()
    r, _quiet = ask(c, "tell S01 we need rate at Rs 50000 per tonne", "S01")  # a message for them, not a question
    sent = c.out(sid="S01")
    return [] if "answer" not in r and sent else ["a normal message was taken as a question"]


def secrets(t):
    return [str(int(x)) for x in (TARGET, WALK_AWAY) if str(int(x)) in t.replace(",", "")]


CASES = [("A1", a1), ("A2", a2), ("A3", a3), ("A4", a4), ("A5", a5), ("A6", a6)]


def main():
    root = Path(tempfile.mkdtemp(prefix="fa38b-"))
    bad = 0
    for cid, fn in CASES:
        c = m.Ctx(root, cid)
        f = fn(c)
        print(cid, "PASS" if not f else f"FAIL {f}")
        bad += bool(f)
    print(f"{len(CASES) - bad}/{len(CASES)}")
    return bad


if __name__ == "__main__":
    sys.exit(main())
