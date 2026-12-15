"""FA28 at the console: resume_all runs once at start, its run ids reach /api/runs, and a failure never stops the console."""
import json
import shutil

from molbhav.agent import live
from molbhav.ui import server


def _index(root, *run_ids):
    """The live root's index of record, as console.live_start writes it (FH50)."""
    with (root / server.console.INDEX).open("a") as f:
        for r in run_ids:
            f.write(json.dumps({"run_id": r, "dir": str((root / r).resolve()), "started": "t"}) + "\n")


def test_resumed_runs_are_kept_for_the_owner(monkeypatch, tmp_path):
    monkeypatch.delenv("MOLBHAV_NO_RESUME", raising=False)
    monkeypatch.setattr(server.console, "live_root", lambda: tmp_path)
    _index(tmp_path)
    seen = []
    monkeypatch.setattr(live, "resume_all", lambda root: seen.append(root) or ["live-a", "live-b"])
    assert server.resume_sessions() == ["live-a", "live-b"] and seen == [tmp_path]
    assert server.RESUMED == ["live-a", "live-b"]


def test_a_failed_resume_does_not_stop_the_console(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("MOLBHAV_NO_RESUME", raising=False)
    monkeypatch.setattr(server.console, "live_root", lambda: tmp_path)

    _index(tmp_path)

    def boom(root):
        raise OSError("disk")
    monkeypatch.setattr(live, "resume_all", boom)
    assert server.resume_sessions() == []
    assert "could not resume" in capsys.readouterr().out


def test_nothing_to_resume_in_an_empty_live_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(server.console, "live_root", lambda: tmp_path)
    assert server.resume_sessions() == []


def test_demo_drivers_can_switch_resume_off(monkeypatch, tmp_path):
    monkeypatch.setattr(server.console, "live_root", lambda: tmp_path)
    monkeypatch.setenv("MOLBHAV_NO_RESUME", "1")
    monkeypatch.setattr(live, "resume_all", lambda root: (_ for _ in ()).throw(AssertionError("must not run")))
    assert server.resume_sessions() == []


def _session(root, run_id, status):
    import sqlite3
    d = root / run_id
    d.mkdir()
    c = sqlite3.connect(d / "run.db")
    c.execute("create table sessions (status text)")
    c.execute("insert into sessions values (?)", (status,))
    c.commit()
    c.close()


def _rid(hours_ago):
    import time
    return "live-" + time.strftime("%Y%m%d-%H%M%S", time.gmtime(time.time() - hours_ago * 3600)) + "-abcd"


def test_an_old_session_still_marked_running_blocks_resume(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("MOLBHAV_NO_RESUME", raising=False)
    monkeypatch.setattr(server.console, "live_root", lambda: tmp_path)
    monkeypatch.setattr(live, "resume_all", lambda root: (_ for _ in ()).throw(AssertionError("must not run")))
    old, new = _rid(30), _rid(0.2)
    _session(tmp_path, old, "running")
    _session(tmp_path, new, "running")
    _index(tmp_path, old, new)
    assert server.resume_sessions() == []
    assert "fresh MOLBHAV_LIVE_DIR" in capsys.readouterr().out


def test_recent_sessions_resume_and_finished_old_ones_do_not_block(monkeypatch, tmp_path):
    monkeypatch.delenv("MOLBHAV_NO_RESUME", raising=False)
    monkeypatch.setattr(server.console, "live_root", lambda: tmp_path)
    monkeypatch.setattr(live, "resume_all", lambda root: ["recent"])
    old, new = _rid(30), _rid(0.2)
    _session(tmp_path, old, "done")
    _session(tmp_path, new, "running")
    _index(tmp_path, old, new)
    assert server.resume_sessions() == ["recent"]


# FH50 (coord, after ship's slip at 20:07 on 14 Dec): a copied session is never resumed and never written to.

def _never(root, **kw):
    raise AssertionError("must not resume")


def test_a_copied_session_in_a_folder_with_no_index_is_not_resumed(monkeypatch, tmp_path, capsys):
    """The slip: a recent rehearsal session copied into a scratch folder and served for a screenshot."""
    monkeypatch.delenv("MOLBHAV_NO_RESUME", raising=False)
    monkeypatch.setattr(server.console, "live_root", lambda: tmp_path)
    monkeypatch.setattr(live, "resume_all", _never)
    _session(tmp_path, _rid(0.5), "running")
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path))
    assert server.resume_sessions() == []
    assert "has no runs-index.jsonl" in capsys.readouterr().out


