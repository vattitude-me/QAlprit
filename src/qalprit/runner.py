"""Test suite runner: session lifecycle, between-test reset, step + teardown, retries."""

from __future__ import annotations

import hashlib
import platform as py_platform
import subprocess
import time
from collections import deque
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from qalprit import __version__
from qalprit.config_loader import DeviceProfile, EnvironmentConfig, ScreensCatalog
from qalprit.doctor import find_android_tool
from qalprit.env_loader import EnvContext
from qalprit.evidence import EvidenceCollector, ScreenshotCaptureResult
from qalprit.reference_check import ReferenceLibrary
from qalprit.results import (
    TRANSIENT_FAILURE_CATEGORIES,
    AttemptResult,
    RunResult,
    RunSummary,
    StepResult,
    TestResult,
    classify_failure,
)
from qalprit.spec_loader import (
    BLOCK_STEP_KEYS,
    FlowSpec,
    StepItem,
    TestSpec,
    block_children,
    effective_references,
    expand_steps,
    launched_app_id,
)
from qalprit.steps import StepContext, execute_step, format_step_description
from qalprit.steps.base import StepOutcome
from qalprit.steps.flow_control import (
    REPEAT_NEXT,
    if_visible_branch,
    next_round,
    repeat_next_step,
    repeat_plan,
)

# Steps that only hold other steps. They take no screenshot of their own when they pass.
_CONTAINER_STEPS = frozenset({*BLOCK_STEP_KEYS, REPEAT_NEXT})

# Which passing steps get a screenshot. A failed step always gets one (unless the step
# says capture: off), and so do explicit screenshot and visual_compare steps.
SCREENSHOT_MODES = ("all", "actions", "failures")
# Steps that only look at the screen. "actions" mode skips their screenshot, because the
# step before them already shows the same screen.
_CHECK_STEPS = frozenset(
    {
        "assert_visible",
        "assert_not_visible",
        "assert_text",
        "assert_enabled",
        "assert_disabled",
        "assert_toggle",
        "wait",
        "wait_for_visible",
        "wait_for_enabled",
        "wait_for_text",
        "wait_for_keyboard",
    }
)
_EXPLICIT_SHOT_STEPS = frozenset({"screenshot", "visual_compare"})


def normalize_screenshot_mode(value: str | None) -> str:
    """Return a valid screenshot mode. Blank means "all"."""
    mode = str(value or "all").strip().lower()
    if mode not in SCREENSHOT_MODES:
        raise ValueError(f"Unknown screenshot mode '{value}'. Use one of: {', '.join(SCREENSHOT_MODES)}.")
    return mode


def wants_step_screenshot(mode: str, step_type: str) -> bool:
    """True when a passing step of this type should be captured in this mode."""
    if step_type in _CONTAINER_STEPS:
        return False
    if mode == "all" or step_type in _EXPLICIT_SHOT_STEPS:
        return True
    if mode == "actions":
        return step_type not in _CHECK_STEPS
    return False


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _slug(value: str) -> str:
    return "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in value)


def _compute_file_sha256(path: Path | None) -> str:
    if path is None or not path.is_file():
        return ""
    try:
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return ""


_NO_APP_FILE_MSG = (
    "Reset '{mode}' needs the app file, because it removes {app_id} and installs it again. "
    "Pick the app file, or use reset 'none' to run against the app already on the device."
)


def installed_app_problems(
    specs: list[TestSpec],
    flows: dict[str, FlowSpec],
    env_cfg: EnvironmentConfig,
    platform: str,
    reset_override: str = "",
) -> list[str]:
    """Why these journeys cannot run against the app already installed (no app file given).

    Each journey needs an app id, from the environment or its own ``launch: {app: ...}`` step,
    and a reset that does not uninstall the app.
    """
    env_app = (env_cfg.android_package if platform == "android" else env_cfg.ios_bundle_id) or ""
    problems: list[str] = []
    for spec in specs:
        if platform not in spec.platforms:
            continue
        app_id = env_app or launched_app_id(
            expand_steps(spec.setup, flows) + expand_steps(spec.steps, flows)
        )
        if not app_id:
            problems.append(
                f"{spec.id}: no app to open. Start the steps with 'launch: com.example.app', "
                "set the app id for the environment, or pick the app file."
            )
            continue
        reset = reset_override or spec.reset
        if reset == "reinstall" or (reset == "clear_data" and platform == "ios"):
            problems.append(f"{spec.id}: " + _NO_APP_FILE_MSG.format(mode=reset, app_id=app_id))
    return problems


