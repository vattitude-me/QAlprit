<p align="center">
  <img src="https://raw.githubusercontent.com/vattitude-me/QAlprit/main/docs/logo/qalprit-logo.png" alt="QAlprit logo" width="96" />
</p>

<h1 align="center">QAlprit</h1>

<p align="center">
  <strong>Mobile QA. Bugs caught with proof.</strong><br />
  Capture every screen of your app, by hand or with an AI agent. Replay it on the next build. Get proof of what changed.
</p>

<p align="center">
  <a href="https://qalprit.vattitude.ca"><img src="https://img.shields.io/badge/web-qalprit.vattitude.ca-0f766e" alt="Website" /></a>
  <a href="https://github.com/vattitude-me/QAlprit/releases/latest"><img src="https://img.shields.io/github/v/release/vattitude-me/QAlprit?label=download&color=0f766e" alt="Latest release" /></a>
  <a href="https://pypi.org/project/qalprit/"><img src="https://img.shields.io/pypi/v/qalprit?label=pypi&color=5B3DF5&cacheSeconds=3600" alt="PyPI" /></a>
  <a href="https://github.com/vattitude-me/QAlprit/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-green.svg" alt="License: MIT" /></a>
</p>

<p align="center">
  <a href="https://qalprit.vattitude.ca"><img src="https://raw.githubusercontent.com/vattitude-me/QAlprit/main/web/media/intro.gif" alt="A one minute tour of QAlprit: record a login on the iOS Simulator, record add to cart on an Android emulator, add data rows and run the test" width="900" /></a><br />
  <sub>One minute tour. <a href="https://raw.githubusercontent.com/vattitude-me/QAlprit/main/web/media/intro.mp4">Watch the full video</a>.</sub>
</p>

QAlprit tests mobile apps and records what they look like. You click through your app once, or let an AI agent do it. QAlprit saves the steps and a screenshot of every screen. When a new build arrives, it repeats the same steps and shows you what is different.

## Three ways to capture