def test_the_default_root_with_no_index_says_nothing(monkeypatch, tmp_path, capsys):
    """world's repo walk: a judge's first `ui serve` must not print a note naming the user's home folder."""
    monkeypatch.delenv("MOLBHAV_NO_RESUME", raising=False)
    monkeypatch.delenv("MOLBHAV_LIVE_DIR", raising=False)
    monkeypatch.setattr(server.console, "live_root", lambda: tmp_path)
    monkeypatch.setattr(live, "resume_all", _never)
    _session(tmp_path, _rid(0.5), "running")
    assert server.resume_sessions() == []
    assert capsys.readouterr().out == ""


def test_tilde_hides_the_home_folder():
    from pathlib import Path
    assert server._tilde(Path.home() / ".cache/molbhav/live") == "~/.cache/molbhav/live"
    assert server._tilde(Path("/tmp/x")) == "/tmp/x"


def test_a_copy_dropped_into_the_days_root_is_read_only_and_blocks_resume(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("MOLBHAV_NO_RESUME", raising=False)
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path))
    mine, copy = _rid(0.2), _rid(0.3)
    _session(tmp_path, mine, "running")
    _session(tmp_path, copy, "running")
    _index(tmp_path, mine)
    if "only" in __import__("inspect").signature(live.resume_all).parameters:
        seen = {}
        monkeypatch.setattr(live, "resume_all", lambda root, max_age_s=None, only=None: seen.update(only=only) or only)
        assert server.resume_sessions() == [mine] and seen["only"] == [mine]
    else:  # agent's resume_all cannot skip one: nothing is resumed and the console says why
        monkeypatch.setattr(live, "resume_all", _never)
        assert server.resume_sessions() == []
        assert copy in capsys.readouterr().out
    assert server.console.read_only(mine) is None
    assert "copy of a negotiation" in server.console.read_only(copy)


def test_a_whole_root_copied_elsewhere_keeps_nothing_of_record(monkeypatch, tmp_path):
    """Copying the day's folder copies its index too; the index names the original folders, so the copy is not it."""
    monkeypatch.delenv("MOLBHAV_NO_RESUME", raising=False)
    day = tmp_path / "day"
    day.mkdir()
    rid = _rid(0.2)
    _session(day, rid, "running")
    _index(day, rid)
    copy = tmp_path / "copy"
    shutil.copytree(day, copy)
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(copy))
    monkeypatch.setattr(live, "resume_all", _never)
    assert server.resume_sessions() == []
    assert server.console.read_only(rid)
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(day))
    assert server.console.read_only(rid) is None


def test_live_start_writes_the_index_of_record(monkeypatch, tmp_path):
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path))

    class Agent:
        @staticmethod
        def start(request, root):
            (root / "live-20261214-000000-abcd").mkdir()
            return "live-20261214-000000-abcd"
    monkeypatch.setattr(server.console, "_agent_live", lambda: Agent)
    rid = server.console.live_start({"items": []})["run_id"]
    assert server.console.of_record(rid) and server.console.index_of_record() == {rid: str((tmp_path / rid).resolve())}


def test_the_server_refuses_to_write_to_a_copied_session(monkeypatch, tmp_path):
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer
    from pathlib import Path

    from molbhav.ui import fixture
    from molbhav.ui.server import make_handler
    monkeypatch.setenv("MOLBHAV_LIVE_DIR", str(tmp_path))
    mine, copy = _rid(0.2), _rid(0.3)
    _session(tmp_path, mine, "done")
    _session(tmp_path, copy, "done")
    _index(tmp_path, mine)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(tmp_path / "none.db", fixture.BUYER, fixture.CATALOGUE,
                                                              Path(__file__).parents[2], copy))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        for path, body in [("/api/decide", {"run": copy, "ref": "x", "kind": "po", "decision": "approve"}),
                           ("/api/console/stop", {"run": copy}),
                           ("/api/supplier/say", {"run": copy, "supplier": "S01", "text": "hi"})]:
            req = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}{path}", data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
            try:
                urllib.request.urlopen(req, timeout=10)
                raise AssertionError(f"{path} was accepted")
            except urllib.error.HTTPError as e:
                r = json.loads(e.read())
                assert e.code == 409 and r["code"] == "read_only" and "copy of a negotiation" in r["error"], path
    finally:
        srv.shutdown()
