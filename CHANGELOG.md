# Changelog

All notable backend, UI, packaging, and documentation changes to **QAlprit** are recorded in this file, along with root causes and prevention notes ("Lessons Learned") from resolved issues so past mistakes are never repeated.

---

## Upcoming

Ideas planned for a later release. Nothing here ships yet.

- Open a saved workflow in the recorder to add, remove or reorder steps, then save it back under the same name. Today the recorder only starts empty, and saving under an existing name replaces that workflow after you confirm.

---

## [v0.1.54] - 2026-12-03

### Documentation
- The README now opens with the three ways to capture screens: by hand, with an AI agent, and on websites. It installs with `pip` first, because the desktop installers are paused, and says what leaves your computer and when.
- New "How it is built" section with a table of every framework, and a new `web/architecture.svg` with one column for each way to capture. The website shows the same picture.
- The command table adds `review`, `refs` and `cleanup`.
- No backend or Workbench changes. This release also carries everything in v0.1.53, which never reached PyPI.

### Lessons learned
- GitHub did not start a publish run for the v0.1.53 release, and a manual run of `publish.yml` does not upload to PyPI. Check that a run with the `release` event exists after each release, then check PyPI.

---

## [v0.1.53] - 2026-12-02

### Editing a journey
- Changing a journey's ID or suite in Settings now updates that journey. The file and its data rows move with it. Before, the save wrote a second journey and left the first one. An ID that is already taken is refused, and nothing changes. Past runs keep the old ID.
- Saving steps or settings keeps every other field of the file (`targets`, `auto_accept_alerts`, `params`, setup, teardown, notes). Before, the Workbench dropped the fields it has no input for. The save sends `source_path`, and the server fills in what the page did not send.
- Variables used in the steps show up in the journey while you type. Unsaved steps stay when you change tabs. Make variables on a workflow step turns its fixed values into variables and fills the data rows with them.
- Each variable column has a × that removes it. A variable the steps still use cannot be removed, unless `.env` or the environment provides it. New endpoint: `/api/datasets/remove-variable`.
- A variable from `.env` or the environment is shown as such. It is never saved as a blank column, which used to replace the real value with nothing.

### Stop run stops at once
- Stop used to close Appium and nothing else. The test runner had no stop signal, so steps, retries, teardown and later tests carried on until they timed out. The Stop request also waited for Appium to close.
- The runner now checks for a stop before each step, during waits and before each device call. It skips retries, teardown, later tests and later data rows, and closes the session. A device call that is already under way gets 3 seconds before Appium is closed.
- An AI check in progress is dropped when you press Stop. The button reads Stopping... until the run ends.
- Tests: `tests/test_journey_edit_and_stop.py`.

---

## [v0.1.52] - 2026-12-02

### Change the workspace folder from the top bar
- Change workspace folder replaces Reload workspace in the top … menu. Clicking the folder name in the top bar does the same. Pick a folder, confirm, and the Workbench switches to it. The old folder is left as it is. If the computer has no folder chooser, the Workbench asks for the path.
- Open workspace folder stays in the menu. The Workbench still reloads its files by itself when its window gets focus.
- The server refuses to change the folder while a test run or a recording is going.

### Step progress while a test runs
- The bar on the running test now follows the steps. Under it are the step number, how many steps are done and left, and the step running now, with its test, data row, workflow and attempt. Secret values stay hidden.
- The bar covers every test and data row in the run. A block (`if_visible`, `repeat`) adds its steps to the count when it opens. The bar never moves back, and reaches 100% only when the report is ready. After a stop or an error, the step it stopped at stays on screen.
- `TestRunner(on_progress=...)` sends the events, and `/api/runs/status` returns them under `steps`. Tests: `tests/test_run_progress.py`.

### Security: other websites can no longer control the Workbench
- The Workbench server (`ui_server.py`) listens on a fixed local port, and it accepted requests from any web page open in the same browser. A page on another site could send a plain text POST to `http://127.0.0.1:8765`. It could then save Jira or Confluence settings (including pointing the site at its own host and collecting the token through Test connection), start runs, move the workspace, run an update or delete the workspace with Storage & cleanup.
- Every request now goes through `request_blocked_reason()`. A request is refused with 403 when its `Origin` is not the Workbench itself, when the browser marks it as coming from another site (`Sec-Fetch-Site`), or when its `Host` is a domain name rather than `localhost` or an IP address, which stops DNS rebinding. Plain pages and report files can still be opened from a link.
- JSON endpoints now need `Content-Type: application/json`. Requests from scripts and tests, which send no browser headers, work as before.
- The desktop app, the browser UI and `POST /api/runs/start` from a script are unchanged. New tests: `tests/test_ui_server_request_guard.py`.

### Lessons learned
- A local server is reachable from every website the person visits. Binding to 127.0.0.1 keeps other computers out, but not other pages in the same browser. Check `Origin` and `Host` on every local API, and never parse a body as JSON without checking its type.

---

## [web-capture v0.2.0] - 2026-11-29

A release of the standalone web capture tool only. The PyPI package, the Workbench and the desktop installers do not change. The GitHub release is tagged `web-capture-v0.2.0` and attaches `qalprit-web-capture-0.2.0.zip`.

### Compare captured values with a result set (`tools/web-capture/web_capture.py`)
- New `compare` block: give it `expected` (a CSV of the values each record should show) and a `key` column that joins it to the data CSV. Each `extract` step named after a column is checked. Without `expected`, the expected values come from columns in the data CSV.
- Each field has a type, picked from its name or set by hand: `text`, `date`, `phone`, `email`, `address` or `number`. Both sides are cleaned for their type before they are compared, so `January 20, 1979 (aged 47 years)` matches `01/20/1979`, `ada@example.com (Verified)` matches `ADA@EXAMPLE.COM`, and `(416) 555-0142` matches `416-555-0142`. Options per field: `column`, `label`, `ignore_case`, `remove`, `contains`, `day_first`.
- Every value is Same, Same after cleanup, Different, Not captured or Not checked. A record is a match, differs, failed to capture, or has no expected row. Fields a failed capture never reached count as Not checked, so they do not hide real blanks.
- New `comparison.csv` with one line per record and field. The exit code is now 1 when a value differs or a record has no expected row, as well as when a capture fails.
- `--report [RUN]` rebuilds a run's report and comparison from its `manifest.json` and the current result set and rules, without a browser. `--version` prints the tool's version. `--check` lists the compare rules and the rows with no expected row.

### A report built for long runs (`tools/web-capture/report_template.html`)
- The report is a new single page with the run's data inside it, so it opens from disk. It opens on how many records match and what the rest need, with a bar for Same, Same after cleanup, Different and Not captured.
- Records are filtered by result and by field, with a count of differences per field. Each record is one row with a square per field, so a field that is wrong everywhere shows as a column. Search, sort by most differences, and pages of 50 to 500 records keep long runs quick. A 100-record run on the demo portal takes under two minutes.
- A record opens beside the list with its expected and captured values, the characters that differ marked, what both sides read as after cleanup, the capture error, and its screenshots (loaded only when opened). `j` and `k` step through the view, `/` searches, and the address bar keeps the view so a link opens the same record. Download CSV saves the differences in the current view. Light and dark follow the system.

### Samples
- `samples/demo-portal/` is a static portal with 46 made-up people and a sign-in page that takes any email. `samples/capture.yaml` now opens each profile, saves an element screenshot, reads seven fields by their labels and compares them with `samples/expected.csv`. `samples/sample-run/` is that run over 48 records: 37 match, 8 differ, 2 are not in the portal and 1 has no expected row.
- The README walks through the demo, the compare rules and the report, with screenshots.

### Release workflow
- `publish.yml` now runs the PyPI and installer jobs only for `vX.Y.Z` releases, so a `web-capture-v*` release does not publish QAlprit.

### Lessons learned
- Real result sets and portal pages write the same value differently (dates with an age, emails with a badge, phone formats, abbreviated streets). An exact comparison flagged almost every record, so cleanup by field type is the default and the report shows both the raw and the cleaned values.
- A sample built from a real capture would have put client names, ids and a client host in the repo. The demo portal and its data are made up instead.

---

## [v0.1.51] - 2026-11-27

### Screen capture for AI-driven catalogs (`scripts/screen_capture.py`)
- New standalone script for capturing an Android app screen by screen while an AI agent drives the phone. It lives in `scripts/`, so the PyPI package, the Workbench and the desktop installers do not change.
- `serve` keeps one Appium UiAutomator2 session open (`waitForIdleTimeout: 0`, so animated screens read fine) and takes commands from a small local client: `tap`, `long_press`, `type`, `keypad`, `swipe`, `back`, `wait_for`, `snap`, or a YAML batch with `do`. Each call answers with the new screen as one line per element (label, id, centre), in about 0.2 s for a read and 1 to 3 s for a tap that changes the screen.
- Every action is appended to a path file (`paths/<name>.yaml`) with all the selectors the element offers (id, content-desc, text, index, position), so a path recorded in English replays in French by id.
- When the agent is stuck, a person can tap on the phone. Their taps, swipes, Back presses and typing are read from `getevent`, recorded into the same path with `by: person`, and reported to the agent on its next call. The script's own `adb input` events never show up there.
- Passcode keys become one `keypad` step with `${PIN}` and password fields become `${SECRET}`, so no secret is written to a path file.
- `run` replays paths on a new build. A step whose element is gone saves the screen as `NNN_<step>_MISSING.png` and `.xml`, stops that path and goes on to the next. Results get a `run.json` and an `index.html`.

### Lessons learned
- In a live test a tab label lived in `content-desc` ("Move Money") while the screen title used `text` ("Move money"). A target now matches text or content-desc, and case-insensitively, before a step gives up.
- A path opened on the lock screen recorded `com.android.systemui` as its app. The app field now moves to the first real app the path reaches.

---

## [v0.1.50] - 2026-11-27

