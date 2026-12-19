"""Tests for Content Rewards authentication manager."""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from cloud_clipper.cr_auth import (
    ContentRewardsAuthManager,
    SessionData,
    SessionValidationError,
    AuthenticationBlockedError,
)


def test_init_defaults(tmp_path):
    state_file = tmp_path / "state.json"
    manager = ContentRewardsAuthManager(
        state_path=str(state_file),
        email="test@example.com",
        password="password123",
        cookie_secret="session=abc123xyz",
    )
    assert manager.email == "test@example.com"
    assert manager.password == "password123"
    assert manager.cookie_secret == "session=abc123xyz"
    assert manager.state_path == state_file


def test_parse_cookie_string():
    manager = ContentRewardsAuthManager()
    cookie_str = "session=123; user=test; secure_flag=true"
    cookies = manager._parse_cookie_string(cookie_str)

    assert len(cookies) == 3
    assert cookies[0]["name"] == "session"
    assert cookies[0]["value"] == "123"
    assert cookies[1]["name"] == "user"
    assert cookies[1]["value"] == "test"
    assert cookies[2]["name"] == "secure_flag"
    assert cookies[2]["value"] == "true"


def test_build_headers_from_cookies():
    manager = ContentRewardsAuthManager()
    cookies = [
        {"name": "session", "value": "123"},
        {"name": "user", "value": "test"},
    ]
    headers = manager._build_headers_from_cookies(cookies)
    assert headers == {"Cookie": "session=123; user=test"}


def test_session_from_cookie_secret():
    manager = ContentRewardsAuthManager(cookie_secret="session=secret123")
    session = manager._session_from_cookie_secret()

    assert session is not None
    assert session.headers == {"Cookie": "session=secret123"}
    assert len(session.cookies) == 1
    assert session.cookies[0]["name"] == "session"
    assert session.cookies[0]["value"] == "secret123"


@pytest.mark.asyncio
async def test_try_load_saved_state(tmp_path):
    state_file = tmp_path / "state.json"
    saved_state = {
        "cookies": [{"name": "session", "value": "saved123", "domain": ".contentrewards.com", "path": "/"}]
    }
    state_file.write_text(json.dumps(saved_state))

    manager = ContentRewardsAuthManager(state_path=str(state_file))
    session = await manager._try_load_saved_state()

    assert session is not None
    assert session.headers == {"Cookie": "session=saved123"}
    assert session.storage_state == saved_state
