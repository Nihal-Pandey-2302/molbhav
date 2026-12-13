from molbhav.sie.client import run_tags, step, usage_context


def test_msg_id_and_step_tags_nest():
    assert "msg_id" not in run_tags()
    with usage_context(msg_id="M7"):
        assert run_tags()["msg_id"] == "M7" and "step" not in run_tags()

        @step("guard")
        def f():
            return run_tags()

        t = f()
        assert t["msg_id"] == "M7" and t["step"] == "guard"
    assert "msg_id" not in run_tags()