### Faster steps
- Screenshot redaction on Android reads the page source once and finds the `sensitive: true` fields in it, instead of searching the device once per sensitive locator. With 22 sensitive locators that was about 21 searches (close to 1 s) after every step. Locators that cannot be matched offline (xpath, UiAutomator) still get a device search, and an unreadable page source falls back to the old searches. iOS keeps one search per locator, because XCUITest page sources are slow.
- New run setting for screenshots: every step (the default, as before), actions only (skips asserts and waits) or failures only. Failed steps and `screenshot` and `visual_compare` steps are always captured. CLI: `qalprit run --screenshots actions`. Workbench: Run > Options > Screenshots, remembered per browser. API: `screenshots` on `POST /api/runs/start`.

### Lessons learned
- A real-phone run spent 158 s on element searches and 65 s on screenshots against 7 s of clicks. Per-step evidence, not the device, set the pace. Check `appium.log` call counts before tuning waits or Appium settings.

---

## [v0.1.49] - 2026-11-27

### QAlprit Web Capture (`tools/web-capture/`)
- New standalone script that signs in to a web portal, repeats a list of YAML steps once per CSV row, and saves screenshots at the points you mark. It lives outside `src/qalprit/`, so the PyPI package, the Workbench and the desktop installers do not change.
- Sign-in tries SSO first: it types `SSO_EMAIL` from `.env` into each email field in the sign-in chain. If the identity provider asks for a password or MFA, the browser stays open for a manual sign-in and the run starts once the portal's signed-in page shows. The session is saved to `auth/session.json` and reused until it expires.
- Steps: `goto`, `click`, `fill`, `type`, `press`, `select`, `check`, `hover`, `scroll`, `wait_for`, `wait_for_url`, `screenshot` (with `mask:`), `extract` and `if_visible`, with `optional:` and `timeout:` on any step. `${column}` reads from the CSV, so a search field gets a new value on each pass.
- Each run writes per-row screenshots, `index.html`, `extracted.csv`, `manifest.json` and a masked log to `captures/<run-id>/`. `--check` validates the config and every CSV row without a browser.
- `tools/web-capture/samples/` holds a sample config, CSV and `.env` template, plus `sample-run/`, the report and screenshots from running that config against a test portal. The GitHub release attaches the tool and its samples as `qalprit-web-capture-0.1.49.zip`.
- Tests in `tests/test_web_capture.py`. The browser tests run against a fake portal and skip when Playwright is not installed, so CI needs no new dependency.

---

## [v0.1.48] - 2026-11-26

### Typing on an on-screen keypad (`steps/interaction_steps.py`, `validator.py`)
- `type` takes `keypad: true` for PIN pads and passcode screens that have no text field. It taps one key per character, filling `{key}` in the target's locator, for example `keyboard_key_{key}`. Secret values stay masked.
- The validator fills `{key}` for keypad steps, so their locators check out before a run.

### Step descriptions (`steps/base.py`)
- `assert_text` and `wait_for_text` with `matches:` now read "text matches /.../" in logs and reports. Before, they fell through to "contains 'None'".

### Lessons learned
- The Workbench lists a run only at `results/<run-id>/results.json`. An export that sorted runs into subfolders made them disappear from Runs & reports.

---

## [v0.1.47] - 2026-11-26

### Show the device during a run (`ui/index.html`, `background_devices.py`, `driver_factory.py`, `emulator_manager.py`)
- Run tests has a "Show the device while it runs" switch under Options. It shares the "Show the device window" setting, so changing either one changes both. Turning either one on restarts a background Android emulator with its window, as the setting already did in v0.1.46, and opens a background iOS simulator's window.
- When a run starts on an iOS simulator that is already booted in the background and the setting is on, its window opens.
- An Android emulator started with `-no-window` can't open a window later. When the switch is on and the chosen emulator still runs with no window, Start run shuts it down and the run boots it again with its window. The page also offers Restart with window.
- Windowless emulators are found from the emulator process list (`background_devices.windowless_android_emulators()`), not only from QAlprit's started-device list. Before, an emulator left over from an earlier session was missed, so the run reused it with no window even with the switch on.
- The AVD name of a running emulator is read from `ro.boot.qemu.avd_name` first (`background_devices.android_avd_name()`). `adb emu avd name` often needs the console auth token, so restarting with a window could boot the default AVD instead of the one that was running.
- Shutting down an Android emulator waits up to 20 seconds for it to exit, so restarting the same AVD doesn't hit its lock.

### Runs & reports (`ui/index.html`)
- The "Run ... finished" banner and its report link clear while a new run is going. Before, the previous run's result could stay on screen above the new run's progress.

### Lessons learned
- This work sat on a branch cut from v0.1.34 while main moved to v0.1.46. Replaying it dropped the `emu_proc is not None and emu_proc.poll() is None` guard in `shutdown()`. Rebase long-lived branches early and read the merged result, not only the conflict markers.

---

## [v0.1.46] - 2026-11-23

### Added

- **See the device during a run.** The run card on Runs & reports shows the screen after the latest step next to the log, refreshed every two seconds while the run goes (`GET /api/runs/screen`, newest step screenshot of the run, dataset rows included). It works with background emulators, simulators and phones.
- **Show window for a background Android emulator.** An emulator started with `-no-window` cannot open a window later, so Show window in the device menu, and turning on Show the device window in Settings, now offer to restart it with its window (`EmulatorJobManager.restart_android_with_window()`, through `POST /api/emulator/show_window` with `target: android`). It turns the setting on, stops the emulator and boots the same AVD. It refuses while a run or recording uses the device.
- **Update check.** The Workbench asks PyPI for the latest version at most once a day (cached in settings.json, sends only a `qalprit-update-check/<version>` user agent) and shows Update available in the status bar. Update runs `pip install --upgrade qalprit==<latest>` in the background for pip installs, and points to the releases page for the desktop app or a source checkout. Check for updates is in the top `...` menu, and Settings > Storage & cleanup has Check now and a switch to turn the daily check off (`QALPRIT_NO_UPDATE_CHECK=1` also turns it off). Module: `update_check.py`.

### Lessons learned

- **Show the device window only applied at boot.** The setting was saved, but a run reuses the emulator that is already running, which was started with `-no-window`. The checkbox looked broken. Settings that only take effect at boot need to say so and offer the restart.


### Fixed

- **A chosen app file now decides which app opens.** If the app file in the Run page is a different app from the environment's app id (for example a Wikipedia APK with an environment set to another app), QAlprit used to install the file and then ask Appium to open the other app, which failed with a long "Cannot start ... application" error. The run now uses the package or bundle id read from the file and says so in the run log. The same applies to `qalprit run --app` and Inspect. Helper: `env_for_app_file()` in `workbench_api.py`.
- **Run errors are one readable line.** When a run stops with an error, the banner and log show a short message with a next step (`friendly_error()`). The full Appium text and stack trace sit behind Show details, and stay in `appium.log`. Appium's "Consider checking the driver's troubleshooting documentation" boilerplate is cut, and a device missing from `adb devices` gets its own hint.
- **A failed run's status no longer sticks around.** The run card on Runs & reports stayed up with the error and log until the next run, even after a reload. It now has Dismiss, which clears the last run on the server too (`POST /api/runs/clear`, ignored while a run is going), and Save log, which downloads the run log with the full error text as `qalprit-<run id>.log` for investigation or a bug report (`GET /api/runs/log`).
- **Status banners show their colour again.** `showBanner()` added the colour class to a return value instead of the banner, so error, warning and success banners all looked the same.

### Added

- **Intro video.** A one minute tour (`web/media/intro.mp4`, with a poster) plays in the website hero: record a login on the iOS Simulator, record add to cart on an Android emulator, add data rows, and run the test. The README, and so the PyPI page, shows the same tour as a GIF (`web/media/intro.gif`) that links to the website.

### Changed

- **Screenshots match v0.1.44.** The six images in `web/screenshots/` were taken again from the current Workbench with the MDA sample app, and their alt texts on the website and in the README describe what they now show.

### Packaging

- **Desktop installers are paused.** Releases now publish to PyPI only. The Windows `.exe` and macOS `.dmg` jobs in `publish.yml` are skipped unless the repo variable `BUILD_DESKTOP` is `true` or a manual run ticks the `desktop` input. Use `pip install qalprit` and `qalprit ui` in the meantime. The last installers are on the v0.1.44 release.

### Lessons learned

- **A freshly booted emulator can fail the first step of a replay** with "waiting for the root AccessibilityNodeInfo". The same run passed on the next try. Let the emulator settle, or run once to warm it up, before recording demo footage or judging a locator.

---

## [v0.1.44] - 2026-11-23

### Added

- **Record the app that is open.** The recorder takes `app_source: "foreground"` (`POST /api/recorder/start`). It ignores the environment's app id, records whatever is open on the device, and saves a `launch` step for it first. On the home screen it records without an app. No Workbench control yet.

### Changed

- **Website copy is shorter.** `web/index.html` now has one sentence per section instead of paragraphs, and the engineer details moved out of the first screens.

---


## [v0.1.43] - 2026-11-22

### Added

- **Run on the app already installed.** A run no longer needs an app file. The Workbench app pickers (Run page, test run card, quick run, rerun) have *App already on the device*, and `qalprit run` works without `--app`. The app comes from the environment or from the journey's own `launch: {app: ...}` step, so tests recorded on a USB phone replay there as they are. Before the first step the run checks the app is installed (`is_app_installed`) and stops with "X is not installed on this device" if not.
- **`if_visible` step.** Runs its `then` steps when an element shows up within `timeout` (default 3s), and its `else` steps when it does not. Meant for popups and permission dialogs that show on the first run and not on the second.
- **`repeat` step.** Runs nested steps `times: N`, or `until: screen.element` with `max` rounds (default 10, at most 100). An `until` that never shows up fails the step, so the repeat is a check too. Each round sets `${round}` (or the `as:` name).
- Every step inside `if_visible` and `repeat` gets its own report row ("If shown:", "Otherwise:", "Round N:"), screenshot and failure handling. Workflow params reach nested steps, and a journey's blocks may call `run_flow`.
- `qalprit validate` checks blocks: branch and step lists, `times`/`max` range, `as` names, and the locators and variables of nested steps.
- **Only if shown in the recorder.** Click a recorded step and tick **Only if shown**: a tap is saved as `tap_if_visible`, other steps are wrapped in `if_visible`. Taps on Android permission and installer dialogs get this automatically. `POST /api/recorder/update` takes `optional`.
- The workflow and journey step editor lists `if_visible` and `repeat`, with their settings (and those of `wait_for_user`) as JSON in the value box.

