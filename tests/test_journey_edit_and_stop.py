"""Editing a journey in place, removing variables, and stopping a run."""

from __future__ import annotations

import time
from pathlib import Path

import frontmatter
import pytest

import qalprit.workbench_api as wb_mod
from qalprit.datasets import load_datasets, save_datasets
from qalprit.desktop import ensure_workspace
from qalprit.ui_server import collect_workspace_overview
from qalprit.workbench_api import (
    RunJobManager,
    remove_dataset_variable,
    save_environment_entry,
    save_flow_spec,
    save_test_journey,
)
from tests.fake_driver import FakeDriver

JOURNEY = """---
id: PAY-1
title: Pay
suite: pay
tags: [pay]
platforms: [android]
targets: [device]
auto_accept_alerts: false
priority: P1
reset: none
params: [amount, old]
steps:
- type: {target: pay.amount, value: "${amount}"}
teardown:
- back
---

# PAY-1: Pay

Keep these notes.
"""


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    root = ensure_workspace(tmp_path / "ws")
    (root / "specs" / "pay").mkdir(parents=True)
    (root / "specs" / "pay" / "PAY-1.md").write_text(JOURNEY, encoding="utf-8")
    save_datasets(root, "spec", "PAY-1", {
        "variables": ["amount", "old"],
        "secret_columns": ["old"],
        "rows": [{"name": "a", "values": {"amount": "1", "old": "x"}}, {"name": "b", "values": {"amount": "2"}}],
    })
    return root


def _edit(**kw) -> dict:
    return {"source_path": "specs/pay/PAY-1.md", "id": "PAY-1", "title": "Pay", "suite": "pay", "steps": ["back"], **kw}


def test_new_id_moves_the_journey_and_its_rows(ws: Path) -> None:
    res = save_test_journey(ws, _edit(id="PAY-2"))
    assert res["source_path"] == "specs/pay/PAY-2.md"
    assert not (ws / "specs/pay/PAY-1.md").exists()
    post = frontmatter.load(str(ws / "specs/pay/PAY-2.md"))
    assert post["id"] == "PAY-2"
    assert post["targets"] == ["device"] and post["auto_accept_alerts"] is False and post["priority"] == "P1"
    assert post["params"] == ["amount", "old"] and post["teardown"] == ["back"] and post["reset"] == "none"
    assert "# PAY-2: Pay" in post.content and "Keep these notes." in post.content
    rows = load_datasets(ws, "spec", "PAY-2")
    assert [r.name for r in rows.rows] == ["a", "b"] and rows.secret_columns == ["old"]
    assert load_datasets(ws, "spec", "PAY-1").rows == []
    ids = [s["id"] for s in collect_workspace_overview(ws)["specs"]]
    assert "PAY-2" in ids and "PAY-1" not in ids


def test_new_suite_moves_the_file(ws: Path) -> None:
    save_test_journey(ws, _edit(suite="other"))
    assert not (ws / "specs/pay/PAY-1.md").exists()
    assert frontmatter.load(str(ws / "specs/other/PAY-1.md"))["suite"] == "other"
    assert len(load_datasets(ws, "spec", "PAY-1").rows) == 2


def test_file_name_that_differs_from_the_id_stays(ws: Path) -> None:
    (ws / "specs/pay/PAY-1.md").rename(ws / "specs/pay/pay-basic.md")
    save_test_journey(ws, _edit(source_path="specs/pay/pay-basic.md"))
    assert (ws / "specs/pay/pay-basic.md").is_file() and not (ws / "specs/pay/PAY-1.md").exists()


def test_taken_id_is_refused_and_nothing_changes(ws: Path) -> None:
    save_test_journey(ws, {"id": "PAY-9", "title": "Other", "suite": "smoke", "steps": ["back"]})
    with pytest.raises(ValueError, match="already exists"):
        save_test_journey(ws, _edit(id="PAY-9"))
    assert (ws / "specs/pay/PAY-1.md").read_text(encoding="utf-8") == JOURNEY


def test_bad_step_puts_the_journey_back(ws: Path) -> None:
    with pytest.raises(ValueError):
        save_test_journey(ws, _edit(id="PAY-2", steps=[{"tap": "a.b", "type": "c.d", "wait": 1}, 5]))
    assert (ws / "specs/pay/PAY-1.md").read_text(encoding="utf-8") == JOURNEY
    assert not (ws / "specs/pay/PAY-2.md").exists()
    assert len(load_datasets(ws, "spec", "PAY-1").rows) == 2


