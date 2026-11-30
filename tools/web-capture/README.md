# QAlprit Web Capture

A small Python script that signs in to a web portal, clicks through a fixed list of steps, and saves a screenshot at each point you mark. The steps repeat once per row of a CSV file, so you can open a different customer, account or order on every pass and capture the screens for each one.

Give it a result set as well and it checks what it read on each page against the values you expect, then writes a report built for long runs: every record on one page, the ones that need a look first.

![The report for a 100-record run, with the records that need a look listed first](docs/report-overview.png)

It is separate from the QAlprit mobile engine and is not part of the PyPI package.

## Install

```bash
cd tools/web-capture
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
```

## Try it on the demo portal

`samples/demo-portal/` is a small static portal with 46 made-up people. Its sign-in page takes any email, the way an SSO page would. Serve it in one terminal:

```bash
python3 -m http.server 8000 -d samples/demo-portal
```

Then, in another:

```bash
cp samples/.env.example .env            # PORTAL_URL=http://localhost:8000
cp samples/capture.yaml capture.yaml    # the steps and the compare rules
cp samples/data.csv data.csv            # the dataset: 48 person ids
cp samples/expected.csv expected.csv    # the result set: what each profile should say
.venv/bin/python web_capture.py
```

The run takes about a minute. It signs in, opens each profile, saves a screenshot of it, reads seven fields and checks them against `expected.csv`. Two of the ids are not in the portal, one has no expected row, and eight profiles hold a value that really differs, so the run ends with exit code 1 and a report that shows all of them. `samples/sample-run/` is the output of this exact run.

## Set up for your portal

Start from the same four files and change them:

- `.env`: your portal's address and your SSO email.
- `capture.yaml`: the sign-in check, the steps for one record, and the `compare` block.
- `data.csv`: one row per record to capture.
- `expected.csv`: optional, the values each record should show.

## Samples

The `samples/` folder is shared with the team and ships with each release as `qalprit-web-capture-<version>.zip`.

| File | What it shows |
| --- | --- |
| `samples/capture.yaml` | A full config: SSO sign-in, a profile opened per CSV row, an element screenshot, seven fields read by their labels, and a `compare` block. |
| `samples/data.csv` | The dataset: one person id per row. |
| `samples/expected.csv` | The result set: the values each profile should show, written the way a back-office export would write them. |
| `samples/.env.example` | The two values the tool reads from `.env`. |
| `samples/demo-portal/` | The static portal the sample runs against. Every name, email and phone number in it is made up. |
| `samples/sample-run/` | The output of the sample run. Open `index.html` to see the report. |

Your own copies sit next to `web_capture.py`. `capture.yaml`, `data.csv`, `expected.csv` and `.env` there are gitignored, as are `auth/` (the saved session) and `captures/` (your runs), so real portal details and screens stay on your machine.

## Run

```bash
.venv/bin/python web_capture.py --check          # check the config and every CSV row, no browser
.venv/bin/python web_capture.py                  # run every row
.venv/bin/python web_capture.py --rows 1-3,7     # only these rows
.venv/bin/python web_capture.py --fresh-login    # throw away the saved session and sign in again
.venv/bin/python web_capture.py --login manual   # skip SSO and sign in by hand
.venv/bin/python web_capture.py --headless       # hide the browser
.venv/bin/python web_capture.py --report         # rebuild the latest report, no browser
.venv/bin/python web_capture.py --report 20261129-200046   # or a given run
```

`--report` reads the run's `manifest.json` again and checks it against the current `expected.csv` and `compare` rules. Use it after you fix the result set or change a rule, without opening the portal again.

Each run writes to `captures/<run-id>/`:

| File | What it holds |
| --- | --- |
| `<row label>/01_<name>.png` | Screenshots in step order. A failed row ends with `NN_FAIL.png`. |
| `index.html` | The report. One file with the data inside, so it opens from disk and can be sent on with the run folder. |
| `extracted.csv` | One line per row with the values from `extract` steps. |
| `comparison.csv` | With `compare`: one line per record and field, with the result, the expected value and the captured value. |
| `manifest.json` | Row status, errors, screenshot files, page URLs and titles. |
| `capture.log` | What each step did. Secret values show as `***`. |

The exit code is 0 when every row passed and, with `compare`, every record matched. It is 1 when a row failed, a value differs or a record has no expected row, and 2 when the config or login is wrong.

## Compare with a result set

