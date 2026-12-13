"""FA28 at the console: resume_all runs once at start, its run ids reach /api/runs, and a failure never stops the console."""
from molbhav.agent import live
from molbhav.ui import server


def test_resumed_runs_are_kept_for_the_owner(monkeypatch, tmp_path):
    monkeypatch.setattr(server.console, "live_root", lambda: tmp_path)
    seen = []
    monkeypatch.setattr(live, "resume_all", lambda root: seen.append(root) or ["live-a", "live-b"])
    assert server.resume_sessions() == ["live-a", "live-b"] and seen == [tmp_path]
    assert server.RESUMED == ["live-a", "live-b"]


def test_a_failed_resume_does_not_stop_the_console(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(server.console, "live_root", lambda: tmp_path)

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