### Changed

- Locator template values can use run variables, for example `params: {n: "${round}"}` or a dataset value. Before, only workflow params were filled in.
- The welcome guide asks where the Android app is, with two choices: **On my phone** (already installed, no file needed) or **App file** (installed for you). Picking the phone lists only USB phones on the next step, with Check again when none is plugged in. The recorder's empty app choice reads *App already on the device*, and the Record page and welcome text are shorter.

### Fixed

- Typing by hand on a phone was recorded as a plain tap when the tap landed on a field's label ("First name" drawn on top of the text field). A tap on a label inside a field now counts as the field, so the typed text becomes a `type` step.
- Typing a password on the phone recorded nothing, because a password field's text is always hidden and so never looked changed. The recorder now sees the field go from empty to filled and records a secret `type` step (`${SECRET_VALUE}`) for you to fill in. Elements carry a `filled` flag for this; the password itself is never read.
- The recorder's step editor can switch a recorded step between **Tap** and **Type** (`POST /api/recorder/update` takes `action`), so a missed text entry can be fixed without recording again.
- A failed run showed the raw Appium error, stack trace included, as a large block of red text. The Run page now shows the step, a one-line headline ("Could not find login.code within 12 s", "The connection to the phone dropped"), a hint on what to do next, and the full error behind **Show details**. Hints point out locators that break easily: generated ids with a UUID and xpaths that pick an element by its position. The run API adds `failure_summary` (`error_text.explain_failure()`).
- When the UiAutomator2 helper on the phone crashed or Appium stopped, a step kept polling until its timeout ran out. `wait_for_element` now stops at the first such error and reports `appium_session_failure`.

- `reset: reinstall` without an app file uninstalled the app and had nothing to install back. It now refuses before touching the device, and so does `clear_data` on iOS, which also uninstalls.
- Saving steps from the workflow and journey editor dropped fields the editor does not show (`wait_for_user` settings, `timeout`, `capture: off`, tap offsets) and silently left out steps it had no row type for. A row nobody edited is now saved exactly as loaded.

### Lessons learned

- A reset mode that removes the app must know it can put the app back. Check for the app file before the uninstall, not after.
- Nested steps are kept as raw YAML in the block's params and normalized when the block runs. That keeps workflow param substitution working and makes saving round-trip, at the cost of checking them separately in the validator.

---

## [v0.1.42] - 2026-11-21

### Added

- **`wait_for_user` step.** Pauses a run for something only a person can do: take a selfie, scan an ID card with the phone camera, sign in with a fingerprint, or type a value. The Run page shows the prompt with Done, Fail (with an optional note) and, for `optional: true` steps, Skip. `until: screen.element` ends the wait on its own when the next screen of the app shows up, and is checked again after Done. `input: NAME` asks for a value, saves it as `${NAME}` and types it into `target`. A value already set in `.env` or the dataset is used without asking, so CI runs do not stop. Screenshots are off for this step unless it sets `capture: on`. The report marks the step as done by a person and how long it took.
- **Wait for user in the recorder.** A new button adds the step with a prompt you type and pauses recording, so the taps you make while taking the selfie or scanning the ID are not saved as steps. Press Done on the bar to carry on recording.
- **`POST /api/runs/handoff`** answers a waiting step with `done`, `skip` or `fail`. `GET /api/runs/status` reports `handoff_pending` (and still `otp_pending`).

### Changed

- `enter_otp` uses the same hand-off broker (`qalprit/handoff.py`). `qalprit.otp` keeps the old names working.
- A long wait for a person touches the Appium session every few seconds, so the 180 second idle timeout no longer ends the session.
- A run with no Workbench and no terminal fails a hand-off step at once with a clear message instead of hanging.

### Lessons learned

- A person's step must never be retried like a flaky locator. Hand-off failures use `application_failure` (the person said it failed) or `environment_configuration` (nobody could answer), not a transient category.

---

## [v0.1.41] - 2026-11-21

### Added

- **Handoff documentation.** `AGENTS.md` now maps every module, explains how a test goes from recording to report, and lists the open work, so a new agent can pick the repo up cold.
- **Record on a USB Android phone.** Pick a plugged-in phone (shown as *USB phone*, with its model name) on the Record page and use the phone itself. The recorder listens to the phone's touchscreen with `adb shell getevent` and turns each gesture into a step: tap, long press, swipe (with how far the finger moved), Back (edge swipe or a hardware Back key), and typing (read from the text field). No app file is needed: the app already installed on the phone is used, and **Restart app** (on by default for phones) reopens it with its login and data kept. Saved tests use `reset: none`, so replays never wipe the phone. When the environment names no app, the flow starts with `launch: {app: <package>, restart: true}` for the app that was open.
- `long_press` step (`long_press: screen.element` or `{target, duration}`), replayed with `mobile: longClickGesture` on Android and `mobile: touchAndHold` on iOS.
- `launch` accepts an installed app id and `restart: true`.
- `POST /api/recorder/start` takes `start_mode`: `clear_data`, `restart` or `as_is`. Without it, `fresh_start` behaves as before.
- **Record across apps.** Opening an app from the home screen or recents while recording on Android becomes a `launch` step (`restart: true` the first time). A switch the app makes on its own, such as a browser sign-in, is not a step. Taps on the home screen itself are not recorded.
- **A screenshot for every recorded step.** The recorder keeps the screen each step led to (always redacted), shows it as a thumbnail in the step list, and saves it with the workflow under `references/flows/<workflow>/` with a `manifest.json`. Runs copy the matching screenshot next to each replay screenshot (`*_REF.png`) and store how many pixels changed (`reference_mismatch`). A flow edited after recording skips the stale screenshot and says so.
- **Jira and Confluence references.** Journeys take `references:` (issue keys or links). `qalprit refs`, `POST /api/references/fetch` and the journey settings' **Fetch** button pull them with `ATLASSIAN_BASE_URL`, `ATLASSIAN_EMAIL` and `ATLASSIAN_API_TOKEN` from `.env` and save them under `references/docs/`. The token is only sent to the configured site. Jira fields named like acceptance criteria, steps or expected results are included.
- **AI screenshot check.** `qalprit run --ai-review`, `qalprit review <results dir>`, the run dialog's **Check screenshots with AI** and **Review → Check with AI** send each step's recorded and replay screenshot, plus the reference text, to Claude (`claude-opus-5-5`, structured JSON output, server-side refusal fallback). Each step gets *pass*, *fail* or *unclear* with a reason and the requirement it checked; the test gets a summary and the requirements no step showed. Verdicts never change pass or fail. Results go to `ai_review.json`, `results.json` and the report. Needs `ANTHROPIC_API_KEY`.
- **Review dialog.** **Runs & reports → Review** shows recorded and replay screenshots side by side with the AI verdict, and **Looks right** / **Wrong** with a note per step (`POST /api/runs/review`). Decisions are saved in `results.json` and the HTML report. The Review button counts flagged steps nobody has reviewed yet.
- New dependency: `anthropic>=2.10,<3` (bundled in the Windows and macOS installers).
- **AI check provider.** The AI check can run on the Antigravity CLI (`agy`) or the GitHub Copilot CLI (`copilot`) as well as the Anthropic API. Pick one with `--ai-provider anthropic|agy|copilot` on `qalprit run` and `qalprit review`, the **Provider** menu in the run options and the Review dialog, or `QALPRIT_AI_PROVIDER` in `.env`. The CLIs run in a throwaway folder that holds the redacted screenshots as JPEGs plus a `review_request.md`, with no flag that approves tool use, and use their own sign-in. `QALPRIT_AGY_BIN`, `QALPRIT_COPILOT_BIN` and `QALPRIT_<NAME>_MODEL` override the program path and model. `ai_review.json` records the `provider`. Checked against `agy` 1.5.14 on macOS. The Copilot CLI path follows its documented `-p`, `--silent` and `--add-dir` flags but has not been run against a real install yet.
- Fix: the AI check showed "The anthropic package is not installed" for any error when that package was missing, hiding the real reason.
- **Jira & Confluence connection form.** **Settings & setup → Jira & Confluence** takes the site address, an account email and an API token or PAT, with optional separate site, email and token for each product. **Test connection** (`POST /api/atlassian/test`) reports Jira and Confluence separately, using values typed but not yet saved. **Save** (`GET`/`POST /api/atlassian/settings`) writes the keys to the workspace `.env` (new file is owner-only, other lines and comments are kept). Tokens are never sent back to the UI, only whether each is saved. A blank token keeps the saved one, and **Remove saved tokens** clears them. `JIRA_EMAIL`, `JIRA_API_TOKEN`, `CONFLUENCE_EMAIL` and `CONFLUENCE_API_TOKEN` are new; a product with its own token uses its own email (blank means a Bearer PAT), otherwise it falls back to `ATLASSIAN_*`. Missing-setup and 401 messages now point at Settings & setup instead of `.env`.
- **References on workflows.** A workflow takes `references:` in its front matter and has the same References field with **Fetch** in its Settings tab. A journey's effective references are its own plus those of every workflow it runs (`effective_references()`), used for the run result, the AI check, `qalprit refs --id` and the journey's settings note. Saving steps or recording again keeps a workflow's links.
- Android 16: the "Android App Compatibility" (16 KB page size) dialog is dismissed automatically when an element is not found because that dialog covers the app (`_dismiss_android_compat_dialog`). `appWaitActivity: "*"` is set on the `android_device` and `android_emulator` profiles so apps that open a different first activity start cleanly.
- Sample journey MDA-004 hides the keyboard after the address field so the City field stays visible.

### Changed

- Gestures done on the device itself (emulators too) are queued and hit-tested against the screen as it was when the finger landed. Before, a tap was dropped if the recorder was busy for more than a second, and a fast tap could match an element on the next screen.
- Key presses on the on-screen keyboard are no longer recorded as taps on the app element behind the keyboard. The recorder reads the keyboard's position from `dumpsys window InputMethod`.
- The touchscreen is picked from all input devices by preferring a multi-touch screen marked `INPUT_PROP_DIRECT`, so fingerprint sensors and styluses are skipped.
- Stopping a recording on a USB phone no longer shuts down running emulators, and the emulator Stop button is hidden while a phone is selected.

