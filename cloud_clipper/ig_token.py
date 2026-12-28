"""Instagram long-lived token health + refresh.

Token values are never logged or returned in messages. Expiry tracking uses a
non-secret state file (data/ig_token_state.json) recording when the token was
last refreshed and when it expires, because the Instagram Login API does not
expose expiry via /me without app credentials.
"""

from __future__ import annotations

import json
import logging
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import requests

logger = logging.getLogger(__name__)

REFRESH_THRESHOLD_DAYS = 14
# If expiry is unknown, refresh at most weekly so the token never ages out.
UNKNOWN_EXPIRY_REFRESH_AFTER_DAYS = 7


def load_token_state(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def save_token_state(path: str | Path, *, refreshed_at: datetime, expires_at: datetime) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "refreshed_at": refreshed_at.astimezone(timezone.utc).isoformat(),
        "expires_at": expires_at.astimezone(timezone.utc).isoformat(),
    }
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(p)


def _parse_dt(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def days_until_expiry(state: dict[str, Any], now: datetime | None = None) -> float | None:
    expires = _parse_dt(state.get("expires_at"))
    if expires is None:
        return None
    return (expires - (now or datetime.now(timezone.utc))).total_seconds() / 86400


def should_refresh(
    state: dict[str, Any],
    now: datetime | None = None,
    *,
    threshold_days: int = REFRESH_THRESHOLD_DAYS,
) -> tuple[bool, str]:
    now = now or datetime.now(timezone.utc)
    remaining = days_until_expiry(state, now)
    if remaining is not None:
        if remaining < threshold_days:
            return True, f"token expires in {remaining:.1f} days (< {threshold_days})"
        return False, f"token valid for {remaining:.1f} more days"
    refreshed = _parse_dt(state.get("refreshed_at"))
    if refreshed is None:
        return True, "token expiry unknown and no refresh recorded"
    age_days = (now - refreshed).total_seconds() / 86400
    if age_days >= UNKNOWN_EXPIRY_REFRESH_AFTER_DAYS:
        return True, f"token expiry unknown; last refresh {age_days:.1f} days ago"
    return False, f"token expiry unknown; refreshed {age_days:.1f} days ago"


def check_token_valid(
    access_token: str,
    *,
    graph_version: str = "v21.0",
    get: Callable[..., Any] = requests.get,
) -> tuple[bool, str]:
    """Validate via /me. Returns (ok, safe message) — never includes the token."""
    if not access_token.strip():
        return False, "IG_ACCESS_TOKEN is not configured"
    try:
        resp = get(
            f"https://graph.instagram.com/{graph_version}/me",
            params={"fields": "id,username", "access_token": access_token},
            timeout=20,
        )
    except Exception as exc:  # noqa: BLE001
        return False, f"IG /me request failed ({type(exc).__name__})"
    if resp.status_code != 200:
        return False, f"IG /me returned HTTP {resp.status_code} (token invalid or expired)"
    username = ""
    try:
        username = str(resp.json().get("username", ""))
    except Exception:  # noqa: BLE001
        pass
    return True, f"IG token valid for @{username}" if username else "IG token valid"


def refresh_long_lived_token(
    access_token: str,
    *,
    get: Callable[..., Any] = requests.get,
) -> tuple[str, int]:
    """Exchange for a fresh long-lived token. Returns (new_token, expires_in_seconds).

    Caller must treat the returned token as a secret: store it, never log it.
    """
    resp = get(
        "https://graph.instagram.com/refresh_access_token",
        params={"grant_type": "ig_refresh_token", "access_token": access_token},
        timeout=20,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"IG token refresh failed with HTTP {resp.status_code}")
    payload = resp.json()
    new_token = str(payload.get("access_token", ""))
    expires_in = int(payload.get("expires_in", 0))
    if not new_token or expires_in <= 0:
        raise RuntimeError("IG token refresh returned an incomplete payload")
    return new_token, expires_in


def update_github_secret(
    name: str,
    value: str,
    *,
    repo: str,
    runner: Callable[..., Any] = subprocess.run,
) -> None:
    """Update a repo secret via gh CLI, passing the value on stdin only."""
    if not repo.strip():
        raise RuntimeError("GITHUB_REPOSITORY is not set; cannot update secret")
    result = runner(
        ["gh", "secret", "set", name, "--repo", repo],
        input=value,
        text=True,
        capture_output=True,
        timeout=60,
    )
    if result.returncode != 0:
        # stderr from gh does not contain the secret value (it was on stdin).
        raise RuntimeError(
            f"gh secret set {name} failed (exit {result.returncode}): "
            f"{(result.stderr or '').strip()[:200]}"
        )
    logger.info("Updated GitHub secret %s", name)


def refresh_if_needed(
    *,
    access_token: str,
    state_path: str | Path,
    repo: str,
    has_secret_write_token: bool,
    now: datetime | None = None,
    get: Callable[..., Any] = requests.get,
    runner: Callable[..., Any] = subprocess.run,
) -> tuple[int, str]:
    """Refresh + persist secret when due. Returns (exit_code, safe message).

    Exit codes: 0 = fine (refreshed or not due), 2 = refresh due but cannot
    persist the new secret (alert loudly), 1 = refresh attempted and failed.
    """
    now = now or datetime.now(timezone.utc)
    state = load_token_state(state_path)
    due, reason = should_refresh(state, now)
    if not due:
        return 0, f"No refresh needed: {reason}"
    if not access_token.strip():
        return 2, "IG token refresh due but IG_ACCESS_TOKEN is not configured"
    if not has_secret_write_token:
        return 2, (
            f"IG token refresh due ({reason}) but no secret-write token "
            "(REPO_SECRETS_TOKEN) is available; refresh manually before expiry"
        )
    try:
        new_token, expires_in = refresh_long_lived_token(access_token, get=get)
        update_github_secret("IG_ACCESS_TOKEN", new_token, repo=repo, runner=runner)
    except Exception as exc:  # noqa: BLE001
        return 1, f"IG token refresh failed: {exc}"
    expires_at = now + timedelta(seconds=expires_in)
    save_token_state(state_path, refreshed_at=now, expires_at=expires_at)
    return 0, f"IG token refreshed ({reason}); new expiry {expires_at.date().isoformat()}"