def apply_app_reset(
    driver: Any,
    mode: str,
    *,
    app_id: str,
    profile: DeviceProfile,
    app_path: Path | None,
    masker: Any,
) -> tuple[bool, str]:
    """Reset the app under test (none, reinstall or clear_data) and bring it to the foreground.

    Shared by test runs and the recorder so both start from the same app state.
    """
    if not app_id:
        return True, ""
    try:
        if mode == "none":
            try:
                driver.terminate_app(app_id)
            except Exception as exc:
                low = str(exc).lower()
                if "not running" not in low and "unknown" not in low:
                    return False, masker.mask(f"terminate_app failed: {exc}")
            driver.activate_app(app_id)
            return True, ""

        if mode == "reinstall":
            if app_path is None:
                # Without an app file there is nothing to put back, so never uninstall.
                return False, _NO_APP_FILE_MSG.format(mode="reinstall", app_id=app_id)
            try:
                driver.remove_app(app_id)
            except Exception as exc:
                low = str(exc).lower()
                if not any(tok in low for tok in ("not installed", "unknown", "does not exist")):
                    return False, masker.mask(f"remove_app failed: {exc}")
            if app_path is not None:
                driver.install_app(str(app_path))
            driver.activate_app(app_id)
            return True, ""

        if mode == "clear_data":
            if profile.platform == "android":
                cleared = False
                last_clear_err = ""
                adb_bin = find_android_tool("adb")
                if adb_bin and not getattr(driver, "is_fake", False):
                    cmd = [adb_bin]
                    if profile.udid:
                        cmd.extend(["-s", profile.udid])
                    cmd.extend(["shell", "pm", "clear", app_id])
                    try:
                        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
                        if proc.returncode == 0:
                            cleared = True
                            if profile.auto_accept_alerts:
                                base_cmd = [adb_bin] + (["-s", profile.udid] if profile.udid else [])
                                for perm in ("android.permission.POST_NOTIFICATIONS",):
                                    subprocess.run(
                                        base_cmd + ["shell", "pm", "grant", app_id, perm],
                                        capture_output=True,
                                        text=True,
                                        timeout=5,
                                    )
                        else:
                            last_clear_err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
                    except Exception as exc:
                        last_clear_err = str(exc)
                if not cleared:
                    try:
                        driver.execute_script("mobile: clearApp", {"appId": app_id})
                        cleared = True
                    except Exception as exc:
                        last_clear_err = str(exc)
                if not cleared:
                    return False, masker.mask(
                        f"clear_data reset failed cleanly: {last_clear_err or 'unable to clear app data'}"
                    )
                driver.activate_app(app_id)
                return True, ""

            # iOS simulator container reset via uninstall/reinstall
            if app_path is None:
                return False, _NO_APP_FILE_MSG.format(mode="clear_data", app_id=app_id)
            try:
                driver.terminate_app(app_id)
            except Exception as exc:
                low = str(exc).lower()
                if "not running" not in low and "unknown" not in low:
                    return False, masker.mask(f"terminate_app failed: {exc}")
            try:
                driver.remove_app(app_id)
            except Exception as exc:
                low = str(exc).lower()
                if not any(tok in low for tok in ("not installed", "unknown", "does not exist")):
                    return False, masker.mask(f"remove_app failed: {exc}")
            if app_path is not None:
                driver.install_app(str(app_path))
            driver.activate_app(app_id)
            return True, ""

        return False, f"Unsupported reset mode: {mode}"
    except Exception as exc:
        return False, masker.mask(str(exc))


class RunStopped(KeyboardInterrupt):
    """The person pressed Stop. Not an Exception, so no retry loop or optional step swallows it."""


class StoppableDriver:
    """Passes everything to the driver until the run is stopped, then refuses the next command."""

    # Needed to close the session, so they still work after Stop.
    _ALWAYS = frozenset({"quit", "capabilities", "is_fake"})

    def __init__(self, driver: Any, should_stop: Callable[[], bool]) -> None:
        self._driver = driver
        self._should_stop = should_stop

    def __getattr__(self, name: str) -> Any:
        if name not in self._ALWAYS and self._should_stop():
            raise RunStopped("Stopped by user.")
        return getattr(self._driver, name)