### Lessons learned

- Linux input only reports axis values that changed. A second tap on the same spot sends no X/Y, so the start point is taken at the first `SYN_REPORT` after the finger lands, not on the first X/Y line.
- Android leaves the on-screen keyboard out of the app's element tree. Any recorder that hit-tests real touches has to cut out the keyboard area first.
- A step's screenshot must be the screen *after* the step. Captures that happen while the next gesture is being handled belong to that gesture, so the recorder keeps the pre-touch screen for the previous step and only then refreshes.
- Every save path for a journey has to pass new fields through. The Workbench's step-only save rebuilt the spec from scratch and would have dropped `references:`.

---

## [v0.1.40] - 2026-11-18

### Fixed

- Android locators with a bare resource id, such as `id: Button`, now find their element. Appium's `id` strategy turns a bare id into `<package>:id/Button`, so apps that expose bare ids (Jetpack Compose test tags, for one) never matched and the step timed out with `locator_not_found`. QAlprit now matches both `Button` and `<package>:id/Button`. Fully qualified ids and iOS are unchanged.

- Choosing an app on the Record, Inspect or Run page no longer snaps back to the Settings app. A silent workspace reload (window focus, save, upload) copied the Settings "App in use" into every page picker. A reload now only fills a picker that is still empty.

### Changed

- The recorder step list, its edit bar and the run step trace show the element name without the screen prefix (`toggle_toggle`, not `recorded_flow.toggle_toggle`). The full name is in the tooltip, the editors and the saved files.

### Lessons learned

- A shared "current app" setting must only seed page pickers. If a periodic refresh writes it back into them, it overrides what the user chose.
- When a locator times out but the element is visible in the failure screenshot, compare the locator with `resource-id` in `page_sources/*_FAIL.xml`. A missing package prefix in the XML explains it.

---

## [v0.1.39] - 2026-11-18

### Changed

- `qalprit ui` in a browser no longer uses the folder you run it from. It opens the workspace saved in Settings, else `~/Documents/QAlpritWorkspace`, the same as the desktop app. Running it inside a source checkout used to turn the checkout into the workspace, so recorded workflows, screens, datasets and results landed in tracked files. Pass `--workspace <folder>` (alias `--project-root`) to open a specific folder. QAlprit does not add files to a folder you pass this way.

### Added

- Settings > Storage & cleanup has a **Choose folder** button for the workspace and the SDK data folder. It opens the operating system's folder chooser (macOS, Windows, and Linux with zenity or kdialog), then Save & Apply switches the workspace without a restart.
- A workspace inside a git repository gets a `.gitignore` containing `*`, so its files never show up in the repository's `git status`. QAlprit skips this when the folder is a repository itself, already has a `.gitignore`, or holds files git tracks. The Settings message says when this applies.

### Fixed

- Apps in subfolders of `apps/` (for example `apps/android/my-app.apk`) now appear in the app lists, and can be removed from the UI.

### Lessons learned

- A tool that edits files must never treat the current folder as its data folder by default. Keep user data in a folder the tool owns, and take a source checkout only when asked with an explicit flag.

---

## [v0.1.38] - 2026-11-18

### Fixed

- The top menus (More, device and the run-card menu) no longer sit open on top of the page in the macOS app. They are native `popover` elements, and WKWebView turns that feature off for an app linked against an old macOS SDK. The CI build used SDK 12.1, so every menu showed as a permanent box. This happened in earlier releases too, and it came back because the local build used a new SDK and hid the problem.
- `build_mac.sh` now relinks the app's executables against the current SDK with `vtool` and stops the build if the result is older than SDK 17.
- The UI no longer depends on the Popover API alone. If the browser lacks it, a small fallback gives the three menus the same open, close, outside-click and Escape behavior.

### Lessons learned

- A UI that works from `qalprit ui` in a browser, or from a locally built app, can still break in the released app. The CI PyInstaller bootloader is linked against SDK 12.1, and WKWebView hides newer web features (the Popover API here) from apps linked that way. Check a released DMG, not only a local build.
- Never ask the browser for `:popover-open` directly. Use `isPopOpen(el)`, which also works when the Popover API is missing.
- Run `vtool -show-build QAlprit.app/Contents/MacOS/QAlprit` on every macOS build. The `sdk` line must be 17 or higher.
- When a new web platform feature drives visible UI, add a fallback and test it with the feature switched off. `tests/test_webview_compat.py` guards the menus.

---

## [v0.1.37] - 2026-11-18

### Fixed

- Saving a journey after "Validate workspace" no longer fails with "null is not an object (evaluating 'b.hidden = false')". The editor finds its status banner by a marker class, and the status updates replaced the whole class list, so the next Save could not find the banner. A `setBannerKind()` helper now changes only the status class. Nine places had the same pattern, including the settings and run banners.
- Runs from a workflow or journey page use the app chosen in the Run Configuration card. They used to take the app from the top-right pill, so an iOS app picked there could launch for an Android run. "Re-run" on the Runs page now picks an app that fits the run's platform.

### Added

- Run Configuration has an **App** picker, filtered to the chosen platform. It starts on the app the workflow was recorded against, then the top-right app if it fits, then the first app that fits. The device and app you pick stay selected while you browse rows.
- Recorded workflows remember their app. `flows/*.md` gains an optional `apps:` map (`android: apps/x.apk`, `ios: apps/X.app`), saved by the recorder and kept when you edit the workflow. A journey uses the app of the first workflow it runs.

### Lessons learned

- Do not assign `className` on an element other code looks up by class. Toggle only the classes that change.

---

## [v0.1.36] - 2026-11-17

### Fixed

- Recording now starts from a fresh app. The recorder clears the app's data before the first screen, the same way test runs do, so a replay begins where the recording did. Turn off "Fresh app" next to the Start button to record from the app's current state.


### Switches and saving (`steps/`, `recorder.py`, `ui/index.html`)
- New `set_toggle` and `assert_toggle` steps with `state: on | off`. A recorded tap on a switch flips it, so a rerun could turn it off when it was already on. `set_toggle` reads the state first and taps only when needed. The recorder now saves `set_toggle` with the state the switch ended in, and the assert bar has a **Switch state** button that records `assert_toggle`.
- The steps editor has a state dropdown (On/Off) for both steps.
- The workflow and journey editor shows **Unsaved changes** after any edit, asks before switching to another test and warns before the window closes. Saving now shows a toast, because the old confirmation sat below the step list and was easy to miss.

### New `enter_otp` step (`otp.py`, `steps/interaction_steps.py`, `recorder.py`, `ui_server.py`, `ui/index.html`)
- A recorded flow no longer replays the OTP you typed while recording, which fails on the next run. `enter_otp: login.otp_field` stops the run, asks for the current code, and types it into the field.
- Workbench: a prompt appears in the live run strip with a code box. Terminal: the run asks on the console. CI: set `OTP` in `.env` or a dataset column and nothing pauses. With none of these the step fails with a message that says what to set, instead of hanging.
- Recorder: the type bar has an **Enter OTP** button. It types the code you give into the device but saves only `enter_otp`, so no code lands in the flow, dataset or report.
- The captured code is masked everywhere and stored as `${OTP}` for later steps in the same run.

---

## [v0.1.34] - 2026-11-17

### Devices run in the background (`background_devices.py`, `emulator_manager.py`, `driver_factory.py`)
- Android emulators start with `-no-window -no-audio` and iOS simulators start without opening Simulator.app, so no device window covers the Workbench. The recorder mirror shows the screen instead.
- This applies however the device starts: from the device menu, from the recorder, or from a run where Appium boots the AVD (`appium:avdArgs`) or the simulator (`appium:isHeadless`).
- New setting "Show the device window" under Settings, Devices, for people who want the window. It is off by default.
- QAlprit records the devices it starts in `started-devices.json` next to `settings.json`, and drops entries for devices that are no longer running.
- The top bar shows a background device as "Running in background", with Stop. For an iOS simulator it also has Show window (`POST /api/emulator/show_window`). An Android emulator started without a window cannot show one later, and the message says to turn the setting on and start it again.

### Clean quit (`desktop.py`, `ui_server.py`, `cli.py`)
- Quitting the Workbench stops the recorder, any run, any device boot still in progress, and the Appium servers they started. It then shuts down the background devices QAlprit started. Devices you started yourself, or started with a visible window, keep running.
- The cleanup also runs on Cmd+Q and the window close button. pywebview's Cocoa host exits the process from C on Cmd+Q, so Python `finally` blocks never ran there before.

### Ask before quitting mid-work (`desktop.py`, `ui_server.py`)
- Quitting while a test run is going, while the recorder has steps you have not saved, or while a device is still starting now asks first, with "Keep working" and "Quit anyway". It names what would be cut short.
- It uses the native dialog on each platform (NSAlert on macOS, a message box on Windows) and covers Cmd+Q, Alt+F4 and the window close button. If nothing is in progress, the app quits without asking.

### Test installers without publishing (`.github/workflows/publish.yml`)
- The PyPI upload now runs only for a published GitHub Release. Running the workflow by hand builds the Windows `.exe` and macOS `.dmg` as downloadable files for testing and publishes nothing.

### Progress you can follow (`recorder.py`, `ui/index.html`)
- The recorder shows each phase (starting Appium, starting the device, opening the app, capturing the first screen) with elapsed seconds. After 45 seconds it says it is still working and that Stop cancels.
- Stop now works while the recorder is still starting. It kills the Appium server it launched and the half-started session is discarded.
- The live mirror refreshes every 0.8 seconds instead of 2, and the status polls every 0.7 seconds instead of 1.1.
- Device boots report progress in the device menu and end with a toast that says the device is ready or why it failed.