| | Record by hand | AI-driven capture | Website capture |
|---|---|---|---|
| Who drives | You, by clicking or using your phone | An AI coding agent, and you can step in | A fixed list of steps |
| Works on | Android and iOS Simulator | Android | Chromium, Firefox, WebKit |
| You get | A test you can rerun, with a full report | A catalog of every screen it reached | Screenshots, plus a check of the values on each page |
| Best for | Regression tests on every build | Mapping a large app quickly | Opening the same page for many records |
| Where it is | `pip install qalprit` | [`scripts/screen_capture.py`](https://github.com/vattitude-me/QAlprit/blob/main/scripts/screen_capture.py) in this repo | [`tools/web-capture`](https://github.com/vattitude-me/QAlprit/blob/main/tools/web-capture/README.md) in this repo |

### 1. Record by hand

Your device shows up live in the Workbench, a page in your browser. Click a button and QAlprit records a tap. Click a field and it records typing. Click a label and it records a check. No test code to write.

<p align="center">
  <img src="https://raw.githubusercontent.com/vattitude-me/QAlprit/main/web/screenshots/record-android.png" alt="The QAlprit Workbench recording an add to cart flow on a live Android emulator" width="900" />
</p>

You can also plug in an Android phone and use the phone itself. QAlprit follows your taps, swipes, typing and Back, then turns them into steps. If the app is already installed and signed in, you don't need the app file.

- **The same steps, with many inputs.** Text you type becomes a variable. Add rows to a table, and the test runs once per row.
- **You can take over mid-run.** The run can pause for a selfie, a fingerprint or a one-time code, then carry on.
- **Popups are handled.** Mark a step **Only if shown**, or repeat steps until something appears.
- **Changes are visible.** Each replay screenshot sits next to the recorded one, with a score for how much the screen changed.

### 2. AI-driven capture

An AI coding agent, such as Claude Code, works the app while QAlprit saves every screen. After each action QAlprit tells the agent what is on the new screen, so the agent can choose its next move.

```bash
python scripts/screen_capture.py serve                  # terminal 1: holds the device session open

python scripts/screen_capture.py path checkout          # terminal 2: start a flow
python scripts/screen_capture.py tap "Add to cart"      # tap, wait for the screen to settle, save it
python scripts/screen_capture.py screen                 # list what is on screen now
python scripts/screen_capture.py stop

python scripts/screen_capture.py run results/screen-capture/paths/checkout.yaml   # replay it on a new build
```

- **A person and an agent share one phone.** If you tap the phone by hand, QAlprit records it in the same flow, marked `by: person`.
- **Steps survive a change of language.** Each step keeps several ways to find its element. A flow recorded in English can replay in French when the elements have ids.
- **Missing elements are reported.** If a new build moved or removed something, QAlprit saves that screen as `_MISSING`, stops that flow and goes on to the next one.
- **Passcodes typed on the phone stay out of the steps.** Recognized passcode keys are saved as `${PIN}` and password fields as `${SECRET}`.

Each screen is saved as a picture and as a list of its elements. One page, `index.html`, shows them all, grouped by flow. These pictures are not blacked out, so use test accounts.

### 3. Website capture

Sign in once, then open the same pages for every row in a CSV file. Give it the values you expect and it compares them with what each page shows. The report lists the differences first.

<p align="center">
  <img src="https://raw.githubusercontent.com/vattitude-me/QAlprit/main/tools/web-capture/docs/report-overview.png" alt="Web Capture report for 100 made-up records: 77 match the expected values and 23 need a look" width="900" />
</p>

This is a run on the demo portal with made-up records. Follow the [Web Capture guide](https://github.com/vattitude-me/QAlprit/blob/main/tools/web-capture/README.md) to try it.

---

## Get started

### 1. Install

You need Python 3.10 or newer and [Node.js](https://nodejs.org).

```bash
pip install qalprit
npm install -g appium
appium driver install uiautomator2   # Android
appium driver install xcuitest       # iOS, on a Mac with Xcode

qalprit doctor                       # tells you what is missing
qalprit ui                           # opens the Workbench in your browser
```

For Android you need an emulator or a USB phone. **Settings & setup** can create an emulator for you. For iOS you need a Mac with Xcode and an iOS Simulator. Real iPhones are not supported yet. Ready-made Mac and Windows installers are paused, so use `pip` for the current version.

### 2. Record

Click **Record a new test**. Pick the platform, the device and your app file (`.apk` for Android, `.app` or `.zip` for the iOS Simulator), then click **Start recording**. Use the app the way a customer would. Each click shows up as a step that you can edit, move or delete.

When you record on a USB phone, turn on USB debugging first. Keep the phone upright and wait about a second on each new screen. Home, recents and two-finger gestures are not recorded.

### 3. Save

Click **Save workflow**. QAlprit stores how to find each element and turns what you typed into variables such as `${username}`.

<p align="center">
  <img src="https://raw.githubusercontent.com/vattitude-me/QAlprit/main/web/screenshots/workflow-steps.png" alt="A recorded workflow with seven steps and typed values replaced by variables" width="900" />
</p>

### 4. Add data

Open **Variables & datasets**. What you typed is already the first row. Add rows or import a CSV file. Secret columns show as dots.

<p align="center">
  <img src="https://raw.githubusercontent.com/vattitude-me/QAlprit/main/web/screenshots/datasets.png" alt="Dataset table with three rows, a masked password column and a run panel" width="900" />
</p>

### 5. Run and read the report

Pick the rows and click **Run**. You can stop a run at any time. Each run gives you a report for people and a result file for your build pipeline.

<p align="center">
  <img src="https://raw.githubusercontent.com/vattitude-me/QAlprit/main/web/screenshots/runs.png" alt="Runs and reports view with two data rows that both passed" width="900" />
</p>

| File in `results/<run-id>/` | What it is for |
|---|---|
| `report.html` | Open it in a browser to see each step, its screenshot and why a test failed |
| `junit.xml` | Pass and fail results for your build pipeline |
| `summary.md` | A short table for a pull request |
| `results.json` | The same data for other tools |
| `screenshots/` | A picture of each step, with secret fields blacked out before saving |

See a [live sample report](https://qalprit.vattitude.ca/sample-report) from the Sauce Labs demo app:

<table>
  <tr>
    <td align="center" width="50%">
      <img src="https://raw.githubusercontent.com/vattitude-me/QAlprit/main/examples/mda-sample-run/previews/mda_02_locked_out.jpg" alt="MDA-002 locked out login screen with password redacted" width="240" /><br />
      <sub><strong>MDA-002:</strong> Password blacked out; error message verified.</sub>
    </td>
    <td align="center" width="50%">
      <img src="https://raw.githubusercontent.com/vattitude-me/QAlprit/main/examples/mda-sample-run/previews/mda_04_payment_redacted.jpg" alt="MDA-004 checkout payment screen with card number and CVV redacted" width="240" /><br />
      <sub><strong>MDA-004:</strong> Card number and CVV blacked out in memory.</sub>
    </td>
  </tr>
</table>

---

## Ask AI to check the screens (optional)

A test can pass while the screen looks wrong. The AI check compares each replay screenshot with the recorded one, and with the text of your Jira issues or Confluence pages. Each step gets *pass*, *fail* or *unclear*, with a reason. You have the final say with **Looks right** or **Wrong**. The AI check never changes a test's result.

```bash
qalprit run ... --ai-review            # during a run
qalprit review results/<run-id>        # on a finished run
```

| Provider | What it needs |
|---|---|
| `anthropic` (default) | `ANTHROPIC_API_KEY` in `.env` |
| `agy` | The Antigravity CLI, signed in |
| `copilot` | The GitHub Copilot CLI, signed in. Not yet tested on a real install |

Pick one with `--ai-provider` or `QALPRIT_AI_PROVIDER`. Connect Jira and Confluence under **Settings & setup > Jira & Confluence**, then add links under **References** on a test. The connection has been tested with stand-in servers only, not yet with a live Atlassian site.

## Where your data goes

- Tests, data and reports stay on your computer.
- The AI check is the exception. If you turn it on, it sends screenshots and reference text to the provider you chose, with secret fields blacked out first.
- In AI-driven capture, your AI agent sees the text on each screen, and its provider may too.
- Jira and Confluence tokens are kept in your `.env` file and sent only to your own site.
- Once a day QAlprit asks PyPI whether there is a newer version.

---

## How it is built

![QAlprit architecture: three columns for recording by hand, AI-driven capture and website capture, from who drives to what you get](https://raw.githubusercontent.com/vattitude-me/QAlprit/main/web/architecture.svg)

A recorded test goes through five steps. **Record** saves plain text files. **Validate** checks them before a device is touched. **Run** repeats the steps through Appium. **Mask** blacks out secret fields. **Report** writes the proof. Every replay follows the saved steps, and no AI decides what to tap.

| Part | Built with | Why |
|---|---|---|
| Engine and command line | Python 3.10+, Click, Pydantic | Runs on Mac, Windows and Linux, and checks test files before use |
| Workbench | Python's built-in web server, plain HTML and JavaScript | Runs locally, with no web framework to install |
| Test files | Markdown, YAML, CSV (PyYAML, python-frontmatter) | Easy to read, and easy to review in git |
| Device control | Appium 2 on Node.js, Appium-Python-Client | One way to drive both platforms |
| Android | UiAutomator2 and adb | Emulators and USB phones |
| iOS | XCUITest and `simctl` | iOS Simulator on a Mac |
| Recorder | Appium screenshots and element lists, `adb getevent` | Turns clicks, or touches on a real phone, into steps |
| Screenshots | Pillow | Blacks out secrets and measures what changed |
| Reports | Jinja2, JUnit XML | One HTML file for people, one XML file for pipelines |
| AI check | Anthropic SDK, or the Antigravity or Copilot CLI | Optional, and you choose who does it |
| AI-driven capture | Local server on `127.0.0.1`, Appium UiAutomator2 or adb alone | Any agent that can run a command can use it |
| Website capture | Playwright, PyYAML | Real browsers, with the sign-in saved |
| Desktop window | pywebview, PyInstaller | Optional, for the Mac and Windows apps |
| Quality checks | pytest, GitHub Actions on Python 3.10, 3.11 and 3.12 | Runs on every pull request |

---

## Command line and CI

Everything the Workbench saves is a text file, so tests live in git and run in your pipeline.

| File | Holds |
|---|---|
| `flows/<name>.md` | A workflow: steps you can reuse |
| `specs/<suite>/*.md` | A journey: an end-to-end test made of workflows |
| `screens/screens.yaml` | How to find each element on Android and iOS |
| `datasets/flows/<name>.csv` | One row per test case |

| Command | What it does |
|---|---|
| `qalprit ui` | Opens the Workbench. Uses `~/Documents/QAlpritWorkspace` unless you pass `--workspace <folder>` |
| `qalprit doctor` | Checks that Python, Node, Appium and the device tools are ready |
| `qalprit devices` | Lists phones, emulators and simulators |
| `qalprit list` | Lists tests, workflows and elements |
| `qalprit inspect --platform <p>` | Reads the current screen and suggests ways to find its elements |
| `qalprit validate --suite <s> --env <e>` | Checks tests without a device |
| `qalprit run --platform <p> --device <d>` | Runs tests. Add `--app <file>` to install a build first |
| `qalprit review <results folder>` | Runs the AI check on a finished run |
| `qalprit refs --id <test>` | Fetches the linked Jira and Confluence text |
| `qalprit report <results folder>` | Rebuilds the report |
| `qalprit cleanup` | Lists or removes tools QAlprit installed |

To try the sample suite, clone this repo, copy `config/env.example` to `.env`, and put `mda-2.3.0-27.apk` from the [Sauce Labs demo app](https://github.com/saucelabs/my-demo-app-android/releases) in `apps/`. Then:

```bash
qalprit validate --suite mda --env mda
qalprit run --platform android --device android_emulator --app apps/mda-2.3.0-27.apk --env mda --suite mda
```

You can also hand the work to an AI coding agent. Paste this:

> Follow [Agent Instructions](https://github.com/vattitude-me/QAlprit/blob/main/docs/agent-instructions.md) to run QAlprit against `apps/<your app>` on `<android or ios>`. Fix broken locators without hiding real app bugs, and open the final `report.html`.

To work on QAlprit itself, or to use AI-driven capture:

```bash
git clone https://github.com/vattitude-me/QAlprit.git
cd QAlprit
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -v
```

## More docs

- [Authoring guide](https://github.com/vattitude-me/QAlprit/blob/main/docs/authoring-guide.md): every step you can use in a test
- [AI agent instructions](https://github.com/vattitude-me/QAlprit/blob/main/docs/agent-instructions.md): how an agent can run and maintain your tests
- [Web Capture guide](https://github.com/vattitude-me/QAlprit/blob/main/tools/web-capture/README.md): setup and options
- [Changelog](https://github.com/vattitude-me/QAlprit/blob/main/CHANGELOG.md), [contributing](https://github.com/vattitude-me/QAlprit/blob/main/CONTRIBUTING.md), [security](https://github.com/vattitude-me/QAlprit/blob/main/SECURITY.md) and the [MIT license](https://github.com/vattitude-me/QAlprit/blob/main/LICENSE)

---

<sub><strong>QAlprit</strong> (<a href="https://qalprit.vattitude.ca">qalprit.vattitude.ca</a>). Managed by <a href="https://vattitude.ca">vattitude.ca</a></sub>