Add a `compare` block and name each `extract` step after a column in the result set:

```yaml
data:
  csv: data.csv            # the dataset: which records to open
  label: "${person_id}"

steps:
  - goto: "/profile.html?id=${person_id}"
  - extract: email
    selector: "xpath=//dt[normalize-space()='Email']/following-sibling::dd[1]"
  - extract: date_of_birth
    selector: "xpath=//dt[normalize-space()='Date of Birth']/following-sibling::dd[1]"

compare:
  expected: expected.csv   # the result set
  key: person_id           # the column that joins it to data.csv
  fields:
    email:
    date_of_birth: {type: date, label: Date of birth}
```

- `expected` can be left out. The tool then reads the expected values from columns in `data.csv` itself.
- `key` defaults to the first column both files share. Each key may appear once in the result set.
- `fields` defaults to every `extract` step whose name is a column in the result set. `compare: true` turns all of that on with no options.

Pages and exports rarely write a value the same way, so each field has a type that says how to clean both sides before they are compared. The type comes from the field's name unless you set it.

| Type | Picked for names like | Treated as the same |
| --- | --- | --- |
| `text` | anything else | Extra spaces are ignored. `status`, `type`, `city` and similar names also ignore case. |
| `date` | `date`, `dob`, `birth`, `*_on`, `*_at` | `1979-01-20`, `01/20/1979`, `20 Jan 1979` and `January 20, 1979 (aged 47 years)`. Set `day_first: true` for `20/01/1979`. |
| `phone` | `phone`, `mobile`, `cell`, `fax` | `416-555-0142`, `(416) 555-0142` and `+1 416 555 0142`. Extensions must match. |
| `email` | `email` | Case, and any text around the address, such as `(Verified)`. |
| `address` | `address`, `street`, `postal`, `zip` | Case, punctuation, and `Street`/`St`, `Avenue`/`Ave`, `Suite`/`Ste`, `North`/`N` and similar. |
| `number` | `amount`, `balance`, `total`, `price` | `$1,200.00` and `1200`. |

Each field also takes:

| Option | Meaning |
| --- | --- |
| `column` | The result set column, when it is named differently from the field. |
| `label` | The name the report shows. |
| `ignore_case` | `true` or `false`, to override the default for the type. |
| `remove` | Regular expressions removed from both sides first, for example `["\\(.*?\\)"]` to drop text in brackets. |
| `contains` | `true` passes when the captured value contains the expected one. |

Every value ends up with one of these results:

| Result | Meaning |
| --- | --- |
| Same | The two values are identical. |
| Same after cleanup | They match once both are cleaned for their type. The report shows what they both read as. |
| Different | They still differ. The report marks the characters that differ. |
| Not captured | The page showed nothing where a value was expected. |
| Not checked | The result set has no value for it, or the capture stopped before it got there. |

A record matches when none of its values is different or not captured.

## Reading the report

The report opens on one line that says how many records match, and what the rest need. The left side lists records by result (values differ, capture failed, no expected row) and fields by how many records differ in them. Click a field to see only the records where it differs.

Each record is one row with a square per field, so a column of red squares shows a field that is wrong everywhere and a single red square shows a one-off. Search finds any record name or value. Sort by most differences to put the worst records first. Pages hold 100 records by default.

Click a record to open its expected and captured values side by side, with the error if the capture failed and its screenshots. Use <kbd>j</kbd> and <kbd>k</kbd> to step through the records in the current view, <kbd>/</kbd> to search and <kbd>Esc</kbd> to close. The address bar keeps the view, so a copied link opens the same record. Download CSV saves the differences in the current view.