### Run tests page (`ui/index.html`)
- Running has its own page in the sidebar instead of a modal. The modal hid errors behind its grey backdrop.
- Two steps replace eight dropdowns. "What to run" is One test, A suite or All tests, with one test picker that groups journeys and workflows. "Where to run it" holds the platform, environment, device and app. Retries, redaction and data rows sit under Options, in plain words.
- A summary card shows the choices before you start, and errors appear on the page in that card until you change something.
- Device names say "running" or "off, starts when needed" instead of `[Booted]`, `[Shutdown]` and `[Offline AVD]`, and iOS versions read "iOS 26.5" instead of "iOS 26 5".
- Toasts now show above any open dialog.

### Runs & reports (`ui/index.html`)
- The first column is the run date in local time ("Today, 1:12 PM", "Yesterday, 9:05 AM", "Nov 14, 4:30 PM"). Hover shows the full timestamp and run id.

### Clearer run errors (`workbench_api.py`)
- Missing `${variables}` are grouped into one line that names the test and says where to add a value (a data row or the environment), instead of one repeated line per variable and per step.

### Recorder starts each new test empty (`recorder.py`, `ui_server.py`, `ui/index.html`)
- Saving a workflow clears the recorded steps, so "Record a new test" no longer shows the workflow you just saved. The test name changes to an unused one such as `new-test-2`.
- "Record a new test" asks before it throws away steps you have not saved. Cancel keeps them on the page.
- New "Clear all" button next to Undo last, and `POST /api/recorder/clear`. A live recording keeps running.
- Save asks before it replaces a workflow that already has that name. Before, it replaced it without asking.

### Journeys use their workflow's data rows (`workbench_api.py`, `validator.py`, `ui/index.html`)
- A journey that runs a workflow with data rows now runs once per row, using that workflow's rows. Before, it looked only for rows on the journey itself and stopped with "No selected datasets found".
- Validation counts a workflow's data row columns as values for its params when a journey calls it, so the journey no longer has to pass `username` and `password` itself.
- The Run tests page ticks "Run once for each data row" when the picked test or its workflow has rows, and shows the row count. Unticking it stays unticked until you pick another test.

### Lessons learned
- A modal dialog lives in the browser's top layer, so toasts and banners outside it render under its backdrop. Show errors inside the dialog, or put the toast host in the top layer too (`popover="manual"`).
- Recorded workflows can contain `${name}` values typed by hand. The recorder only registers variables it creates itself, so a hand-typed one has no source until a data row or environment value is added. The run error now says so.

---

## [v0.1.33] - 2026-11-16

### Guided start (`ui/index.html`)
- New welcome screen on launch. It explains what QAlprit does in a few lines, then asks for the platform (Android or iPhone), the app file and the device, and opens the recorder with the test named.
- Apps you added before show as cards, and new ones can be dropped in or picked from disk. Devices list as "Running now", "Starts automatically" or "A real phone plugged in", without internal profile ids.
- Returning users get "Skip to Testing space". A checkbox turns the welcome screen off, and "Show the welcome guide" in the top bar menu brings it back.

### Testing space (`ui/index.html`)
- The app now opens on a home view. It shows counts, a setup checklist for new workspaces, every workflow and journey as a card, and the latest results.
- Each card has Run, plus a menu with Open and edit, Rename, Duplicate and Delete. Run starts right away with the platform, app and device from the top bar and the workflow's selected dataset rows. "Custom run..." keeps the full run dialog.
- Search and an All, Workflows and Journeys filter sit above the cards.

### Create, rename and delete everywhere (`workbench_api.py`, `ui_server.py`)
- Rename for workflows and journeys (`POST /api/flows/rename`). It moves the dataset CSV with the file and rewrites every `run_flow` that points at a renamed workflow, in steps and teardown.
- Delete for runs (`POST /api/runs/delete`, which removes a batch and its per-row runs), app files (`POST /api/apps/delete`), saved elements (`POST /api/screens/delete`) and environments (`POST /api/environments/delete`, which keeps at least one).
- Duplicating or deleting a workflow now copies or removes its dataset too.
- Every delete checks its path stays inside the workspace and asks for confirmation in the UI.

### Clearer navigation and copy (`ui/index.html`, `recorder.py`)
- Sidebar items have a one line description: Testing space, Record a test, Workflows, Journeys, Runs & reports, Elements, Settings & setup.
- Labels use plain sentence case ("Capture screen", "Find elements", "App") instead of tool jargon such as "Inspect XML Dump" or "App Binary".
- Elements has a search box, wraps long locators instead of cutting them off, and shows more rows.
- Fixed run step lists overflowing their card, app actions stacking in Settings, and the unstyled file picker.
- The Settings apps table keeps sizes on one line and breaks long app IDs at the dots. A running Android emulator no longer shows its serial twice in the device list.

### Device list (`devices.py`)
- The Android emulator list now reads the same AVD folder that Appium and the emulator manager boot from. Before, it could offer an emulator from `~/.android/avd` that failed to start with "Avd ... is not available".

### Workspace loading (`datasets.py`, `ui_server.py`)
- Deleting the last data row of a workflow left a CSV with only a header. The next overview load raised "CSV contains headers but zero data rows", the server closed the connection, and the Workbench showed "QAlprit is not responding" with every list empty. The files were never lost. A header-only CSV now loads as a workflow with variables and no rows. Importing one is still rejected.
- If a dataset CSV still cannot be read, the overview skips it and names the file in a warning instead of failing the whole request.
- GET endpoints now return a JSON error with the reason, as POST endpoints already did, instead of dropping the connection.

### Docs
- README and AGENTS.md describe the welcome guide and the new view names.
- Website and README screenshots are retaken from 0.1.33, with live recordings on the iOS Simulator and an Android emulator. The README adds a Testing space screenshot.

### Lessons learned
- v0.1.32 changed a lot under the hood but looked the same, so users saw no improvement. UI work now gets a local .dmg build and a walk-through with screenshots before release.
- A file the app writes must be one it can read back. The dataset editor saved a header-only CSV that the loader rejected, and one unguarded loader call took down the whole Workbench. Loaders that feed the overview now degrade per file.

---

## [v0.1.32] - 2026-11-16

### Live recorder reliability (`recorder.py`, `driver_factory.py`, `inspector.py`, `error_text.py`)
- The recorder now spots the iOS "Save Password" sheet and similar system prompts and taps "Not Now" for you. Before, the sheet covered the app, every tap missed, and the mirror looked frozen.
- iOS sessions turn off password autofill (`appium:autoFillPasswords: false`), so the sheet shows up less often to begin with.
- The iOS mirror takes screenshots with `xcrun simctl io <udid> screenshot`, which includes the keyboard. WDA screenshots leave it out. If simctl fails twice, the mirror goes back to WDA.
- Keyboard detection on iOS checks for a visible `XCUIElementTypeKeyboard` element instead of trusting WDA's flag, which stays "shown" after the keyboard closes.
- If the Appium session dies, the recorder reports "Session lost" with a next step and keeps the recorded steps so you can still save them.
- Only editable fields count as sensitive. Short tokens such as "pin" must stand alone to match, so labels like "Spinner" are no longer masked.
- New `error_text.py` turns stack traces into one readable line with a hint (`friendly_error`, `clean_error`).

### Typed values as variables (`recorder.py`, `workbench_api.py`, `ui_server.py`)
- "Save" can turn typed values into `${variables}` (on by default). The variable name comes from the field, so a login becomes `${username}` and `${password}`.
- Saving seeds `datasets/flows/<name>.csv` with a `recorded` row and marks password columns as secret. Saving again keeps rows you added. If "Also create a journey" is on, the journey gets the same dataset.
- The password stays out of the flow file, reports, and logs.

### Flows remember their platform (`spec_loader.py`, `workbench_api.py`, `validator.py`)
- Flows accept an optional `platforms:` list, like journeys. The recorder writes the platform it recorded on, and editing a flow keeps it.
- Validation only checks locators for those platforms. A flow recorded on iOS no longer fails with "missing definition for platform 'android'". Flows without the field behave as before.
- The Workflows view opens a single-platform flow on that platform.

### Workbench UI (`ui/index.html`, `desktop.py`)
- Replaced every browser `alert`, `confirm`, and `prompt` with in-app toasts and dialogs. These work in the .dmg and .exe, where pywebview blocked or hid the browser ones.
- The Record panel is simpler. Removed the nested CSV import (it stays in the Workflows rail), the Wait mode, the duplicate redaction checkbox, and the extra hide keyboard button. Added gesture buttons (swipe up and down, back, hide keyboard, wait 2s), Enter and Escape shortcuts, and cancel buttons on the type and assert panels.
- The recorder sends one action at a time and shows "Working..." while it runs, so double clicks no longer record duplicate steps.
- Secret values show as dots in the step list and use password inputs when edited.
- Starting a new recording asks before it discards unsaved steps. Save stays disabled until there are steps, and it then opens the workflow on its Variables tab.
- Desktop builds allow downloads (`ALLOW_DOWNLOADS`), so CSV export works in the .dmg and .exe.
- When the server stops responding, the UI says so in plain words instead of showing "Failed to fetch".

### Docs and diagrams
- `README.md` covers the desktop installers and a new "Record in the Workbench and replay with CSV data" walkthrough.
- `docs/authoring-guide.md` has a new section on flow files (`platforms:`), recording with variables, and CSV datasets, including `${ENV_VAR}` cells for real credentials.
- `docs/agent-instructions.md` and `AGENTS.md` describe recorded flows, their datasets, and `error_text.py`.
- `web/architecture.svg` and `docs/architecture.drawio` show "Record or Author" and one run per CSV row. The website's recorder card mentions dataset replay.
- `docs/QAlprit-Overview.pptx` shows the current version and test count.

### New logo (`web/`, `docs/logo/`, `ui/`, `report.html.j2`, `packaging/`)
- Replaced the cartoon phone logo with a flat mark: a magnifier with a check inside, on a teal tile. A wide lockup with the wordmark lives in `qalprit-logo.svg`.
- The same mark is used for the web favicon, the Workbench header, both report headers, the macOS `.icns` and the Windows `.ico` (drawn by the build scripts).
- Swapped the mark in the three checked-in sample reports in place. Their embedded screenshots are unchanged because the original run folders no longer exist.

