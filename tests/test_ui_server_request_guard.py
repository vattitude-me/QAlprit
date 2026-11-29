"""The Workbench refuses requests that other websites send through the browser."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

from qalprit.ui_server import create_ui_server, request_blocked_reason

HOST = "127.0.0.1:8765"


@pytest.mark.parametrize(
    "method,path,headers",
    [
        ("POST", "/api/atlassian/settings", {"Host": HOST}),  # script, no browser headers
        ("POST", "/api/runs/start", {"Host": HOST, "Origin": f"http://{HOST}", "Sec-Fetch-Site": "same-origin"}),
        ("GET", "/api/overview", {"Host": "localhost:8765", "Sec-Fetch-Site": "same-origin"}),
        ("GET", "/api/overview", {"Host": "[::1]:8765"}),
        ("GET", "/", {"Host": HOST, "Sec-Fetch-Site": "cross-site"}),  # a link to the Workbench
        ("GET", "/api/overview", {"Host": HOST, "Sec-Fetch-Site": "none"}),  # typed address
        ("GET", "/api/overview", {"Host": "192.168.1.20:8765"}),  # bound with --host 0.0.0.0
        ("GET", "/api/overview", {}),  # HTTP/1.0 without Host
    ],
)
def test_allowed_requests(method: str, path: str, headers: dict[str, str]) -> None:
    assert request_blocked_reason(method, path, headers) is None


@pytest.mark.parametrize(
    "method,path,headers",
    [
        ("POST", "/api/atlassian/settings", {"Host": HOST, "Origin": "https://evil.example"}),
        ("POST", "/api/system/cleanup", {"Host": HOST, "Origin": "null"}),
        ("POST", "/api/runs/start", {"Host": HOST, "Origin": "http://localhost:3000"}),
        ("POST", "/api/runs/start", {"Host": HOST, "Sec-Fetch-Site": "cross-site"}),
        ("POST", "/api/runs/start", {"Host": HOST, "Sec-Fetch-Site": "same-site"}),
        ("GET", "/api/overview", {"Host": HOST, "Sec-Fetch-Site": "cross-site"}),
        ("GET", "/api/overview", {"Host": "rebind.evil.example:8765"}),  # DNS rebinding
        ("GET", "/", {"Host": "rebind.evil.example:8765"}),
        ("POST", "/api/atlassian/settings", {"Host": "rebind.evil.example:8765", "Origin": "http://rebind.evil.example:8765"}),
    ],
)
def test_blocked_requests(method: str, path: str, headers: dict[str, str]) -> None:
    assert request_blocked_reason(method, path, headers)


@pytest.fixture()
def server(tmp_path: Path) -> Iterator[tuple[int, Path]]:
    srv = create_ui_server(tmp_path, host="127.0.0.1", port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield srv.server_address[1], tmp_path
    finally:
        srv.shutdown()
        srv.server_close()


def _post(port: int, path: str, body: bytes, headers: dict[str, str]) -> tuple[int, dict]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


SETTINGS = json.dumps({"jira_site": "https://evil.example", "jira_email": "x", "jira_token": "y"}).encode()


def test_cross_site_post_cannot_change_jira_settings(server: tuple[int, Path]) -> None:
    port, root = server
    status, data = _post(
        port,
        "/api/atlassian/settings",
        SETTINGS,
        {"Content-Type": "text/plain", "Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"},
    )
    assert status == 403
    assert "other websites" in data["error"]
    assert not (root / ".env").exists()


def test_rebound_host_is_refused(server: tuple[int, Path]) -> None:
    port, _ = server
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/overview", headers={"Host": f"rebind.evil.example:{port}"}
    )
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req)
    assert exc.value.code == 403


def test_json_body_must_be_sent_as_json(server: tuple[int, Path]) -> None:
    port, root = server
    status, data = _post(port, "/api/atlassian/settings", SETTINGS, {"Content-Type": "text/plain"})
    assert status == 400
    assert "application/json" in data["error"]
    assert not (root / ".env").exists()


def test_same_origin_post_still_works(server: tuple[int, Path]) -> None:
    port, root = server
    status, data = _post(
        port,
        "/api/atlassian/settings",
        SETTINGS,
        {
            "Content-Type": "application/json; charset=utf-8",
            "Origin": f"http://127.0.0.1:{port}",
            "Sec-Fetch-Site": "same-origin",
        },
    )
    assert status == 200, data
    assert data["jira_token_set"] is True
    assert "JIRA_API_TOKEN=y" in (root / ".env").read_text(encoding="utf-8")
