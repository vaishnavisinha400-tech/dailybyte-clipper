"""Tests for CR session keep-alive/rotation/secret-sync (cloud_clipper.cr_session)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cloud_clipper.cr_session import (  # noqa: E402
    build_storage_state,
    cookie_header_from_state_cookies,
    merge_into_storage_state,
    merge_rotated_cookies,
    parse_cookie_header,
    persist_rotated_session,
    probe_and_rotate,
    write_secrets_via_gh,
)


class FakeResp:
    def __init__(self, status_code=200, content_type="application/json", set_cookie=None):
        self.status_code = status_code
        self.headers = {"content-type": content_type}
        if set_cookie:
            self.headers["Set-Cookie"] = set_cookie
        self.raw = None


def test_parse_and_rebuild_cookie_header():
    assert parse_cookie_header("a=1; b=two=2; junk; c=") == {"a": "1", "b": "two=2", "c": ""}
    state = build_storage_state("a=1; b=2")
    assert cookie_header_from_state_cookies(state["cookies"]) == "a=1; b=2"


def test_merge_rotated_cookies_changes_and_deletes():
    header, changed = merge_rotated_cookies(
        "sess=old; keep=1; gone=1",
        ["sess=new; Path=/; HttpOnly", "gone=; Path=/; Max-Age=0", "fresh=3; Path=/"],
    )
    assert parse_cookie_header(header) == {"sess": "new", "keep": "1", "fresh": "3"}
    assert set(changed) == {"sess", "gone", "fresh"}


def test_merge_no_change_when_same_value():
    header, changed = merge_rotated_cookies("sess=abc", ["sess=abc; Path=/"])
    assert header == "sess=abc"
    assert changed == []


def test_merge_into_storage_state_preserves_metadata():
    state = {
        "cookies": [
            {"name": "sess", "value": "old", "domain": ".contentrewards.com",
             "path": "/", "expires": 123},
            {"name": "dead", "value": "x", "domain": ".contentrewards.com", "path": "/"},
        ],
        "origins": [{"origin": "https://contentrewards.com", "localStorage": []}],
    }
    merged = merge_into_storage_state(state, "sess=new; extra=1")
    by_name = {c["name"]: c for c in merged["cookies"]}
    assert by_name["sess"]["value"] == "new"
    assert by_name["sess"]["expires"] == 123
    assert "dead" not in by_name
    assert by_name["extra"]["value"] == "1"
    assert merged["origins"] == state["origins"]


def test_write_secrets_raw_via_stdin_no_base64():
    calls = []

    def fake_run(cmd, input=None, capture_output=None, text=None):
        calls.append((cmd, input))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    result = write_secrets_via_gh(
        cookie_header="sess=abc; x=1",
        storage_state={"cookies": [], "origins": []},
        repo="o/r",
        runner=fake_run,
    )
    assert result.ok
    assert result.synced == ["CONTENT_REWARDS_COOKIE", "CONTENT_REWARDS_STATE_JSON"]
    # Raw values on stdin, no --body, no base64.
    assert calls[0][0] == ["gh", "secret", "set", "CONTENT_REWARDS_COOKIE", "--repo", "o/r"]
    assert calls[0][1] == "sess=abc; x=1"
    assert json.loads(calls[1][1]) == {"cookies": [], "origins": []}
    assert "abc" not in result.message


def test_write_secrets_failure_reported_without_values():
    def fake_run(cmd, input=None, capture_output=None, text=None):
        return subprocess.CompletedProcess(cmd, 1, "", "HTTP 403")

    result = write_secrets_via_gh(
        cookie_header="sess=secretvalue", storage_state=None, runner=fake_run
    )
    assert not result.ok
    assert "403" in result.message
    assert "secretvalue" not in result.message


def test_probe_valid_no_rotation():
    result = probe_and_rotate(
        cookie_header="sess=abc", get=lambda url, headers: FakeResp(200)
    )
    assert result.severity == "ok"
    assert result.rotated_cookie_header == ""


def test_probe_valid_with_rotation():
    result = probe_and_rotate(
        cookie_header="sess=old; keep=1",
        get=lambda url, headers: FakeResp(
            200, set_cookie="sess=new; Path=/; HttpOnly; Secure"
        ),
    )
    assert result.severity == "ok"
    assert result.rotated_names == ["sess"]
    assert parse_cookie_header(result.rotated_cookie_header) == {
        "sess": "new",
        "keep": "1",
    }
    assert result.storage_state is not None
    assert "new" not in result.message  # values never in messages


def test_probe_expired_login_html_is_critical():
    result = probe_and_rotate(
        cookie_header="sess=abc",
        get=lambda url, headers: FakeResp(200, content_type="text/html"),
    )
    assert result.severity == "critical"
    assert "refresh_cr_session" in result.message


def test_probe_401_is_critical_and_404_is_warn():
    r401 = probe_and_rotate(
        cookie_header="sess=abc", get=lambda url, headers: FakeResp(401)
    )
    assert r401.severity == "critical"
    r404 = probe_and_rotate(
        cookie_header="sess=abc", get=lambda url, headers: FakeResp(404)
    )
    assert r404.severity == "warn"


def test_probe_network_error_is_warn_not_crash():
    def boom(url, headers):
        raise ConnectionError("down")

    result = probe_and_rotate(cookie_header="sess=abc", get=boom)
    assert result.severity == "warn"


def test_probe_missing_cookie_is_critical():
    assert probe_and_rotate(cookie_header="").severity == "critical"


def _rotated_result():
    return probe_and_rotate(
        cookie_header="sess=old",
        get=lambda url, headers: FakeResp(200, set_cookie="sess=new; Path=/"),
    )


def test_persist_rotated_without_token_warns(tmp_path):
    severity, message = persist_rotated_session(
        _rotated_result(),
        state_path=tmp_path / "state.json",
        has_secret_write_token=False,
    )
    assert severity == "warn"
    assert "REPO_SECRETS_TOKEN" in message
    saved = json.loads((tmp_path / "state.json").read_text())
    assert saved["cookies"][0]["value"] == "new"


def test_persist_rotated_with_token_syncs(tmp_path):
    calls = []

    def fake_run(cmd, input=None, capture_output=None, text=None):
        calls.append(cmd[3])
        return subprocess.CompletedProcess(cmd, 0, "", "")

    severity, message = persist_rotated_session(
        _rotated_result(),
        state_path=tmp_path / "state.json",
        has_secret_write_token=True,
        runner=fake_run,
    )
    assert severity == "ok"
    assert calls == ["CONTENT_REWARDS_COOKIE", "CONTENT_REWARDS_STATE_JSON"]
    assert "new" not in message


def test_persist_no_rotation_passthrough(tmp_path):
    result = probe_and_rotate(
        cookie_header="sess=abc", get=lambda url, headers: FakeResp(200)
    )
    severity, _ = persist_rotated_session(
        result, state_path=tmp_path / "s.json", has_secret_write_token=True
    )
    assert severity == "ok"
    assert not (tmp_path / "s.json").exists()