### README and website (`README.md`, `web/index.html`, `web/styles.css`, `web/screenshots/`)
- README now leads with the desktop app and a five step walkthrough: install, record by clicking, save, add data rows, run. CLI, CI and hand-edited files moved to a section for engineers.
- Website hero and copy are click-first, with a "How it works" tour and a download call to action.
- Added five real Workbench screenshots (iOS login recording, Android add to cart recording, workflow steps, datasets, runs) taken against the public Sauce Labs demo app.
- Added `web/social-card.png` (1200x630) for link previews.

### Root causes and lessons learned
- **Frozen mirror on "Save Password".** iOS shows the sheet above the app after a password field is filled. The recorder kept tapping app coordinates under it. System prompts need their own detection pass on each refresh, before any hit test.
- **Keyboard missing from the mirror.** WDA screenshots render the app layer only. Use the simulator's own screenshot when you need what the user sees.
- **Recorded iOS flows failed validation.** Flows had no platform field, so the validator checked them for both platforms. Anything the recorder creates should carry the context it was recorded in.

### Tests
- Added `tests/test_recorder_reliability.py`: prompt detection, sensitivity rules, friendly errors, typed value parameterization, saving with variables and dataset seeding, iOS-only flow validation, iOS keyboard detection, and simctl screenshots with WDA fallback.
- Updated the UI structure tests for the new Record panel and the in-app dialogs.
- Live check on the iOS Simulator: recorded a login, saved it with variables, added a second CSV row, and ran both rows. Both passed and the password appeared nowhere in the output.

---

## [v0.1.31] — 2026-11-16

### macOS DMG & Workbench Redesign (`src/qalprit/ui/index.html`, `driver_factory.py`, `recorder.py`, `emulator_manager.py`, `ui_server.py`, `workbench_api.py`)
- **Daily-First Navigation (`Workflows` Default + `Settings & Setup` Sub-Tabs)**: Promoted daily views to the top of `WORKBENCH` (`Workflows` default landing page, `Journeys`, `Record`, `Runs & Reports`) and moved 1-time setup (`Setup & Devices`, Environment & Package Config, App Binaries, Toolchain Doctor, Storage & Cleanup) into clean sub-tabs inside **`Settings & Setup`** (`Environments & Apps`, `Devices & Toolchain`, `Storage & Cleanup`), eliminating overlapping tables and card clutter.
- **Auto-Booting on `Start recording` & `Run`, Stop-All Cleanup, Flow Naming & Hide Keyboard (`src/qalprit/driver_factory.py`, `recorder.py`, `ui/index.html`)**:
  - Updated `_ensure_ios_simulator_ready()` in `create_appium_driver()` so any live `Start recording`, `Workflow`, `Journey`, or CLI run automatically boots a shutdown macOS iOS Simulator and populates valid `udid` + `platformVersion` (eliminating `'' cannot be coerced to a valid version number` without needing a separate Boot click).
  - Simplified the `Record` toolbar (removed redundant `Boot` button; **`Start recording`** boots device + app, **`Stop recording`** ends recording + shuts down the virtual emulator/simulator, replaced confusing **`Screen tag`** input with synced **`Flow name`** deriving clean locator prefixes).
  - Cleared `#recPhoneImg`, `#recOverlays`, and elements immediately in `RecorderManager.stop()` and `applyRecorderState()` whenever stopped or shut down.
  - Added **`Hide keyboard`** (`#btnRecHideKeyboard` & `#btnRecTypeHideKb`), verified `is_keyboard_shown()` after `self._driver.hide_keyboard()` (falling through to keyboard dismiss keys, `mobile: hideKeyboard`, safe header tap, and scroll-drag dismiss when XCUITest returns silently), filtered `XCUIElementTypeKeyboard` / `XCUIElementTypeKey` boxes out of `inspector.py` overlays (so keyboard outlines never block app CTAs like Login), treated accessible React Native `XCUIElementTypeOther` CTAs as clickable, and widened `.rec-step-row` action badge track to prevent `hide_keyboard` label overlap.
  - Made `#recStartForm` the single source of truth on the Record page (hiding competing topbar `.hide-on-record` switchers while recording), preserved `avd:<name>` and `sim:ios:<udid>` dropdown choices into `_resolve_device_profile()` (shutting down mismatched virtual devices before switching targets), and ensured `Stop recording` kills both Android emulators (`adb emu kill` + `_emulator_proc`) and iOS Simulators (`xcrun simctl shutdown` + closing `Simulator.app`).
  - Added step reordering (`↑` / `↓` + drag-and-drop) and step duplication (`Duplicate` / `⧉`) to both the Live Recorder (`RecorderManager.update_step` + `/api/recorder/update`) and Workflows/Journeys Steps Editors, while hiding unnecessary value/secret/update inputs for `tap`, `assert_visible`, `back`, and `hide_keyboard` steps.
- **Resizable Split Panels, Default `Steps` Tab & `Record New` CTA (`src/qalprit/ui/index.html`)**:
  - Added draggable `split-handle` resizers (clamped `min`/`max` limits + `localStorage` persistence + double-click reset) across Sidebar, Workflows, Journeys, Dataset/Run Config, Recorder, and Runs & Reports panels, and widened the default Workflows/Journeys rail (`272px`) so names stay readable.
  - Changed default active sub-tab on **Workflows** (`flowTab`) and **Journeys** (`specTab`) from `Variables & datasets` to **`Steps`**.
  - Added prominent **`Record New`** buttons in the Workflows rail and header (`#btnRailRecordNew`, `#btnWorkflowRecordNew`) that launch straight into the Live Recorder.
  - Made topbar `.ctx-chip` labels cleanly ellipsize on narrower windows.
- **Added Emulator / Simulator Shutdown API (`src/qalprit/emulator_manager.py`, `src/qalprit/ui_server.py`)**: Implemented `EmulatorJobManager.shutdown()` and `POST /api/emulator/shutdown` to shut down running Android emulators (`adb emu kill`) and macOS iOS Simulators (`xcrun simctl shutdown <udid>`), wired to `#devicePopoverMenu`, per-row `Shutdown` buttons, and `Stop recording`.
- **Fixed `Device 'android_emulator' is for 'android', not 'ios'` Mismatch**: Fixed `/api/recorder/start`, `/api/inspect/live`, and `RunJobManager.start()` defaulting `device_profile` to `"ios_simulator"` when `platform == "ios"`, added built-in `ios_simulator`/`android_emulator` fallback in `_resolve_device_profile()`, and synced `Platform` ↔ `Device` ↔ `App Binary` across Record/Journeys/Workflows.
- **Fixed Top-Right Overflow Menu (`#topMoreMenu`), Horizontal Grid Clipping & Settings Keys**: Anchored `.menu-popover` cleanly below triggers, removed duplicate `"Workflows library"`, constrained CSS grid tracks (`minmax(0, 1fr)`, `min-width: 0`), and aligned `loadSystemPreflight()`, `loadCleanupTargets()`, `btnCleanupSelected`, and `btnRecSaveAll` with exact backend JSON keys.

### Root Causes & Lessons Learned
- **iOS `'' cannot be coerced to a valid version number` on Shutdown Simulator**: Leaving `platformVersion` blank while no iOS Simulator is booted caused Appium XCUITest to pass an empty runtime string during version parsing. Resolving and booting the target simulator in `create_appium_driver()` guarantees every run and recorder session starts cleanly even from a cold Shutdown state.
- **Hardcoded Fallback `android_emulator` vs Nested UI Popups**: Omitting or clearing `device_profile` on `/api/recorder/start`, `/api/inspect/live`, or `/api/runs/start` previously defaulted to `"android_emulator"` even when `platform == "ios"`. Always derive platform-matched defaults on the server and expose live platform/device selection explicitly.
- **CSS `[popover]` Placement & `minmax(0, 1fr)`**: Native `[popover]` defaults to `(0, 0)` unless anchored via coordinates, and CSS Grid `1fr` expands to `min-content` width unless written `minmax(0, 1fr)` with `min-width: 0` on ancestors.

### Tests
- Added `test_hide_keyboard_ios_continues_when_silent_no_op` in `tests/test_driver_factory.py` and `test_ui_redesign_layout_ios_boot_and_api_contracts`, `test_ios_default_device_profile_and_emulator_shutdown`, `test_ios_auto_boot_in_driver_factory_and_recorder_stop_clears_preview`, and `test_inspector_ignores_ios_keyboard_overlays_and_marks_cta_clickable` in `tests/test_datasets_and_redesign.py`, and verified all views via headless Chrome DevTools DOM + screenshot checks.

---

## [v0.1.30] — 2026-11-16

### Desktop Workbench Redesign (`src/qalprit/ui/index.html`)
- **Modern Dark IDE Workbench Shell**: Replaced the 4-step wizard with a sleek dark-slate + teal (`#2dd4bf`) desktop shell shared across both `QAlprit.exe` and `QAlprit.app` (`.dmg`), featuring a compact top context bar (`Env`, live device status dot, active app binary), left Workbench & Library sidebar (`Setup & Devices`, `Record`, `Journeys`, `Runs & Reports`, `Workflows`, `Screens & locators`, `Settings`), and live bottom status bar (`Appium 2`, `Emulator`, `Toolchain`, `v0.1.30`).
- **Redesigned Record Workspace (`Record`)**: Clean single-line toolbar (`Screen tag`, `Session target`, `Redact secrets`, `Import workflow`, `Start/Stop recording`), phone bezel live mirror with `Tap / Type / Assert text / Wait` modes, editable `STEPS` sequence, and `INSPECTOR` pane showing live locator + redacted XML snippet (`src/qalprit/inspector.py`).
- **Variables & CSV Datasets Workspace (`Workflows` & `Journeys`)**: Added tabbed detail views (`Steps`, `Variables & datasets`, `Settings`) with CSV import/export, row selection checkboxes, `${ENV_VAR}` badges, masked secret cells (`•••••• secret`), live `Step 1 preview`, and right-side `Run Configuration` (`Dry run` & sequential `Run N datasets`).
- **Batch Runs & Proof Inspector (`Runs & Reports`)**: Added grouped batch rows (`batch_report.html`) with expandable dataset child rows (`HTML · MD · JUnit`) and a right-side failure inspector showing step error details, clickable screenshot thumbnail + lightbox, step timeline, and `Re-run dataset`.