def test_source_outside_specs_is_refused(ws: Path) -> None:
    with pytest.raises(ValueError, match="not found"):
        save_test_journey(ws, _edit(source_path="../x.md"))


def test_remove_variable(ws: Path) -> None:
    with pytest.raises(ValueError, match="still use"):
        remove_dataset_variable(ws, "spec", "PAY-1", "amount")
    remove_dataset_variable(ws, "spec", "PAY-1", "old")
    data = load_datasets(ws, "spec", "PAY-1")
    assert data.variables == ["amount"] and data.secret_columns == []
    assert [r.values for r in data.rows] == [{"amount": "1"}, {"amount": "2"}]
    assert frontmatter.load(str(ws / "specs/pay/PAY-1.md"))["params"] == ["amount"]
    with pytest.raises(ValueError, match="not a variable"):
        remove_dataset_variable(ws, "spec", "PAY-1", "old")


def test_remove_variable_the_env_provides(ws: Path) -> None:
    (ws / ".env").write_text("amount=5\n", encoding="utf-8")
    remove_dataset_variable(ws, "spec", "PAY-1", "amount")
    assert "amount" not in load_datasets(ws, "spec", "PAY-1").variables


def test_variables_passed_to_a_workflow_are_found_and_env_names_are_listed(ws: Path) -> None:
    (ws / ".env").write_text("MY_PIN=1234\n", encoding="utf-8")
    save_flow_spec(ws, name="login", params=["user"], steps=[{"wait": 1}])
    save_test_journey(ws, _edit(steps=[{"run_flow": {"flow": "login", "params": {"user": "${who}"}}}]))
    ov = collect_workspace_overview(ws)
    item = next(s for s in ov["specs"] if s["id"] == "PAY-1")
    assert "who" in item["detected_params"]
    assert "MY_PIN" in ov["env_variables"] and "1234" not in str(ov["env_variables"])
    assert "PATH" not in ov["env_variables"]


# ---------------- Stop ----------------


class _FakeAppium:
    url = "http://127.0.0.1:4723"

    def __init__(self, **_kw) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_a) -> None:
        return None


@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize("step", [{"wait": 60}, {"wait_for_visible": {"target": "pay.amount", "timeout": 60}}])
def test_stop_ends_the_run_at_once(ws: Path, monkeypatch, batch: bool, step: dict) -> None:
    save_environment_entry(ws, env_name="qa", android_package="com.demo.app")
    wb_mod.save_screen_locators(ws, screen_name="pay", platform="android",
                                entries=[{"key": "amount", "strategy": "id", "value": "x"}])
    save_test_journey(ws, _edit(steps=[step, "back"], retries=3, setup=[], targets=None))
    text = (ws / "specs/pay/PAY-1.md").read_text(encoding="utf-8").replace("- device", "- simulator")
    (ws / "specs/pay/PAY-1.md").write_text(text, encoding="utf-8")
    drivers: list[FakeDriver] = []
    quits: list[int] = []
    backs: list[int] = []

    class _Driver(FakeDriver):
        def quit(self) -> None:
            quits.append(1)

        def back(self) -> None:
            backs.append(1)

    def _make(*_a, **_kw):
        drivers.append(_Driver())
        return drivers[-1]

    monkeypatch.setattr(wb_mod, "AppiumManager", _FakeAppium)
    monkeypatch.setattr(wb_mod, "create_appium_driver", _make)
    (ws / "apps" / "a.apk").write_bytes(b"PK\x03\x04")
    mgr = RunJobManager()
    mgr.start(ws, ws / "results", {
        "platform": "android", "device_profile": "android_emulator", "env_name": "qa", "suite": "pay",
        "spec_id": "PAY-1", "app_path": "apps/a.apk", "reset_mode": "none", "run_datasets": batch,
    })
    deadline = time.monotonic() + 10
    while not (mgr.status()["steps"] or {}).get("current") and time.monotonic() < deadline:
        time.sleep(0.02)
    assert mgr.status()["running"], mgr.status()
    time.sleep(0.2)
    t0 = time.monotonic()
    mgr.stop()
    assert time.monotonic() - t0 < 0.5
    while mgr.status()["running"] and time.monotonic() - t0 < 10:
        time.sleep(0.02)
    assert time.monotonic() - t0 < 2
    assert mgr.status()["status"] == "stopped"
    # No teardown, retry or next row ran, and the session was closed.
    assert backs == [] and len(drivers) == 1 and quits == [1]
