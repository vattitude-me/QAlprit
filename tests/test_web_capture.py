"""Tests for tools/web-capture/web_capture.py.

The unit tests need only PyYAML. The end-to-end tests drive a small fake portal
with Playwright and are skipped when Playwright or its Chromium is missing.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "web-capture" / "web_capture.py"
if not TOOL.is_file():  # the sdist ships tests/ but not tools/
    pytest.skip("tools/web-capture is not in this checkout", allow_module_level=True)
spec = importlib.util.spec_from_file_location("web_capture", TOOL)
wc = importlib.util.module_from_spec(spec)
sys.modules["web_capture"] = wc
spec.loader.exec_module(wc)


# ---------------------------------------------------------------- unit tests

def test_load_env_file_handles_quotes_comments_and_export(tmp_path):
    env = tmp_path / ".env"
    env.write_text('# c\nexport A=1\nB="two words"\nC=\'x\'\n\nnot a line\n')
    assert wc.load_env_file(env) == {"A": "1", "B": "two words", "C": "x"}


def test_substitute_nested_and_unknown():
    out = wc.substitute({"a": ["${X}-1", {"b": "${Y}"}], "n": 3}, {"X": "x", "Y": 2})
    assert out == {"a": ["x-1", {"b": "2"}], "n": 3}
    with pytest.raises(wc.CaptureError, match=r"\$\{MISSING\} is not set"):
        wc.substitute("${MISSING}", {}, "CSV row 2")


def test_parse_row_selection():
    assert wc.parse_row_selection(None, 3) == [0, 1, 2]
    assert wc.parse_row_selection("1,3-4", 5) == [0, 2, 3]
    with pytest.raises(wc.CaptureError):
        wc.parse_row_selection("6", 5)


def test_validate_steps_catches_mistakes():
    wc.validate_steps([{"goto": "/"}, {"fill": "#q", "value": "x"}])
    with pytest.raises(wc.CaptureError, match="exactly one action"):
        wc.validate_steps([{"goto": "/", "click": "#a"}])
    with pytest.raises(wc.CaptureError, match="needs a `value`"):
        wc.validate_steps([{"fill": "#q"}])
    with pytest.raises(wc.CaptureError, match="unknown option"):
        wc.validate_steps([{"click": "#a", "valeu": "x"}])
    with pytest.raises(wc.CaptureError, match=r"then\[1\]"):
        wc.validate_steps([{"if_visible": "#a", "then": [{"bogus": 1}]}])


def test_mask_text_hides_secrets():
    assert wc.mask_text("pw is hunter22 ok", ["hunter22"]) == "pw is *** ok"


def _write_config(folder: Path, base_url: str, steps: str, login: str = "") -> Path:
    config = folder / "capture.yaml"
    config.write_text(
        f"""
base_url: {base_url}
headless: true
timeout: 5
login:
  mode: sso
  url: /login
  sso_timeout: 10
  logged_in_when:
    selector: "nav[aria-label='Main']"
{login}
data:
  csv: data.csv
  label: "${{customer_id}}"
steps:
{steps}
"""
    )
    return config


STEPS = """
  - goto: /customers
  - screenshot: list
  - fill: {placeholder: Search customers}
    value: "${customer_name}"
  - press: Enter
  - wait_for: {text: "${customer_name}"}
  - click: {role: link, name: "${customer_name}"}
  - extract: status
    selector: ".status-badge"
  - if_visible: {role: button, name: Dismiss}
    timeout: 1
    then:
      - click: {role: button, name: Dismiss}
  - screenshot: detail
    mask: [".ssn"]
  - click: {role: tab, name: Billing}
    optional: true
    timeout: 1