class TestRunner:
    """Executes validated TestSpecs against a DriverProtocol instance."""

    __test__ = False

    def __init__(
        self,
        driver_factory: Callable[[bool | None], Any],
        profile: DeviceProfile,
        env_name: str,
        env_cfg: EnvironmentConfig,
        env_ctx: EnvContext,
        screens: ScreensCatalog,
        flows: dict[str, FlowSpec],
        run_dir: Path,
        run_id: str,
        profile_name: str | None = None,
        app_path: Path | None = None,
        suite: str = "all",
        tags: list[str] | None = None,
        retries: int = 0,
        poll_interval: float | None = None,
        update_baselines: bool = False,
        redact_screenshots: bool | None = None,
        dataset_vars: dict[str, str] | None = None,
        batch_id: str = "",
        dataset_name: str = "",
        dataset_expected: str = "",
        reset_override: str | None = None,
        project_root: Path | None = None,
        screenshots: str | None = None,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> None:
        self.should_stop = should_stop
        self.driver_factory = driver_factory
        self.on_progress = on_progress
        # Which test of the run is going, and how many planned steps came before it.
        self._progress: dict[str, Any] = {}
        self.screenshot_mode = normalize_screenshot_mode(screenshots)
        # Results live in <workspace>/results/<run-id> unless --results-dir moved them.
        self.project_root = project_root or run_dir.parent.parent
        self.references = ReferenceLibrary(self.project_root)
        self.profile = profile
        self.profile_name = profile_name or profile.device_name
        self.env_name = env_name
        self.env_cfg = env_cfg
        self.env_ctx = env_ctx
        self.screens = screens
        self.flows = flows
        self.run_dir = run_dir
        self.run_id = run_id
        self.app_path = app_path
        self.suite = suite
        self.tags = tags or []
        self.retries = max(0, retries)
        self.poll_interval = env_cfg.poll_interval if poll_interval is None else poll_interval
        self.update_baselines = update_baselines
        self.dataset_vars = dict(dataset_vars or {})
        self.batch_id = batch_id
        self.dataset_name = dataset_name
        self.dataset_expected = dataset_expected
        self.reset_override = reset_override
        self._last_driver: Any = None
        effective_redact = env_cfg.redact_screenshots if redact_screenshots is None else bool(redact_screenshots)
        self._env_app_id = (
            env_cfg.android_package if profile.platform == "android" else env_cfg.ios_bundle_id
        ) or ""
        self.app_id = self._env_app_id
        merged_extra_env = {**env_cfg.as_env_vars(), **self.dataset_vars}
        self.evidence = EvidenceCollector(
            run_dir=run_dir,
            screens=screens,
            platform=profile.platform,
            env_ctx=env_ctx,
            extra_env_vars=merged_extra_env,
            masker=env_ctx.masker,
            redact_screenshots=effective_redact,
            secure_evidence=env_cfg.secure_evidence,
            save_page_source_on_failure=env_cfg.save_page_source_on_failure,
        )

    def _apply_reset(self, driver: Any, mode: str) -> tuple[bool, str]:
        return apply_app_reset(
            driver,
            mode,
            app_id=self.app_id,
            profile=self.profile,
            app_path=self.app_path,
            masker=self.env_ctx.masker,
        )

    def _missing_app_error(self, driver: Any) -> str:
        """When no app file was given, make sure the app is on the device before resetting it."""
        if self.app_path is not None or not self.app_id:
            return ""
        check = getattr(driver, "is_app_installed", None)
        if check is None:
            return ""
        try:
            installed = bool(check(self.app_id))
        except Exception:
            return ""
        if installed:
            return ""
        return (
            f"{self.app_id} is not installed on this device. Install it on the device, "
            "or pick the app file before starting the run."
        )

    def _check_target_gate(self, spec: TestSpec, expanded_steps: list[StepItem]) -> str | None:
        target = self.profile.target_type
        if target not in spec.targets:
            return f"Skipped: spec targets {spec.targets} do not include '{target}'"
        if target == "device" and any(s.type == "biometric" for s in expanded_steps):
            return "Skipped: test contains biometric steps (simulator/emulator only)"
        return None

    def _check_stop(self) -> None:
        if self.should_stop is not None and self.should_stop():
            raise RunStopped("Stopped by user.")

    def _report_progress(self, done: int, total: int, current: str, flow_name: str = "") -> None:
        """Tell the listener how far the test and the whole run are. A listener error never fails a run."""
        if self.on_progress is None:
            return
        info = self._progress
        planned = int(info.get("planned") or 0)
        run_total = int(info.get("run_total") or 0)
        share = done / total if total else 1.0
        before = int(info.get("before") or 0)
        try:
            self.on_progress(
                {
                    "test_id": info.get("test_id", ""),
                    "test_title": info.get("test_title", ""),
                    "test_index": info.get("test_index", 1),
                    "test_total": info.get("test_total", 1),
                    "attempt": info.get("attempt", 1),
                    "done": done,
                    "total": total,
                    # Steps still waiting after the one that is running.
                    "pending": max(0, total - done - (1 if current else 0)),
                    "current": current,
                    "flow_name": flow_name or "",
                    "run_fraction": (before + share * planned) / run_total if run_total else 0.0,
                }
            )
        except Exception:
            pass

    def _run_step_list(
        self,
        ctx: StepContext,
        spec_id: str,
        attempt_num: int,
        phase: str,
        step_list: list[StepItem],
        continue_on_failure: bool,
        start_index: int,
        later_steps: int = 0,
    ) -> tuple[list[StepResult], str | None, str, str, int | None, str, bool]:
        results: list[StepResult] = []
        first_error: str | None = None
        first_category = ""
        first_exc_type = ""
        failed_step_idx: int | None = None
        failed_step_action = ""
        interrupted = False
        aborted = False

        # A queue, so a block (if_visible, repeat) can put the steps it picked at the front.
        queue: deque[tuple[StepItem, str]] = deque((s, "") for s in step_list)
        step_idx = start_index - 1
        while queue:
            step, prefix = queue.popleft()
            repeat_exc: Exception | None = None
            repeat_summary = ""
            if step.type == REPEAT_NEXT:
                if aborted:
                    continue
                plan = step.params["plan"]
                try:
                    round_no, repeat_summary = next_round(ctx, plan, int(step.params["rounds_done"]))
                except Exception as exc:
                    round_no, repeat_exc = None, exc
                if round_no is not None:
                    children = step.params["children"]
                    nxt = repeat_next_step(step.params["block"], plan, round_no)
                    nxt.params["children"] = children
                    nxt.capture = step.capture
                    queue.extendleft(
                        reversed([(c, f"{prefix}Round {round_no}: ") for c in children] + [(nxt, prefix)])
                    )
                    continue

            step_idx += 1
            action = "repeat" if step.type == REPEAT_NEXT else step.type
            if step.type == REPEAT_NEXT:
                desc = prefix + (f"Repeat ended: {repeat_summary}" if repeat_exc is None else "Repeat did not finish")
            else:
                desc = prefix + format_step_description(step, masker=ctx.masker)
            target = step.params.get("target") if step.type != REPEAT_NEXT else step.params["plan"].until or None

            if aborted:
                results.append(
                    StepResult(
                        index=step_idx,
                        phase=phase,  # type: ignore[arg-type]
                        action=action,
                        target=target,
                        flow_name=step.flow_name,
                        description=desc,
                        status="skipped",
                    )
                )
                continue

            # A block adds the steps it picked to the queue, so the total can grow as the test runs.
            self._report_progress(step_idx - 1, step_idx + len(queue) + later_steps, desc, step.flow_name or "")

            t0 = time.monotonic()
            secret_elems: list[Any] = []
            shot_res = ScreenshotCaptureResult(rel_path=None, redacted_count=0, redaction_status="none_needed")
            page_source_rel: str | None = None
            webview_detected = False
            webview_details: list[str] = []
            step_status: str = "passed"
            step_error: str | None = None
            step_cat = ""
            step_exc_type = ""
            step_diag: dict[str, Any] = {}
            visual_diff_path = ""
            visual_diff_score: float | None = None

            try:
                self._check_stop()
                if step.type == REPEAT_NEXT:
                    if repeat_exc is not None:
                        raise repeat_exc
                    outcome = StepOutcome(diagnostics={"rounds": int(step.params["rounds_done"])})
                elif step.type in BLOCK_STEP_KEYS:
                    outcome, desc = self._open_block(ctx, step, prefix, desc, queue)
                else:
                    outcome = execute_step(ctx, step)
                secret_elems = outcome.secret_elements
                visual_diff_path = outcome.visual_diff_path
                visual_diff_score = outcome.visual_diff_score
                step_diag = dict(outcome.diagnostics or {})
                if outcome.status == "skipped":
                    step_status = "skipped"
                if step.capture != "off" and wants_step_screenshot(self.screenshot_mode, step.type):
                    stem_name = outcome.screenshot_name or f"{step_idx:02d}_{step.type}"
                    rel_stem = f"{_slug(spec_id)}/attempt_{attempt_num}/{phase}_{_slug(stem_name)}"
                    shot_res = self.evidence.capture_screenshot_detailed(
                        ctx.driver, rel_stem, extra_secret_elements=secret_elems
                    )
                if step.type in ("launch", "screenshot", "visual_compare"):
                    _, webview_detected, webview_details = self.evidence.capture_page_source(
                        ctx.driver, rel_stem="", save_to_disk=False
                    )
            except KeyboardInterrupt:
                interrupted = True
                step_status = "failed"
                step_cat = "interrupted"
                step_exc_type = "KeyboardInterrupt"
                step_error = "Execution interrupted by user (KeyboardInterrupt)"
                if first_error is None:
                    first_error = step_error
                    first_category = step_cat
                    first_exc_type = step_exc_type
                    failed_step_idx = step_idx
                    failed_step_action = action
                aborted = True
            except Exception as exc:
                step_status = "failed"
                step_error = ctx.masker.mask(str(exc))
                step_cat, step_exc_type = classify_failure(exc, step_action=action, phase=phase)
                raw_diag = getattr(exc, "diagnostics", None)
                if isinstance(raw_diag, dict):
                    step_diag = ctx.masker.mask_obj(raw_diag)
                    if not visual_diff_path and raw_diag.get("diff_path"):
                        visual_diff_path = str(raw_diag["diff_path"])
                    if visual_diff_score is None and raw_diag.get("mismatch_ratio") is not None:
                        visual_diff_score = float(raw_diag["mismatch_ratio"])
                if first_error is None:
                    first_error = step_error
                    first_category = step_cat
                    first_exc_type = step_exc_type
                    failed_step_idx = step_idx
                    failed_step_action = action
                rel_stem = f"{_slug(spec_id)}/attempt_{attempt_num}/{phase}_{step_idx:02d}_{action}_FAIL"
                if step.capture != "off":
                    shot_res = self.evidence.capture_screenshot_detailed(
                        ctx.driver, rel_stem, extra_secret_elements=secret_elems
                    )
                page_source_rel, webview_detected, webview_details = self.evidence.capture_page_source(
                    ctx.driver, rel_stem, save_to_disk=True
                )
                if phase in ("setup", "steps") and not continue_on_failure:
                    aborted = True

            duration_ms = int((time.monotonic() - t0) * 1000)
            ref = None
            if step.flow_name and step.flow_index is not None and shot_res.rel_path:
                try:
                    ref = self.references.compare(
                        run_dir=self.run_dir,
                        replay_rel=shot_res.rel_path,
                        flow_name=step.flow_name,
                        flow_index=step.flow_index,
                        action=step.type,
                        target=target,
                    )
                except Exception as exc:  # a missing or broken reference never fails the step
                    ref = None
                    step_diag = dict(step_diag, reference_error=str(exc))
            results.append(
                StepResult(
                    index=step_idx,
                    phase=phase,  # type: ignore[arg-type]
                    action=action,
                    target=target,
                    flow_name=step.flow_name,
                    description=desc,
                    status=step_status,  # type: ignore[arg-type]
                    duration_ms=duration_ms,
                    screenshot_path=shot_res.rel_path,
                    page_source_path=page_source_rel,
                    error=step_error,
                    webview_detected=webview_detected,
                    webview_details=webview_details,
                    redacted_count=shot_res.redacted_count,
                    redaction_status=shot_res.redaction_status,
                    redaction_warning=shot_res.warning,
                    failure_category=step_cat,
                    exception_type=step_exc_type,
                    diagnostics=step_diag,
                    visual_diff_path=visual_diff_path,
                    visual_diff_score=visual_diff_score,
                    flow_index=step.flow_index,
                    reference_screenshot_path=ref.screenshot_path if ref else "",
                    reference_diff_path=ref.diff_path if ref else "",
                    reference_mismatch=ref.mismatch if ref else None,
                    reference_label=ref.label if ref else "",
                    reference_note=ref.note if ref else "",
                )
            )

        return (
            results,
            first_error,
            first_category,
            first_exc_type,
            failed_step_idx,
            failed_step_action,
            interrupted,
        )

    def _open_block(
        self,
        ctx: StepContext,
        step: StepItem,
        prefix: str,
        desc: str,
        queue: deque[tuple[StepItem, str]],
    ) -> tuple[StepOutcome, str]:
        """Start an if_visible or repeat block: queue the steps it runs next. Returns its outcome and report text."""
        if step.type == "if_visible":
            shown, branch = if_visible_branch(ctx, step)
            children = block_children(step, branch, self.flows)
            label = "If shown" if shown else "Otherwise"
            queue.extendleft(reversed([(c, f"{prefix}{label}: ") for c in children]))
            n = len(children)
            if shown:
                what = f"yes, running {n} step{'s' if n != 1 else ''}"
            elif n:
                what = f"no, running the {n} 'else' step{'s' if n != 1 else ''}"
            else:
                what = "no, nothing to do"
            return (
                StepOutcome(diagnostics={"condition": step.params.get("target"), "shown": shown, "branch": branch, "steps": n}),
                f"{desc} ({what})",
            )
        plan = repeat_plan(step)
        children = block_children(step, "steps", self.flows)
        if not children:
            raise ValueError("'repeat' needs at least one step under 'steps'")
        nxt = repeat_next_step(step, plan, 0)
        nxt.params["children"] = children
        nxt.capture = step.capture
        queue.appendleft((nxt, prefix))
        return StepOutcome(diagnostics={"max_rounds": plan.max_rounds, "until": plan.until, "var": plan.var}), desc

    def run(
        self,
        specs: list[TestSpec],
        appium_log_rel: str | None = None,
        existing_driver: Any = None,
        close_driver: bool = True,
    ) -> RunResult:
        """Execute all selected specs, reusing one Appium session when compatible."""
        started_at = _utc_now_iso()
        run_t0 = time.monotonic()

        driver: Any = existing_driver
        current_alert_override: bool | None = None
        os_version = str(self.profile.platform_version or "")
        app_version = ""
        appium_version = ""
        automation_name = self.profile.automation_name or (
            "UiAutomator2" if self.profile.platform == "android" else "XCUITest"
        )
        app_sha256 = _compute_file_sha256(self.app_path)
        run_interrupted = False
        test_results: list[TestResult] = []

        def _ensure_session(auto_accept_override: bool | None) -> Any:
            nonlocal driver, current_alert_override, os_version, app_version, appium_version, automation_name
            if driver is not None and auto_accept_override != current_alert_override:
                try:
                    driver.quit()
                except Exception:
                    pass
                driver = None
            if driver is None:
                self._check_stop()
                driver = self.driver_factory(auto_accept_override)
                if self.should_stop is not None:
                    driver = StoppableDriver(driver, self.should_stop)
                current_alert_override = auto_accept_override
                caps = getattr(driver, "capabilities", {}) or {}
                if caps.get("platformVersion"):
                    os_version = str(caps["platformVersion"])
                if caps.get("appVersion"):
                    app_version = str(caps["appVersion"])
                if caps.get("appiumVersion"):
                    appium_version = str(caps["appiumVersion"])
                if caps.get("automationName"):
                    automation_name = str(caps["automationName"])
            return driver

        planned_counts = [
            sum(len(expand_steps(part, self.flows)) for part in (s.setup, s.steps, s.teardown)) for s in specs
        ]

        try:
            for spec_no, spec in enumerate(specs):
                if run_interrupted:
                    break
                self._progress = {
                    "test_id": spec.id,
                    "test_title": spec.title,
                    "test_index": spec_no + 1,
                    "test_total": len(specs),
                    "attempt": 1,
                    "before": sum(planned_counts[:spec_no]),
                    "planned": planned_counts[spec_no],
                    "run_total": sum(planned_counts),
                }
                expanded_setup = expand_steps(spec.setup, self.flows)
                expanded_steps = expand_steps(spec.steps, self.flows)
                expanded_teardown = expand_steps(spec.teardown, self.flows)

                skip_reason = self._check_target_gate(spec, expanded_setup + expanded_steps)
                if skip_reason:
                    test_results.append(
                        TestResult(
                            id=spec.id,
                            title=spec.title,
                            tags=spec.tags,
                            platforms=list(spec.platforms),
                            targets=list(spec.targets),
                            priority=spec.priority,
                            expected=spec.expected,
                            references=effective_references(spec, self.flows),
                            retriable=spec.retriable,
                            reset_mode=spec.reset,
                            status="skipped",
                            skip_reason=skip_reason,
                        )
                    )
                    continue

                # With no app named in the environment, use the app the journey opens itself.
                self.app_id = self._env_app_id or launched_app_id(expanded_setup + expanded_steps)

                attempts: list[AttemptResult] = []
                effective_retries = self.retries if spec.retries is None else max(0, spec.retries)
                max_attempts = 1 + effective_retries
                test_t0 = time.monotonic()
                pending_retry_reason = ""

                for attempt_num in range(1, max_attempts + 1):
                    self._progress["attempt"] = attempt_num
                    att_t0 = time.monotonic()
                    reset_status = "ok"
                    reset_error = ""
                    missing_app = ""
                    effective_reset = self.reset_override or spec.reset
                    try:
                        active_driver = _ensure_session(spec.auto_accept_alerts)
                        missing_app = self._missing_app_error(active_driver)
                        if missing_app:
                            reset_status, reset_error = "failed", missing_app
                        elif effective_reset != "none" or len(test_results) > 0 or attempt_num > 1:
                            reset_ok, reset_error = self._apply_reset(active_driver, effective_reset)
                            if not reset_ok:
                                reset_status = "failed"
                        else:
                            reset_status = "skipped"
                    except KeyboardInterrupt:
                        run_interrupted = True
                        attempts.append(
                            AttemptResult(
                                attempt=attempt_num,
                                status="failed",
                                duration_ms=int((time.monotonic() - att_t0) * 1000),
                                error="Execution interrupted during session setup",
                                failure_category="interrupted",
                                exception_type="KeyboardInterrupt",
                                reset_status="failed",
                                reset_error="Interrupted",
                                retry_reason=pending_retry_reason,
                                steps=[],
                            )
                        )
                        break

                    if reset_status == "failed":
                        attempts.append(
                            AttemptResult(
                                attempt=attempt_num,
                                status="failed",
                                duration_ms=int((time.monotonic() - att_t0) * 1000),
                                error=(
                                    reset_error
                                    if missing_app
                                    else f"Pre-test reset ({effective_reset}) failed: {reset_error}"
                                ),
                                failure_category="app_launch_failure",
                                exception_type="RuntimeError",
                                reset_status="failed",
                                reset_error=reset_error,
                                retry_reason=pending_retry_reason,
                                steps=[],
                            )
                        )
                        can_retry = (
                            attempt_num < max_attempts
                            and not missing_app
                            and spec.retriable
                            and ("app_launch_failure" in TRANSIENT_FAILURE_CATEGORIES)
                        )
                        if not can_retry:
                            break
                        pending_retry_reason = "Retrying after reset failure"
                        continue

                    ctx = StepContext(
                        driver=active_driver,
                        platform=self.profile.platform,
                        target_type=self.profile.target_type,
                        profile=self.profile,
                        env_cfg=self.env_cfg,
                        env_ctx=self.env_ctx,
                        screens=self.screens,
                        evidence=self.evidence,
                        masker=self.env_ctx.masker,
                        app_id=self.app_id,
                        app_path=self.app_path,
                        reset_mode=effective_reset,  # type: ignore[arg-type]
                        reset_fn=lambda mode, d=active_driver: self._apply_reset(d, mode),
                        poll_interval=self.poll_interval,
                        run_dir=self.run_dir,
                        update_baselines=self.update_baselines,
                        dataset_vars=self.dataset_vars,
                        check_stop=self._check_stop,
                    )

                    setup_results: list[StepResult] = []
                    setup_err: str | None = None
                    setup_cat = ""
                    setup_exc = ""
                    setup_idx: int | None = None
                    setup_act = ""
                    setup_int = False
                    if expanded_setup:
                        (
                            setup_results,
                            setup_err,
                            setup_cat,
                            setup_exc,
                            setup_idx,
                            setup_act,
                            setup_int,
                        ) = self._run_step_list(
                            ctx=ctx,
                            spec_id=spec.id,
                            attempt_num=attempt_num,
                            phase="setup",
                            step_list=expanded_setup,
                            continue_on_failure=spec.continue_on_failure,
                            start_index=1,
                            later_steps=len(expanded_steps) + len(expanded_teardown),
                        )

                    step_results: list[StepResult] = []
                    step_err: str | None = None
                    step_cat = ""
                    step_exc = ""
                    step_idx: int | None = None
                    step_act = ""
                    step_int = False
                    if not setup_int and (setup_err is None or spec.continue_on_failure):
                        (
                            step_results,
                            step_err,
                            step_cat,
                            step_exc,
                            step_idx,
                            step_act,
                            step_int,
                        ) = self._run_step_list(
                            ctx=ctx,
                            spec_id=spec.id,
                            attempt_num=attempt_num,
                            phase="steps",
                            step_list=expanded_steps,
                            continue_on_failure=spec.continue_on_failure,
                            start_index=len(setup_results) + 1,
                            later_steps=len(expanded_teardown),
                        )
                    elif expanded_steps and not setup_int:
                        # Setup failed -> mark main steps skipped clearly
                        base_idx = len(setup_results) + 1
                        for off, s_item in enumerate(expanded_steps):
                            step_results.append(
                                StepResult(
                                    index=base_idx + off,
                                    phase="steps",
                                    action=s_item.type,
                                    target=s_item.params.get("target"),
                                    flow_name=s_item.flow_name,
                                    description=format_step_description(s_item, masker=ctx.masker),
                                    status="skipped",
                                )
                            )

                    teardown_results: list[StepResult] = []
                    td_err: str | None = None
                    td_cat = ""
                    td_exc = ""
                    td_idx: int | None = None
                    td_act = ""
                    td_int = False
                    if expanded_teardown and not setup_int and not step_int:
                        (
                            teardown_results,
                            td_err,
                            td_cat,
                            td_exc,
                            td_idx,
                            td_act,
                            td_int,
                        ) = self._run_step_list(
                            ctx=ctx,
                            spec_id=spec.id,
                            attempt_num=attempt_num,
                            phase="teardown",
                            step_list=expanded_teardown,
                            continue_on_failure=True,
                            start_index=len(setup_results) + len(step_results) + 1,
                        )

                    all_steps = setup_results + step_results + teardown_results
                    self._report_progress(len(all_steps), len(all_steps), "")
                    att_err = setup_err or step_err or td_err
                    att_cat = setup_cat or step_cat or td_cat
                    att_exc = setup_exc or step_exc or td_exc
                    att_failed_idx = setup_idx if setup_err else (step_idx if step_err else td_idx)
                    att_failed_act = setup_act if setup_err else (step_act if step_err else td_act)
                    att_interrupted = setup_int or step_int or td_int
                    att_status = "failed" if (att_err or att_interrupted) else "passed"
                    attempts.append(
                        AttemptResult(
                            attempt=attempt_num,
                            status=att_status,  # type: ignore[arg-type]
                            duration_ms=int((time.monotonic() - att_t0) * 1000),
                            error=att_err,
                            failure_category=att_cat,
                            exception_type=att_exc,
                            failed_step_index=att_failed_idx,
                            failed_step_action=att_failed_act,
                            reset_status=reset_status,
                            reset_error=reset_error,
                            retry_reason=pending_retry_reason,
                            steps=all_steps,
                        )
                    )
                    if att_interrupted:
                        run_interrupted = True
                        break
                    if att_status == "passed":
                        break

                    can_retry = (
                        attempt_num < max_attempts
                        and spec.retriable
                        and (
                            att_cat in TRANSIENT_FAILURE_CATEGORIES
                            or (att_cat == "assertion_failure" and spec.retry_on_assertion)
                        )
                    )
                    if not can_retry:
                        break
                    pending_retry_reason = (
                        f"Retrying after transient {att_cat or 'failure'} on attempt {attempt_num}"
                    )

                final_attempt = attempts[-1]
                flaky = len(attempts) > 1 and final_attempt.status == "passed"
                webview_hit = any(s.webview_detected for s in final_attempt.steps)
                redaction_warn_count = sum(
                    1
                    for s in final_attempt.steps
                    if s.redaction_status in ("warning", "failed", "skipped_secure_mode")
                )
                test_results.append(
                    TestResult(
                        id=spec.id,
                        title=spec.title,
                        tags=spec.tags,
                        platforms=list(spec.platforms),
                        targets=list(spec.targets),
                        priority=spec.priority,
                        expected=spec.expected,
                        references=effective_references(spec, self.flows),
                        status=final_attempt.status,
                        flaky=flaky,
                        failure_reason=final_attempt.error,
                        failure_category=final_attempt.failure_category,
                        exception_type=final_attempt.exception_type,
                        failed_step_index=final_attempt.failed_step_index,
                        failed_step_action=final_attempt.failed_step_action,
                        retriable=spec.retriable,
                        reset_mode=effective_reset,
                        redaction_warnings=redaction_warn_count,
                        duration_ms=int((time.monotonic() - test_t0) * 1000),
                        webview_detected=webview_hit,
                        attempts=attempts,
                        steps=final_attempt.steps,
                    )
                )
        except KeyboardInterrupt:
            run_interrupted = True
        finally:
            self._last_driver = None if close_driver else driver
            if close_driver and driver is not None:
                try:
                    driver.quit()
                except Exception:
                    pass

        finished_at = _utc_now_iso()
        cat_counts: dict[str, int] = {}
        for t in test_results:
            if t.status == "failed" and t.failure_category:
                cat_counts[t.failure_category] = cat_counts.get(t.failure_category, 0) + 1

        summary = RunSummary(
            total=len(test_results),
            passed=sum(1 for t in test_results if t.status == "passed"),
            failed=sum(1 for t in test_results if t.status == "failed"),
            skipped=sum(1 for t in test_results if t.status == "skipped"),
            flaky=sum(1 for t in test_results if t.flaky),
            interrupted=sum(1 for t in test_results if t.failure_category == "interrupted"),
            webview_tests=sum(1 for t in test_results if t.webview_detected),
            redaction_warnings=sum(t.redaction_warnings for t in test_results),
            failure_categories=cat_counts,
            duration_ms=int((time.monotonic() - run_t0) * 1000),
        )

        return RunResult(
            schema_version="1.1",
            run_id=self.run_id,
            tool_version=__version__,
            started_at=started_at,
            finished_at=finished_at,
            environment=self.env_name,
            platform=self.profile.platform,
            device_profile=self.profile_name,
            device_name=self.profile.device_name,
            target_type=self.profile.target_type,
            os_version=os_version,
            app_path=str(self.app_path) if self.app_path else "",
            app_version=app_version,
            app_sha256=app_sha256,
            appium_version=appium_version,
            automation_name=automation_name,
            host_os=py_platform.platform(),
            python_version=py_platform.python_version(),
            suite=self.suite,
            tags=self.tags,
            batch_id=self.batch_id,
            dataset_name=self.dataset_name,
            dataset_expected=self.dataset_expected,
            interrupted=run_interrupted,
            summary=summary,
            tests=test_results,
            appium_log_path=appium_log_rel,
        )
