"""Content Rewards session keep-alive, cookie rotation, and secret sync.

Pure logic with injectable dependencies so it is unit-testable with mocks.
Never logs cookie values — only cookie names and counts.

Flow (daily health check, 16:30 IST, before posting slots):
1. Probe the session with the stored cookie (keeps sliding-expiry sessions
   alive simply by being used every day).
2. If the response rotates cookies (Set-Cookie), merge them into the stored
   cookie header + Playwright storage state.
3. Write the refreshed values back to the CONTENT_REWARDS_COOKIE and
   CONTENT_REWARDS_STATE_JSON GitHub secrets via the gh CLI (raw values on
   stdin) when a secret-write token is present; warn instead of crashing
   when it is absent.
4. If the session is invalid (login HTML / 401 / 403), report critical so
   the existing Discord alert fires before the 18:00/22:00 posting slots.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any, Callable

DEFAULT_REPO = "vaishnavisinha400-tech/dailybyte-clipper"
COOKIE_SECRET = "CONTENT_REWARDS_COOKIE"
STATE_SECRET = "CONTENT_REWARDS_STATE_JSON"


# ---------------------------------------------------------------------------
# Cookie header helpers
# ---------------------------------------------------------------------------

def parse_cookie_header(header: str) -> dict[str, str]:
    """Parse a Cookie header string into an ordered name->value dict."""
    cookies: dict[str, str] = {}
    for part in (header or "").split(";"):
        part = part.strip()
        if "=" not in part:
            continue
        name, value = part.split("=", 1)
        name = name.strip()
        if name:
            cookies[name] = value.strip()
    return cookies


def cookie_header_from_dict(cookies: dict[str, str]) -> str:
    return "; ".join(f"{name}={value}" for name, value in cookies.items() if value)


def cookie_header_from_state_cookies(cookies: list[dict[str, Any]]) -> str:
    """Build a Cookie header from Playwright storage-state cookie dicts."""
    parts = [
        f"{c['name']}={c['value']}"
        for c in cookies or []
        if c.get("name") and c.get("value")
    ]
    return "; ".join(parts)


def extract_set_cookie_pairs(set_cookie_headers: list[str]) -> dict[str, str]:
    """Extract name->value pairs from raw Set-Cookie header strings.

    Empty values (cookie deletion) are kept as "" so callers can drop them.
    """
    pairs: dict[str, str] = {}
    for header in set_cookie_headers or []:
        jar = SimpleCookie()
        try:
            jar.load(header)
        except Exception:  # noqa: BLE001 - malformed header, skip it
            continue
        for name, morsel in jar.items():
            pairs[name] = morsel.value
    return pairs


def merge_rotated_cookies(
    existing_header: str, set_cookie_headers: list[str]
) -> tuple[str, list[str]]:
    """Merge rotated Set-Cookie values into an existing Cookie header.

    Returns (new_header, changed_cookie_names). Names only — values are
    never returned in logs/messages by callers.
    """
    cookies = parse_cookie_header(existing_header)
    changed: list[str] = []
    for name, value in extract_set_cookie_pairs(set_cookie_headers).items():
        if not value:
            if name in cookies:
                del cookies[name]
                changed.append(name)
            continue
        if cookies.get(name) != value:
            cookies[name] = value
            changed.append(name)
    return cookie_header_from_dict(cookies), changed


def build_storage_state(cookie_header: str, *, domain: str = ".contentrewards.com") -> dict[str, Any]:
    """Build a minimal Playwright storage state from a Cookie header."""
    return {
        "cookies": [
            {
                "name": name,
                "value": value,
                "domain": domain,
                "path": "/",
                "httpOnly": True,
                "secure": True,
                "sameSite": "Lax",
            }
            for name, value in parse_cookie_header(cookie_header).items()
        ],
        "origins": [],
    }


def merge_into_storage_state(
    state: dict[str, Any] | None, cookie_header: str
) -> dict[str, Any]:
    """Update a storage state's cookie values from a Cookie header.

    Preserves existing cookie metadata (domain/expiry/etc.) where present;
    appends any new cookies with defaults. Origins are preserved.
    """
    state = dict(state or {})
    existing = [dict(c) for c in state.get("cookies", []) if isinstance(c, dict)]
    by_name = {c.get("name"): c for c in existing}
    for name, value in parse_cookie_header(cookie_header).items():
        if name in by_name:
            by_name[name]["value"] = value
        else:
            cookie = {
                "name": name,
                "value": value,
                "domain": ".contentrewards.com",
                "path": "/",
                "httpOnly": True,
                "secure": True,
                "sameSite": "Lax",
            }
            existing.append(cookie)
            by_name[name] = cookie
    # Drop cookies the server deleted (absent from the merged header).
    live = set(parse_cookie_header(cookie_header))
    state["cookies"] = [c for c in existing if c.get("name") in live]
    state.setdefault("origins", [])
    return state


# ---------------------------------------------------------------------------
# Secret sync via gh CLI (raw values on stdin, never logged)
# ---------------------------------------------------------------------------

@dataclass
class SecretSyncResult:
    ok: bool
    message: str
    synced: list[str] = field(default_factory=list)


def write_secrets_via_gh(
    *,
    cookie_header: str,
    storage_state: dict[str, Any] | None,
    repo: str = DEFAULT_REPO,
    runner: Callable[..., Any] | None = None,
) -> SecretSyncResult:
    """Write raw cookie + state JSON to GitHub secrets via `gh secret set`.

    Values go on stdin (no --body, no base64): consumers read the raw
    cookie header / raw JSON. Never includes values in the result message.
    """
    run = runner or subprocess.run
    payloads: list[tuple[str, str]] = []
    if cookie_header:
        payloads.append((COOKIE_SECRET, cookie_header))
    if storage_state is not None:
        payloads.append((STATE_SECRET, json.dumps(storage_state)))
    if not payloads:
        return SecretSyncResult(False, "nothing to sync (empty cookie/state)")

    synced: list[str] = []
    for name, value in payloads:
        try:
            result = run(
                ["gh", "secret", "set", name, "--repo", repo],
                input=value,
                capture_output=True,
                text=True,
            )
        except FileNotFoundError:
            return SecretSyncResult(False, "gh CLI not available; secret sync skipped", synced)
        if getattr(result, "returncode", 1) != 0:
            stderr = (getattr(result, "stderr", "") or "").strip()
            return SecretSyncResult(
                False,
                f"gh secret set {name} failed"
                + (f": {stderr[:200]}" if stderr else ""),
                synced,
            )
        synced.append(name)
    return SecretSyncResult(True, f"synced {', '.join(synced)} to GitHub secrets", synced)


# ---------------------------------------------------------------------------
# Session probe + rotation (keep-alive)
# ---------------------------------------------------------------------------

@dataclass
class KeepAliveResult:
    severity: str  # ok | warn | critical
    message: str
    rotated_cookie_header: str = ""
    rotated_names: list[str] = field(default_factory=list)
    storage_state: dict[str, Any] | None = None


def _default_get(url: str, *, headers: dict[str, str], timeout: int = 15) -> Any:
    import requests

    return requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)


def _set_cookie_headers(resp: Any) -> list[str]:
    headers = getattr(resp, "headers", {}) or {}
    raw = getattr(resp, "raw", None)
    raw_headers = getattr(raw, "headers", None)
    if raw_headers is not None and hasattr(raw_headers, "getlist"):
        values = raw_headers.getlist("Set-Cookie")
        if values:
            return list(values)
    value = headers.get("Set-Cookie") or headers.get("set-cookie")
    return [value] if value else []


def probe_and_rotate(
    *,
    cookie_header: str,
    base_url: str = "https://contentrewards.com",
    probe_path: str = "/api/campaigns?status=active",
    probe_url: str = "",
    existing_state: dict[str, Any] | None = None,
    get: Callable[..., Any] | None = None,
) -> KeepAliveResult:
    """Probe the CR session; capture rotated cookies if the server sends any.

    Severity: ok = session valid (rotated or not); warn = probe inconclusive
    (e.g. 404 on the probe endpoint, network error); critical = session
    invalid/expired (401/403 or login HTML) — refresh needed before slots.

    The probe hits the same campaigns endpoint the pipeline fetches with
    (configured CONTENT_REWARDS_CAMPAIGNS_ENDPOINT when set, else
    /api/campaigns?status=active) — the old guessed /api/user returned 404.
    """
    if not cookie_header:
        return KeepAliveResult(
            "critical",
            "No Content Rewards cookie configured; run scripts/refresh_cr_session.py "
            "(see docs/CR_SESSION.md) before the posting slots",
        )
    fetch = get or _default_get
    url = probe_url or (base_url.rstrip("/") + probe_path)
    try:
        resp = fetch(
            url,
            headers={"Cookie": cookie_header, "Accept": "application/json"},
        )
    except Exception as exc:  # noqa: BLE001
        return KeepAliveResult(
            "warn",
            f"Content Rewards session probe failed ({type(exc).__name__}); "
            "could not confirm session before posting slots",
        )

    status = getattr(resp, "status_code", 0)
    content_type = (resp.headers.get("content-type", "") or "").lower()

    if status in (401, 403) or (status == 200 and "text/html" in content_type):
        detail = f"HTTP {status}" if status in (401, 403) else "login page returned"
        return KeepAliveResult(
            "critical",
            f"Content Rewards session expired/invalid ({detail}); submissions will "
            "fail. Refresh now: scripts/refresh_cr_session.py (docs/CR_SESSION.md)",
        )
    if status == 404:
        return KeepAliveResult(
            "warn",
            "Content Rewards session probe endpoint returned 404; session "
            "validity unconfirmed (campaign fetch check still applies)",
        )
    if status != 200:
        return KeepAliveResult(
            "warn",
            f"Content Rewards session probe returned HTTP {status}; "
            "session validity unconfirmed",
        )

    new_header, changed = merge_rotated_cookies(cookie_header, _set_cookie_headers(resp))
    if changed:
        state = merge_into_storage_state(existing_state, new_header)
        return KeepAliveResult(
            "ok",
            f"Content Rewards session valid; server rotated {len(changed)} "
            f"cookie(s) ({', '.join(changed)}) — persisting refreshed session",
            rotated_cookie_header=new_header,
            rotated_names=changed,
            storage_state=state,
        )
    return KeepAliveResult(
        "ok", "Content Rewards session valid (keep-alive probe OK, no rotation)"
    )


def persist_rotated_session(
    result: KeepAliveResult,
    *,
    state_path: str | Path,
    repo: str = DEFAULT_REPO,
    has_secret_write_token: bool,
    runner: Callable[..., Any] | None = None,
) -> tuple[str, str]:
    """Persist a rotated session locally + to GitHub secrets.

    Returns (severity, message). Warns (never crashes) when the secret-write
    token is absent so the alert explains exactly what to add.
    """
    if not result.rotated_cookie_header:
        return result.severity, result.message

    state = result.storage_state or build_storage_state(result.rotated_cookie_header)
    try:
        path = Path(state_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    except OSError as exc:
        return (
            "warn",
            f"{result.message}; but saving refreshed state failed "
            f"({type(exc).__name__})",
        )

    if not has_secret_write_token:
        return (
            "warn",
            f"{result.message}; refreshed session saved locally but NOT written "
            "to GitHub secrets — REPO_SECRETS_TOKEN is not set, so the next "
            "cloud run will reuse the old cookie. Add it (docs/CR_SESSION.md)",
        )

    sync = write_secrets_via_gh(
        cookie_header=result.rotated_cookie_header,
        storage_state=state,
        repo=repo,
        runner=runner,
    )
    if not sync.ok:
        return "warn", f"{result.message}; secret write-back failed: {sync.message}"
    return "ok", f"{result.message}; {sync.message}"