"""


def _workspace(tmp_path: Path, email: str, base_url: str = "http://127.0.0.1:1") -> Path:
    (tmp_path / ".env").write_text(f"SSO_EMAIL={email}\nPORTAL_PASSWORD=hunter22\n")
    (tmp_path / "data.csv").write_text(
        "customer_id,customer_name\nC-1,Ada Lovelace\nC-2,Grace Hopper\nC-3,Nobody Here\n"
    )
    return _write_config(tmp_path, base_url, STEPS)


def test_check_mode_reports_every_row(tmp_path, capsys):
    config = _workspace(tmp_path, "a@sso.test")
    assert wc.main(["--config", str(config), "--check"]) == 0
    out = capsys.readouterr().out
    assert "row 1: C-1" in out and "row 3: C-3" in out
    assert "SSO email: set" in out


def test_check_mode_fails_on_missing_column(tmp_path, capsys):
    config = _workspace(tmp_path, "a@sso.test")
    (tmp_path / "data.csv").write_text("customer_id\nC-1\n")
    assert wc.main(["--config", str(config), "--check"]) == 2
    assert "${customer_name} is not set" in capsys.readouterr().err


def test_config_needs_logged_in_rule(tmp_path, capsys):
    (tmp_path / "capture.yaml").write_text("base_url: http://x\nsteps:\n  - goto: /\n")
    assert wc.main(["--config", str(tmp_path / "capture.yaml"), "--check"]) == 2
    assert "logged_in_when" in capsys.readouterr().err


def test_shipped_sample_config_checks_out(monkeypatch, capsys):
    monkeypatch.setenv("PORTAL_URL", "http://localhost:8000")
    monkeypatch.setenv("SSO_EMAIL", "qa@example.com")
    samples = TOOL.parent / "samples"
    assert wc.main(["--config", str(samples / "capture.yaml"), "--env", str(samples / ".env.example"), "--check"]) == 0
    out = capsys.readouterr().out
    assert "row 3: P-1003" in out
    assert "row 40: P-1040 (10 steps, no row in expected.csv)" in out
    assert (samples / "sample-run" / "index.html").is_file()


def test_shipped_sample_run_is_clean_and_current():
    run = TOOL.parent / "samples" / "sample-run"
    manifest = json.loads((run / "manifest.json").read_text())
    text = (run / "manifest.json").read_text() + (run / "capture.log").read_text()
    for leak in ("/Users/", "/home/", "/private/", "C:\\"):
        assert leak not in text
    assert manifest["config"] == "./capture.yaml"
    assert len(manifest["rows"]) == 48
    for row in manifest["rows"]:
        for shot in row["screenshots"]:
            assert (run / row["label"] / shot["file"]).is_file()
    page = (run / "index.html").read_text()
    assert page == wc.render_report(manifest), "rebuild with --report samples/sample-run"


# ------------------------------------------------------------ comparison

@pytest.mark.parametrize("text, day_first, want", [
    ("1985-03-04", False, "1985-03-04"),
    ("March 4, 1985 (aged 41 years)", False, "1985-03-04"),
    ("4 Mar 1985", False, "1985-03-04"),
    ("03/04/1985", False, "1985-03-04"),
    ("03/04/1985", True, "1985-04-03"),
    ("25/12/1990", False, "1990-12-25"),
    ("not a date", False, None),
    ("1985-02-30", False, None),
])
def test_parse_date(text, day_first, want):
    assert wc.parse_date(text, day_first) == want


def test_infer_type_from_column_name():
    assert wc.infer_type("email_address") == "email"
    assert wc.infer_type("mobile") == "phone"
    assert wc.infer_type("date_of_birth") == "date"
    assert wc.infer_type("mailing_address") == "address"
    assert wc.infer_type("balance") == "number"
    assert wc.infer_type("first_name") == "text"


@pytest.mark.parametrize("name, spec, expected, captured, result", [
    ("first_name", None, "Ada", "Ada", "match"),
    ("first_name", None, "Ada", " Ada  ", "match"),
    ("first_name", None, "Ada", "ada", "mismatch"),
    ("status", None, "active", "Active", "cleaned"),
    ("email", None, "ADA@EXAMPLE.COM", "ada@example.com (Verified)", "cleaned"),
    ("phone", None, "416-555-0142", "+1 (416) 555 0142", "cleaned"),
    ("phone", None, "416-555-0142 x12", "4165550142 ext. 12", "cleaned"),
    ("phone", None, "416-555-0142", "416-555-0143", "mismatch"),
    ("dob", None, "01/20/1979", "January 20, 1979 (aged 47 years)", "cleaned"),
    ("address", None, "12 King St., Unit 4, Toronto, ON", "12 King Street Unit 4 Toronto ON", "cleaned"),
    ("address", None, "12 King St", "14 King Street", "mismatch"),
    ("balance", None, "1200", "$1,200.00", "cleaned"),
    ("notes", {"contains": True}, "VIP", "Customer is VIP since 2020", "cleaned"),
    ("notes", {"remove": [r"\(.*?\)"]}, "Gold", "Gold (since 2020)", "cleaned"),
    ("first_name", None, "Ada", "", "missing"),
    ("first_name", None, "", "Ada", "unchecked"),
])
def test_field_rule_checks(name, spec, expected, captured, result):
    assert wc.FieldRule(name, spec, "test").check(expected, captured)[0] == result


def test_field_rule_rejects_bad_options():
    with pytest.raises(wc.CaptureError, match="unknown option"):
        wc.FieldRule("x", {"tpye": "date"}, "compare.fields.x")
    with pytest.raises(wc.CaptureError, match="type must be one of"):
        wc.FieldRule("x", "colour", "compare.fields.x")
    with pytest.raises(wc.CaptureError, match="not a valid pattern"):
        wc.FieldRule("x", {"remove": ["("]}, "compare.fields.x")


COMPARE_STEPS = """
  - goto: /customers/${customer_id}
  - extract: status
    selector: ".status-badge"