### Backend & CLI Dynamic Variables (`src/qalprit/datasets.py`, `runner.py`, `validator.py`, `cli.py`)
- Added `src/qalprit/datasets.py` for CSV parsing/export, `${ENV_VAR}` cell resolution, secret-column masking (keeping raw secrets out of `.md` files and UI payloads), and variable extraction from steps.
- Updated `TestSpec` (`params`), `StepContext` (`dataset_vars`), `validate_project` (`--data` CSV and `datasets/` variable support), `TestRunner` (session-reusing batch dataset execution + `batch_id`/`dataset_name`), `generate_batch_report()`, `/api/datasets*` endpoints, and CLI `qalprit validate --data` / `qalprit run --data --dataset`.

### Tests
- Added `tests/test_datasets_and_redesign.py` covering CSV parsing/masking, validator dynamic variables, `/api/datasets*` endpoints, sequential batch dataset execution with secret redaction, CLI `--data`, and inspector `xml_snippet` generation.

---

## [v0.1.29] — 2026-11-16

### Backend & Live Mirror Fixes (iOS Scrolling & Bottom Tab Bar Controls)
- **Fix iOS Retina Scaling on Scrollable Screens (`src/qalprit/recorder.py`)**: Never set `already_pixel_space = True` when `self._platform == "ios"` (and require both `x` and `y` dimensions beyond `1.15×` on non-iOS). Previously, any iOS `ScrollView` / catalog screen with off-screen items below `win_h * 1.15` (e.g., `y2 = 1170 > 874 * 1.15` on `iPhone 17 Pro`) falsely skipped `3x` Retina scaling, shrinking all overlays into the top-left `1/3` corner and making bottom controls (`Catalog`, `Cart`, `More`) unclickable.
- **Prioritize Visible On-Screen Elements & Raise Mirror Element Cap (`src/qalprit/recorder.py`)**: Raised `RecorderManager.status()["elements"]` cap from `80` to `250`, sorted visible on-screen elements ahead of scrolled off-screen items, and skipped `visible=False` items in `hit_test_element()`.

### UI Improvements
- **Interactive-First Overlay Z-Order & Offscreen Clamping (`src/qalprit/ui/index.html`)**: Updated `renderRecorderElements()` to clamp partially off-screen boxes cleanly to `[0..100%]`, skip invisible/zero-area/oversized (`>75%`) wrappers, and sort static labels below clickable/editable controls so buttons and bottom tab bars always sit cleanly on top with accurate hover tooltips.

### Tests
- Extended `test_recorder_scales_ios_retina_rects_redacts_and_swipes_in_points` (`tests/test_workbench_and_desktop.py`) with an offscreen scrolled card (`y2 = 1170 > 874 * 1.15`) and bottom `TabBar` `Cart` button to prove `3x` Retina scaling and on-screen priority hold on scrolling iOS pages.

### Root Cause & Lesson Learned
- Checking `max_y2 > win_h * 1.15 or max_x2 > win_w * 1.15` confused scrollable logical-point content extending past the viewport with raw pixel coordinates — passing single-screen pages (e.g., Product Details) while breaking scrollable Catalog/Feed screens. XCUITest XML always reports logical points regardless of scroll depth, and visible viewport controls must never be crowded out by an arbitrary `[:80]` slice before rendering overlays.

---

## [v0.1.28] — 2026-11-15

### Backend & macOS Android Emulator Setup Fix
- **Copy Real `cmdline-tools` Directory in Writable SDK (`src/qalprit/doctor.py`)**: Updated `_link_or_copy_dir()` and `_sync_bundled_sdk_into()` to always copy `cmdline-tools` as a real directory (`copy_real=True`) instead of symlinking it on macOS/Linux, and to automatically heal any pre-existing POSIX symlink left by earlier builds into a real directory while preserving already-downloaded `system-images/` and `emulator/`.

### Tests
- Updated `test_prepare_writable_android_sdk_and_find_sdkmanager` (`tests/test_workbench_and_desktop.py`) to verify `cmdline-tools` is never a symlink and that stale POSIX symlinks at `cmdline-tools` are healed into real directories.

### Root Cause & Lesson Learned
- On macOS `.dmg`, `_sync_bundled_sdk_into()` symlinked `cmdline-tools -> /Applications/QAlprit.app/Contents/Resources/runtime/android-sdk/cmdline-tools`. Although `sdkmanager --sdk_root=...` downloaded `system-images;android-34;google_apis;arm64-v8a` into the writable user SDK, `avdmanager` computes its SDK root via shell `APP_HOME="$(pwd -P)"` and Java `AvdManagerCli` `Path.toRealPath()` (`../../`), resolving symlinks back into the read-only `.app` bundle where zero system images exist (`Error: Package path is not valid. Valid system image paths are: null`). Always materialize `cmdline-tools` as a real directory inside the writable SDK across all OSes.

---

## [v0.1.27] — 2026-11-15

### Backend Fixes
- **Direct Workflow Execution & Dry-Run Mode (`src/qalprit/validator.py`, `src/qalprit/workbench_api.py`)**: Added `flow_name: str | None = None` support to `validate_project()` and `RunJobManager.start()`, allowing any saved workflow under `flows/` to be validated, previewed via Dry Run, and executed directly in Step 4 as a synthetic `FLOW-<SLUG>` test spec even before wrapping it into `specs/*.md`.
- **iOS `.zip` Binary Validation (`src/qalprit/validator.py`)**: Accepted `.zip` alongside `.app` and `.ipa` in `valid_exts["ios"]` so compressed iOS Simulator app bundles no longer trigger misleading extension warnings.
- **Actionable Mismatch Errors (`src/qalprit/workbench_api.py`)**: Replaced the generic `"No matching test journeys found to run."` error with specific diagnostics naming existing journeys on other platforms (e.g., `SMK-001 [android]`), other suites, or available `flows/`.

### UI Improvements (Windows `.exe` & macOS `.dmg` Parity)
- **Step 4 Direct Workflow Selector & Live Match Diagnostics (`src/qalprit/ui/index.html`)**: Added a `Workflow (Optional)` picker (`#runFlowFilter`), live `#runMatchHint` diagnostics explaining platform/suite matches or mismatches before running, and a `Run ->` button on saved workflows in Step 3 (`#flowsTable`), plus Step 2 `btnRecGoRun` support even when saving only a workflow.
- **Step 3 iOS Target Platform Auto-Default (`src/qalprit/ui/index.html`)**: Defaulted `#specPlatIos` to checked on macOS hosts (`Darwin`) and whenever an iOS binary/platform is active (`!STATE.specPlatUserTouched`), matching `resetJourneyBuilderToNew()` so newly authored journeys on Mac aren't accidentally saved as `[android]`-only.
- **Accurate Redaction Label (`src/qalprit/ui/index.html`)**: Updated `syncRunRedactToEnv()` copy from `"off by default for '...'"` to `"enabled/off in '...' config (editable in Step 1C)"` so it reflects the configured `environments.yaml` flag unambiguously.

### Tests
- Added `test_validate_project_accepts_ios_zip_and_single_flow_mode` (`tests/test_validator.py`) and `test_run_job_manager_supports_direct_flow_and_helpful_mismatch_error` (`tests/test_workbench_and_desktop.py`).

### Root Cause & Lesson Learned
- Step 3's `#specPlatIos` HTML checkbox started unchecked on initial load (only `resetJourneyBuilderToNew()` checked `hostOs === "Darwin"`), causing journeys created on Mac to save with `platforms: [android]` while Step 4 defaulted to `ios` (`All Journeys (0)`), and Step 4 lacked any selector to run standalone `flows/*.md` directly. Keep initial HTML/overview defaults aligned with `reset*()` helpers, validate `.zip` as a first-class iOS simulator binary extension, and surface platform/suite mismatches immediately in both the UI hint and backend error messages.

---

## [v0.1.26] — 2026-11-15

### Backend & Live Recorder Fixes
- **iOS Retina `2x`/`3x` Live Mirror Coordinate Scaling (`src/qalprit/recorder.py`)**: `RecorderManager._capture_snapshot_locked()` now scales XML element `rect` bounds from logical iOS points (`driver.get_window_size()`, e.g., `402×874`) to PNG screenshot pixels (e.g., `1206×2622` on 3x Retina), fixing overlay alignment, direct image click hit-testing, and Pillow black-marker redaction on the Live Mirror while keeping `driver.swipe()` in logical window coordinates.
- **iOS Tappable Element & Shell Filtering (`src/qalprit/inspector.py`)**: Detects native XCUITest interactive tags (`XCUIElementTypeButton`, `Link`, `Cell`, `Switch`, `Tab`, `SegmentedControl`, `Stepper`, `MenuItem`) as `clickable=True` (since iOS XML omits `clickable="true"`) and filters out full-screen container shells (`XCUIElementTypeApplication`, `XCUIElementTypeWindow`, `hierarchy`, `AppiumAUT`).

### UI & Web Showcase
- **Mirror Overlay Stacking (`src/qalprit/ui/index.html`)**: Filters hidden/oversized (>85% viewport) overlays and sorts bounding boxes largest-to-smallest with ascending `z-index` (`.rec-box:hover` at `z-index: 999`) so nested buttons sit above parent wrappers.
- **Website Update (`web/index.html`)**: Updated hero copy, execution strip, Step 01, Workbench showcase, and architecture summary to highlight live emulator screen capture for building workflows and smoke tests with minimal AI / LLM usage, and synced release badge to `v0.1.26`.

### Tests
- Added `test_inspector_detects_ios_clickable_buttons_and_skips_app_shell` (`tests/test_inspector_and_cli.py`), `test_recorder_scales_ios_retina_rects_redacts_and_swipes_in_points` (`tests/test_workbench_and_desktop.py`), and included `tests/test_appium_manager.py` macOS `/usr/bin/java` `JAVA_HOME` guard regression tests.