![A record's expected and captured values, with the differing characters marked](docs/report-detail.png)

## How sign-in works

Sign-in happens once. The cookies are saved to `auth/session.json` and reused until `session.max_age_hours` passes or the portal stops accepting them. Then the tool signs in again by itself.

With `login.mode: auto` (the default):

1. The tool opens `login.url` in a visible browser.
2. It types `SSO_EMAIL` from `.env` into any email field it finds and presses Enter. It does this on each page of the sign-in chain, so a portal that hands over to Microsoft, Okta or Google works without extra steps.
3. If your device already has an SSO session, the portal opens and the run starts.
4. If the identity provider asks for a password or MFA, or nothing happens within `sso_timeout`, the tool stops trying. The browser stays open and the terminal asks you to sign in. The run starts as soon as the portal shows its signed-in page.

The other modes:

| Mode | What it does |
| --- | --- |
| `sso` | Tries SSO only and fails if it cannot finish. Use it for unattended runs. |
| `manual` | Opens the login page and waits for you. |
| `none` | The portal needs no login. |

`login.logged_in_when` tells the tool that sign-in has finished. Give it a `selector` for something only the signed-in portal shows (a main menu, your avatar), a `url_contains`, or both.

Some SSO setups only work in your real browser, because the device itself proves who you are. Set `channel: msedge` or `channel: chrome` to use the installed Edge or Chrome.

If your portal needs a button click before the email field, set `login.sso_button`. For anything more unusual, write the sign-in as steps under `login.sso_steps`.

The session file holds live cookies. Treat it like a password. Portals that keep their login only in `sessionStorage` cannot be resumed from a saved session, and the tool says so.

## Writing steps

Each step is one action. Values can use `${NAME}`, which reads a CSV column first, then `.env`, then the environment. `${row}` is the row number and `${run_id}` the run's id.

```yaml
steps:
  - goto: /customers
  - fill: {placeholder: Search customers}
    value: "${customer_name}"
  - press: Enter
  - wait_for: {text: "${customer_name}"}
  - click: {role: link, name: "${customer_name}"}
  - extract: status
    selector: ".status-badge"
  - screenshot: customer-detail
    mask: [".ssn"]
```

Quote any value that contains `${...}` inside `{ }`, or YAML will not read it.

### Actions

| Action | Example | Notes |
| --- | --- | --- |
| `goto` | `goto: /orders` | Relative paths join `base_url`. |
| `click` | `click: "#save"` | |
| `fill` | `fill: "#q"` with `value:` | Replaces the field's text. |
| `type` | `type: "#q"` with `value:` | Types key by key, for fields that react to each key. `delay:` in ms. |
| `press` | `press: Enter` | Add `selector:` to press inside one field. |
| `select` | `select: "#country"` with `value:` | Matches the option's value or label. |
| `check`, `uncheck` | `check: "#agree"` | |
| `hover` | `hover: {text: Reports}` | Opens hover menus. |
| `scroll` | `scroll: bottom` | `top`, `bottom` or an element. |
| `wait_for` | `wait_for: ".results"` | `state:` visible (default), hidden, attached or detached. |
| `wait_for_url` | `wait_for_url: /orders/` | Waits until the URL contains the text. |
| `wait` | `wait: 2` | Seconds. Prefer `wait_for`. |
| `screenshot` | `screenshot: order-detail` | Full page by default. `full_page: false`, `selector:` for one element, `mask:` to black out elements. |
| `extract` | `extract: total` with `selector:` | Saves the element's text to `extracted.csv`. `attribute:` reads an attribute, `all: true` joins every match. |
| `if_visible` | `if_visible: "#cookie-banner"` with `then:` and `else:` | Runs `then` if the element shows within `timeout` (3 s by default), else `else`. |

### Options on any step

| Option | Meaning |
| --- | --- |
| `optional: true` | A failure is logged and the row carries on. |
| `timeout: 30` | Seconds for this step. The default is the top-level `timeout`. |
| `secret: true` | Shows `***` instead of the value in the log. |
| `settle: false` | After `click` or `press`, do not wait for the page to go quiet. |

### Pointing at elements

A string is any Playwright selector: CSS (`"#save"`, `".row >> nth=2"`), `"text=Save"` or XPath. A mapping finds elements the way a person sees them, which survives page redesigns better:

```yaml
click: {role: button, name: Save}
fill: {label: Email}
fill: {placeholder: Search}
click: {text: View details, exact: true}
click: {test_id: submit}
click: {css: ".result a", nth: 2}     # the third match
```

Without `nth`, the first match is used.

### Secrets and PII

- `.env` keys and CSV columns whose names contain `PASS`, `SECRET`, `TOKEN`, `API_KEY`, `OTP` or `PIN` are masked as `***` in the log, errors and extracted values. List other columns under `data.secret_columns`.
- Use `mask:` on a screenshot to black out account numbers, SINs and similar fields.
- `captures/` holds real portal screens. Keep it out of git and share it with care.

## Tests

`tests/test_web_capture.py` in the repo root covers the config checks, every comparison type and a 1,000-record report, and runs a full capture and comparison against a fake portal. The browser tests skip when Playwright is not installed.

```bash
.venv/bin/pytest ../../tests/test_web_capture.py
```