"""


def _compare_workspace(tmp_path: Path, base_url: str, compare: str, expected: str) -> Path:
    (tmp_path / ".env").write_text("SSO_EMAIL=qa@sso.test\n")
    (tmp_path / "data.csv").write_text("customer_id\nC-1\nC-2\nC-3\n")
    (tmp_path / "expected.csv").write_text(expected)
    config = _write_config(tmp_path, base_url, COMPARE_STEPS)
    config.write_text(config.read_text() + compare)
    return config


def test_check_mode_describes_comparison(tmp_path, capsys):
    config = _compare_workspace(tmp_path, "http://127.0.0.1:1", "compare:\n  expected: expected.csv\n",
                                "customer_id,status\nC-1,active\nC-2,Active\n")
    assert wc.main(["--config", str(config), "--check"]) == 0
    out = capsys.readouterr().out
    assert "row 3: C-3 (2 steps, no row in expected.csv) ok" in out
    assert "1 row has no expected values" in out


@pytest.mark.parametrize("compare, expected, message", [
    ("compare:\n  expected: expected.csv\n", "customer_id,status\nC-1,a\nC-1,b\n", "appears twice"),
    ("compare:\n  expected: expected.csv\n  fields: [tier]\n", "customer_id,tier\nC-1,a\n", "no `extract: tier`"),
    ("compare:\n  expected: expected.csv\n  key: account\n", "customer_id,status\nC-1,a\n", "'account' is not in"),
    ("compare:\n  expected: expected.csv\n", "id,state\n1,a\n", "share no column"),
    ("compare:\n  expected: expected.csv\n  colums: x\n", "customer_id,status\nC-1,a\n", "unknown option"),
])
def test_comparison_config_errors(tmp_path, capsys, compare, expected, message):
    config = _compare_workspace(tmp_path, "http://127.0.0.1:1", compare, expected)
    assert wc.main(["--config", str(config), "--check"]) == 2
    assert message in capsys.readouterr().err


def _manifest(rows: int) -> dict:
    fields = [{"name": f"f{i}", "label": f"Field {i}", "type": "text", "column": f"f{i}"} for i in range(8)]
    results = ["match", "cleaned", "mismatch", "missing"]
    return {
        "run_id": "20260101-000000", "config": "./capture.yaml", "base_url": "https://portal.example.com/",
        "started": "2026-01-01T00:00:00", "finished": "2026-01-01T01:00:00", "passed": rows, "failed": 0,
        "comparison": {"expected": "expected.csv", "key": "id", "fields": fields, "unused": 0},
        "rows": [{
            "row": n, "label": f"R-{n}</script>", "status": "passed", "error": "", "outcome": "mismatch",
            "screenshots": [{"name": "page", "file": "01_page.png", "url": "https://x/", "title": "x"}],
            "extracted": {f["name"]: f"value {n}" for f in fields},
            "checks": [{"field": f["name"], "result": results[(n + i) % 4], "expected": f"e{n}",
                        "captured": f"c{n}", "expected_as": "", "captured_as": ""}
                       for i, f in enumerate(fields)],
        } for n in range(1, rows + 1)],
    }


def test_report_holds_a_thousand_records_in_one_page():
    page = wc.render_report(_manifest(1000))
    assert "__REPORT_DATA__" not in page and "__TITLE__" not in page
    assert page.count("</script>") == 2  # the data cannot close its own script tag
    data = json.loads(page.split('id="report-data">', 1)[1].split("</script>", 1)[0])
    assert len(data["rows"]) == 1000 and data["compare"] is True
    assert data["rows"][0]["shots"][0]["file"] == "R-1</script>/01_page.png"
    assert len(page) < 2_000_000


def test_exit_code_and_summary():
    manifest = _manifest(4)
    summary = wc.comparison_summary(manifest)
    assert summary["results"]["mismatch"] == 8 and summary["outcomes"]["mismatch"] == 4
    assert wc.exit_code(manifest) == 1
    for row in manifest["rows"]:
        row["outcome"] = "match"
    assert wc.exit_code(manifest) == 0
    manifest["failed"] = 1
    assert wc.exit_code(manifest) == 1


# ---------------------------------------------------------- fake portal e2e

CUSTOMERS = {
    "C-1": ("Ada Lovelace", "Active"),
    "C-2": ("Grace Hopper", "Suspended"),
    "C-3": ("Alan Turing", "Active"),
}


def _page(body: str) -> bytes:
    return f"<!doctype html><html><head><title>Portal</title></head><body>{body}</body></html>".encode()


class PortalHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, body: bytes, status: int = 200, headers: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", "text/html")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _redirect(self, location: str, cookie: str | None = None):
        headers = {"Location": location}
        if cookie:
            headers["Set-Cookie"] = cookie
        self._send(b"", 302, headers)

    def do_GET(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        signed_in = "session=ok" in (self.headers.get("Cookie") or "")
        if url.path == "/login":
            # The portal asks for an email, then hands over to the "IdP".
            return self._send(_page(
                '<form action="/idp"><input type="email" name="email"><button>Next</button></form>'
            ))
        if url.path == "/idp":
            email = query.get("email", [""])[0]
            if email.endswith("@blocked.test"):
                return self._send(_page('<input type="password" name="pw">'))
            if email:
                return self._redirect("/customers", "session=ok; Path=/")
            return self._send(_page(
                '<form action="/idp"><input name="loginfmt"><button>Next</button></form>'
            ))
        if not signed_in:
            return self._redirect("/login")
        nav = '<nav aria-label="Main">Home</nav>'
        if url.path == "/customers":
            q = query.get("q", [""])[0].lower()
            items = "".join(
                f'<li><a href="/customers/{cid}">{name}</a></li>'
                for cid, (name, _) in CUSTOMERS.items() if q in name.lower()
            )
            return self._send(_page(
                f'{nav}<form><input name="q" placeholder="Search customers"></form><ul>{items}</ul>'
            ))
        if url.path.startswith("/customers/"):
            name, status = CUSTOMERS[url.path.rsplit("/", 1)[1]]
            return self._send(_page(
                f'{nav}<h1>{name}</h1><span class="status-badge">{status}</span>'
                f'<p class="ssn">123-45-6789</p><button onclick="this.remove()">Dismiss</button>'
            ))
        self._send(_page("not found"), 404)


@pytest.fixture()
def portal():
    pytest.importorskip("playwright.sync_api")
    server = ThreadingHTTPServer(("127.0.0.1", 0), PortalHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def _needs_chromium():
    from playwright.sync_api import sync_playwright

    try:
        with sync_playwright() as pw:
            pw.chromium.launch(headless=True).close()
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"Chromium for Playwright is not installed: {exc}")


def test_sso_capture_runs_every_row_and_reuses_session(tmp_path, portal, capsys):
    _needs_chromium()
    config = _workspace(tmp_path, "qa@sso.test", portal)

    assert wc.main(["--config", str(config)]) == 1  # row 3 finds no match
    out = capsys.readouterr().out
    assert "Entered the SSO email" in out
    assert (tmp_path / "auth" / "session.json").is_file()

    run_dir = next((tmp_path / "captures").iterdir())
    manifest = json.loads((run_dir / "manifest.json").read_text())
    rows = {row["label"]: row for row in manifest["rows"]}
    assert rows["C-1"]["status"] == "passed"
    assert rows["C-1"]["extracted"] == {"status": "Active"}
    assert rows["C-2"]["extracted"] == {"status": "Suspended"}
    assert [s["file"] for s in rows["C-1"]["screenshots"]] == ["01_list.png", "02_detail.png"]
    assert rows["C-3"]["status"] == "failed"
    assert rows["C-3"]["screenshots"][-1]["name"] == "FAIL"
    assert (run_dir / "C-1" / "02_detail.png").is_file()
    assert "Suspended" in (run_dir / "extracted.csv").read_text()
    assert "Suspended" in (run_dir / "index.html").read_text()

    # Second run reuses the saved session instead of signing in.
    assert wc.main(["--config", str(config), "--rows", "1"]) == 0
    assert "Signing in" not in capsys.readouterr().out


def test_capture_compares_with_result_set_and_rebuilds(tmp_path, portal, capsys):
    _needs_chromium()
    config = _compare_workspace(
        tmp_path, portal,
        "compare:\n  expected: expected.csv\n  key: customer_id\n",
        # C-1 differs only in case, C-2 really differs, C-3 has no expected row.
        "customer_id,status\nC-1,active\nC-2,Active\n",
    )
    assert wc.main(["--config", str(config)]) == 1
    out = capsys.readouterr().out
    assert "differs from the result set: status" in out
    assert "1 of 3 records match" in out

    run_dir = next((tmp_path / "captures").iterdir())
    rows = {r["label"]: r for r in json.loads((run_dir / "manifest.json").read_text())["rows"]}
    assert rows["C-1"]["outcome"] == "match" and rows["C-1"]["checks"][0]["result"] == "cleaned"
    assert rows["C-2"]["outcome"] == "mismatch" and rows["C-2"]["checks"][0]["captured"] == "Suspended"
    assert rows["C-3"]["outcome"] == "no_result"
    assert "C-2,mismatch,status,mismatch,Active,Suspended" in (run_dir / "comparison.csv").read_text()

    # Fix the result set and rebuild the report without opening the portal again.
    (tmp_path / "expected.csv").write_text("customer_id,status\nC-1,active\nC-2,suspended\nC-3,Active\n")
    assert wc.main(["--config", str(config), "--report"]) == 0
    assert "3 of 3 records match" in capsys.readouterr().out
    rows = {r["label"]: r for r in json.loads((run_dir / "manifest.json").read_text())["rows"]}
    assert rows["C-2"]["outcome"] == "match" and rows["C-3"]["outcome"] == "match"


def test_sso_mode_stops_when_idp_wants_a_password(tmp_path, portal, capsys):
    _needs_chromium()
    config = _workspace(tmp_path, "qa@blocked.test", portal)
    assert wc.main(["--config", str(config), "--rows", "1"]) == 2
    captured = capsys.readouterr()
    assert "asks for a password" in captured.out
    assert "--login manual" in captured.err
    assert not (tmp_path / "auth" / "session.json").exists()
