"""Step progress during a run, and changing the workspace folder."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from qalprit.desktop import ensure_workspace
from qalprit.ui_server import create_ui_server
from qalprit.workbench_api import RunJobManager
from tests.fake_driver import FakeDriver
from tests.test_flow_control_and_installed_app import _runner, _spec


def _home_driver() -> FakeDriver:
    driver = FakeDriver()
    driver.add_element("accessibility_id", "home_title")
    for n in (1, 2, 3):
        driver.add_element("accessibility_id", f"row_{n}")
    return driver


def test_progress_counts_steps_across_tests(tmp_path: Path) -> None:
    events: list[dict] = []
    runner = _runner(tmp_path, _home_driver())
    runner.on_progress = events.append
    res = runner.run([_spec([{"assert_visible": "home.title"}] * 2), _spec([{"assert_visible": "home.title"}] * 2)])
    assert res.summary.passed == 2
    assert [(e["test_index"], e["done"], e["pending"], e["total"]) for e in events] == [
        (1, 0, 1, 2), (1, 1, 0, 2), (1, 2, 0, 2), (2, 0, 1, 2), (2, 1, 0, 2), (2, 2, 0, 2),
    ]
    assert events[0]["current"] == "Assert visible home.title"
    assert [e["run_fraction"] for e in events] == [0, 0.25, 0.5, 0.5, 0.75, 1]


def test_progress_total_grows_with_a_block(tmp_path: Path) -> None:
    events: list[dict] = []
    runner = _runner(tmp_path, _home_driver())
    runner.on_progress = events.append
    runner.run([_spec([{"repeat": {"times": 3, "steps": [{"tap": {"target": "list.row", "params": {"n": "${round}"}}}]}}])])
    assert events[0]["total"] == 1
    assert events[-1]["done"] == events[-1]["total"] == 5


def test_a_broken_listener_does_not_fail_the_run(tmp_path: Path) -> None:
    runner = _runner(tmp_path, _home_driver())

    def boom(_event: dict) -> None:
        raise RuntimeError("listener")

    runner.on_progress = boom
    assert runner.run([_spec([{"assert_visible": "home.title"}])]).summary.passed == 1


def test_job_manager_bar_never_moves_back_and_covers_data_rows() -> None:
    mgr = RunJobManager()
    mgr._state.update(running=True, status="running")
    mgr._on_step_progress({"run_fraction": 0.5, "done": 1, "total": 2}, 2, 2, "row b")
    assert mgr.status()["progress_pct"] == 75
    assert mgr.status()["steps"]["row_name"] == "row b"
    mgr._on_step_progress({"run_fraction": 0.0}, 2, 2, "row b")
    assert mgr.status()["progress_pct"] == 75
    mgr._on_step_progress({"run_fraction": 1.0}, 2, 2, "row b")
    assert mgr.status()["progress_pct"] == 99


def test_workspace_folder_changes_but_not_during_a_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QALPRIT_SETTINGS_PATH", str(tmp_path / "settings.json"))
    ws, other = ensure_workspace(tmp_path / "ws"), tmp_path / "other"
    server = create_ui_server(ws, host="127.0.0.1", port=0)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def switch() -> dict:
        req = urllib.request.Request(
            base + "/api/system/preferences",
            data=json.dumps({"workspace_dir": str(other)}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with opener.open(req) as resp:
            return json.loads(resp.read())

    try:
        mgr = server.RequestHandlerClass.keywords["job_manager"]  # type: ignore[attr-defined]
        mgr._state["running"] = True
        with pytest.raises(urllib.error.HTTPError) as err:
            switch()
        assert err.value.code == 400 and "run is in progress" in err.value.read().decode()
        assert not other.exists()
        mgr._state["running"] = False
        assert switch()["workspace_dir"] == str(other.resolve())
        with opener.open(base + "/api/overview") as resp:
            assert json.loads(resp.read())["project_root"] == str(other.resolve())
    finally:
        server.shutdown()
        server.server_close()