### Root Cause & Lesson Learned
- iOS Appium `page_source` and `get_window_size()` report **logical points**, whereas `get_screenshot_as_png()` returns **2x/3x Retina pixels**, and XCUITest uses tag names instead of `clickable="true"`. Always normalize element rectangles against `px / win` before rendering overlays, hit-testing taps, or drawing live mirror masks, and treat iOS button/cell/tab tags as `clickable=True`.

---

## Engineering Lessons Learned (Read Before Modifying Installers, CI, or Runtimes)

1. **Never mutate files inside macOS `*.app/Contents/` at build or runtime (`v0.1.23`)**: Rewriting `extensions.yaml` inside an already-signed `.app` invalidates `CodeResources` and causes macOS Gatekeeper to report `"QAlprit" is damaged and can't be opened`. Keep `.app/Contents/` read-only/immutable (`get_qalprit_data_dir() / "appium_home"` symlinks), run `codesign --verify --deep --strict` after smoke tests and `ditto`, and keep bundled runtime files `u+w` so `xattr -dr` works cleanly (`v0.1.24`, `v0.1.25`).
2. **Gate frozen GUI/WebView imports in CI installer scripts (`v0.1.24`, `v0.1.25`)**: Always install `.[desktop]` and collect platform WebView/PyObjC frameworks in both `qalprit.spec` files, and execute `--check-desktop` inside the compiled binary during `build_mac.sh` and `build_win.ps1` so packaging never silently falls back to opening a web browser.
3. **Handle Apple Xcode layout changes & `CommandLineTools` (`v0.1.24`, `v0.1.25`)**: Xcode 27 removed `Developer/Applications/Simulator.app` in favor of `Contents/Applications/DeviceHub.app`. Auto-detect via shared `find_xcode_developer_dir()` across `doctor`, `devices`, `appium_manager`, `emulator_manager`, and `driver_factory`, pass `appium:isHeadless = true` when legacy `Simulator.app` is absent, and validate simulator binaries (`iphoneos` `.ipa` vs `iphonesimulator` `.app.zip`) before calling Appium.
4. **Inno Setup `{app}` & 6.6+ Pascal Script rules (`v0.1.18`, `v0.1.19`)**: Never reference `{app}` inside `Check:` functions or `InitializeSetup` before directory selection (`An attempt was made to expand the "app" constant before it was initialized`). Match Inno Setup 6.6+ `CreateCustomForm` signatures.
5. **Android `sdkmanager` & AVD/DLL consistency (`v0.1.20`, `v0.1.21`)**: Always prefer `cmdline-tools/latest/bin/sdkmanager` over legacy `tools/bin` (which crashes under Java 17 with `NoClassDefFoundError: javax/xml/bind/annotation/XmlSchema`), resolve AVD SDK root from `image.sysdir.1` to prevent `PANIC: Broken AVD system path`, and verify Windows `AdbWinApi.dll` + `AdbWinUsbApi.dll` alongside `adb.exe`.
6. **Follow OS storage conventions & selective cleanup (`v0.1.17`, `v0.1.18`)**: Never silently create multi-GB SDKs in unapproved home folders; discover existing runtimes first, use AppData / Application Support + `Documents/QAlpritWorkspace`, and let users selectively retain or remove tools, caches, and workspaces on uninstall.

---

## [v0.1.25] — 2026-11-15 (`cf0e8a6`)

### Backend & Core
- Unified macOS Xcode discovery via `find_xcode_developer_dir()` and `_macos_xcode_env()` in `src/qalprit/doctor.py`, reused by `devices.py`, `appium_manager.py`, `emulator_manager.py`, and `driver_factory.py` (ensuring `DEVELOPER_DIR` resolves even when `xcode-select` points to `CommandLineTools` or non-default `Xcode*.app` installs).
- Added early iOS Simulator binary guard `_validate_ios_simulator_app_binary()` in `driver_factory.py` to reject physical-device `iphoneos` `.ipa` or Android `.apk` files with an actionable error before Appium startup.
- Updated `qalprit doctor` to warn when Xcode has `0 available simulator(s)` with instructions to install a Simulator runtime.

### UI, Packaging & CI
- Added `--check-desktop` self-check to `src/qalprit/desktop.py` (`check_desktop_webview_runtime`) and invoked it inside both `packaging/macos/build_mac.sh` and `packaging/windows/build_win.ps1`.
- Changed `chmod -R u+w "${RUNTIME_TARGET}"` across all bundled macOS runtime files prior to `codesign`.
- Synced visible `v0.1.25` badge in `web/index.html` and added `tests/test_driver_factory.py` + `tests/test_workbench_and_desktop.py` coverage.

---

## [v0.1.24] — 2026-11-15 (`0fd2bfb`)

### Backend & Core
- Added Xcode 27+ support in `driver_factory.py` (`_xcode_has_legacy_simulator_app()`): automatically sets `appium:isHeadless = True` on iOS Simulator sessions when `Developer/Applications/Simulator.app` does not exist.
- Updated `emulator_manager.py` `boot_ios_simulator()` to fall back to Apple's `DeviceHub.app` when `open -a Simulator` fails.
- Added default `ios_simulator` and `ios_device` profiles in `src/qalprit/desktop.py` (`_DEFAULT_DEVICES_YAML`).

### Packaging & Root Cause Fixes
- **Standalone macOS Window Fix**: Installed `.[desktop]` in `packaging/macos/build_mac.sh` and collected `webview`, `objc`, `Cocoa`, `Foundation`, `AppKit`, `WebKit`, `Quartz`, `Security`, and `UniformTypeIdentifiers` + `NSAppTransportSecurity` in `packaging/macos/qalprit.spec`.
- **Clean `xattr` on JRE**: Added `chmod -R u+w "${RUNTIME_TARGET}/jdk"` before `codesign` to prevent `Errno 13: Permission denied` on `0444` Temurin `jdk/legal/*` files during `xattr -dr com.apple.quarantine`.

---

## [v0.1.23] — 2026-11-15 (`46c63d6`)

### Root Cause Fix
- **macOS Gatekeeper `"QAlprit" is damaged and can't be opened`**: `ensure_portable_appium_home()` in `src/qalprit/doctor.py` previously rewrote `extensions.yaml` inside `dist/QAlprit.app` after `codesign` during CI smoke testing (and on writable `/Applications/QAlprit.app` launches), breaking the sealed signature.
- Added `_is_inside_macos_app_bundle()` so `.app/Contents/` is never mutated; `APPIUM_HOME` symlinks and `extensions.yaml` live under `get_qalprit_data_dir() / "appium_home"` with automatic stale-symlink refresh.
- Enforced `codesign --verify --deep --strict` post-smoke and post-`ditto` in `packaging/macos/build_mac.sh` and updated `HOW-TO-OPEN.txt` for macOS Sequoia/Tahoe.

---

## [v0.1.22] — 2026-11-15 (`8d5df07`)

### Backend, UI & Web
- Added environment-aware PII black-marker redaction (`redact_screenshots` in `EnvironmentConfig`: default `False` for `dev`/`development`/`local`, `True` for `qa`/`pre-prod`/`prod`).
- Added live toggle in `RecorderManager` (`POST /api/recorder/redaction`), CLI `--redact` / `--no-redact` in `cli.py`/`runner.py`, and UI switches in Step 1C, Step 2, and Step 4 (`src/qalprit/ui/index.html`).
- Updated `web/index.html` (`https://qalprit.vattitude.ca/`) showcasing interactive recording, redaction toggle, OS-standard storage, and cleanup.

---

## [v0.1.21] — 2026-11-15 (`e1bace6`)

### Backend & Installer Fixes
- Fixed Android Emulator `PANIC: Broken AVD system path` by resolving/matching `image.sysdir.1` in AVD `config.ini` against installed SDK roots (`doctor.py`, `emulator_manager.py`).
- Fixed Windows `adb.exe` `AdbWinApi.dll was not found` error by validating `AdbWinApi.dll` and `AdbWinUsbApi.dll` presence in `NeedsAndroidSdkRuntime()` (`packaging/windows/installer.iss`) and `doctor.py`.

---

## [v0.1.20] — 2026-11-15 (`86c9d6b`)

### Backend & Root Cause Fix
- Fixed `sdkmanager install failed: NoClassDefFoundError: javax/xml/bind/annotation/XmlSchema` under Java 17 by ensuring `find_android_tool("sdkmanager")` (`doctor.py`) prefers modern `cmdline-tools/latest/bin/sdkmanager` over legacy `tools/bin/sdkmanager`.

---

## [v0.1.19] — 2026-11-15 (`d025bc6`)

### Installer Fix
- Updated `packaging/windows/installer.iss` `CreateCustomForm` Pascal Script calls (`CreateCustomForm` parameter arity) for Inno Setup 6.6+ compatibility.

---

## [v0.1.18] — 2026-11-15 (`3b27694`)

### Backend, UI & Installer Fixes
- Fixed Windows installer `Runtime error (at 6:717): An attempt was made to expand the "app" constant before it was initialized` by deferring `{app}` path checks cleanly until after target directory initialization (`packaging/windows/installer.iss`).
- Added selective cleanup across backend (`src/qalprit/cleanup.py`, `qalprit cleanup` CLI, `/api/system/*` endpoints), Desktop UI (`src/qalprit/ui/index.html`), and Windows uninstaller checkboxes so users can selectively keep or remove workspace journeys, Android SDK/AVDs, and settings/caches.

---

## [v0.1.17] — 2026-11-15 (`919a730`)

### Backend & UI
- Added OS-standard directory resolution (`src/qalprit/paths.py`): `~/Documents/QAlpritWorkspace` and `%LOCALAPPDATA%\QAlprit` / `~/Library/Application Support/QAlprit`, avoiding root home folder clutter (`NTUSER.DAT`, oversized unprompted `~/.qalprit`).
- Added pre-install system software discovery (`discover_system_software`) and user-approved SDK/workspace storage wizard controls in `ui/index.html` and `packaging/windows/installer.iss`.

---

## [v0.1.16] — 2026-11-15 (`c304689`)

### Backend, UI & Installer
- Added smart Windows installer upgrade detection skipping unchanged bundled runtimes (Node, Appium, Java, Android SDK) unless **Force reinstall** is checked.
- Added streamlined 4-step workbench UI with inline workflow/journey CRUD and per-journey run selection.
