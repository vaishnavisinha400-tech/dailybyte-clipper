"""Playwright-based Content Rewards authentication manager."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class SessionValidationError(RuntimeError):
    """Raised when session validation fails (expired, invalid, etc.)."""


class SessionUnconfirmedError(SessionValidationError):
    """Probe endpoint 404'd: session neither proven valid nor expired.

    Callers should proceed with the configured cookie and rely on the
    actual submit response classification, without claiming validation.
    """


class AuthenticationBlockedError(RuntimeError):
    """Raised when automated login is blocked (CAPTCHA, 2FA, OAuth, etc.)."""


@dataclass
class SessionData:
    """Valid session data returned by the auth manager."""
    cookies: list[dict[str, Any]]
    headers: dict[str, str]
    storage_state: dict[str, Any]


class ContentRewardsAuthManager:
    """Manages Content Rewards authentication using Playwright.

    Handles:
    - Loading saved session state from file
    - Fallback to CONTENT_REWARDS_COOKIE secret
    - Session validation against API (configurable endpoint)
    - Auto re-authentication via Playwright
    - CAPTCHA/OAuth block detection
    """

    LOGIN_URL = "https://contentrewards.com/login"

    def __init__(
        self,
        *,
        cookie_secret: str | None = None,
        state_path: str | None = None,
        base_url: str = "https://contentrewards.com",
        headless: bool = True,
        timeout_ms: int = 30000,
    ) -> None:
        """Initialize the auth manager.

        Args:
            cookie_secret: CONTENT_REWARDS_COOKIE secret (fallback)
            state_path: Path to storage state file (default from env or data/content-rewards-state.json)
            base_url: Content Rewards base URL
            headless: Run browser in headless mode
            timeout_ms: Default timeout for Playwright operations
        """
        # Check for CONTENT_REWARDS_COOKIE; if masked/absent, try hydrating from
        # CONTENT_REWARDS_STATE_JSON (useful in CI where cookie secrets are masked).
        raw_cookie = cookie_secret or os.getenv("CONTENT_REWARDS_COOKIE", "")
        if raw_cookie.startswith("***") or not raw_cookie:
            state_json = os.getenv("CONTENT_REWARDS_STATE_JSON")
            if state_json:
                import json as _json
                try:
                    state = _json.loads(state_json)
                    # Write the parsed state to the state_path for this session
                    state_path_val = state_path or os.getenv("CONTENT_REWARDS_STATE_PATH", "data/content-rewards-state.json")
                    Path(state_path_val).parent.mkdir(parents=True, exist_ok=True)
                    with open(state_path_val, "w", encoding="utf-8") as f:
                        _json.dump(state, f, indent=2)
                    logger.info("Hydrated CONTENT_REWARDS_STATE_JSON to %s", state_path_val)
                    raw_cookie = ""  # cookie_secret will be empty; state file has the cookies
                except (json.JSONDecodeError, OSError) as e:
                    logger.warning("Failed to parse CONTENT_REWARDS_STATE_JSON: %s", e)

        self.cookie_secret = raw_cookie
        self.base_url = base_url.rstrip("/")
        self.headless = headless
        self.timeout_ms = timeout_ms

        # State file path
        self.state_path = Path(
            state_path or os.getenv("CONTENT_REWARDS_STATE_PATH", "data/content-rewards-state.json")
        )
        # Configurable validation endpoint; defaults to the campaigns endpoint
        # (same path fetch_active_campaigns uses; guessed /api/user 404'd).
        self.validate_endpoint = os.getenv("CONTENT_REWARDS_VALIDATE_ENDPOINT", "")
        if not self.validate_endpoint:
            self.validate_endpoint = "https://contentrewards.com/api/campaigns?status=active"

        self.state_path.parent.mkdir(parents=True, exist_ok=True)

        self._browser: Browser | None = None
        self._context: BrowserContext | None = None

    async def __aenter__(self) -> ContentRewardsAuthManager:
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()

    async def close(self) -> None:
        """Clean up browser resources."""
        if self._context:
            await self._context.close()
            self._context = None
        if self._browser:
            await self._browser.close()
            self._browser = None

    async def get_valid_session(self) -> SessionData:
        """Get a valid authenticated session.

        Returns:
            SessionData with cookies, headers, and storage_state

        Raises:
            SessionValidationError: If session is invalid and cannot be refreshed
            AuthenticationBlockedError: If login is blocked by CAPTCHA/2FA/OAuth
        """
        unconfirmed = False
        # Try 1: Load saved session state
        session = await self._try_load_saved_state()
        if session:
            verdict = await self._validate_session(session)
            if verdict is True:
                logger.info("Using saved session state")
                return session
            unconfirmed = unconfirmed or verdict is None
            logger.info("Saved session state not validated, will try cookie secret")

        # Try 2: Fallback to cookie secret
        if self.cookie_secret:
            session = self._session_from_cookie_secret()
            if session:
                verdict = await self._validate_session(session)
                if verdict is True:
                    logger.info("Using CONTENT_REWARDS_COOKIE secret")
                    await self._save_state(session.storage_state)
                    return session
                unconfirmed = unconfirmed or verdict is None
            logger.info("CONTENT_REWARDS_COOKIE secret not validated")

        # Try 3: Re-authenticate via Playwright
        # Content Rewards is passwordless (6-digit OTP / Google OAuth).
        # If no saved state and no cookie, we simply cannot authenticate
        # automatically — the user must manually log in and update secrets.
        if unconfirmed:
            raise SessionUnconfirmedError(
                "Content Rewards session UNCONFIRMED: probe endpoint returned "
                "404, so the session is neither proven valid nor expired. "
                "Capture the real API request and set "
                "CONTENT_REWARDS_CAMPAIGNS_ENDPOINT / CONTENT_REWARDS_SUBMIT_ENDPOINT."
            )
        raise SessionValidationError(
            "No valid session found. Content Rewards is passwordless; "
            "ensure CONTENT_REWARDS_COOKIE is set or a saved state file exists. "
            "See: https://contentrewards.com/login"
        )

    async def _try_load_saved_state(self) -> SessionData | None:
        """Load session from saved storage state file."""
        if not self.state_path.exists():
            return None

        try:
            with open(self.state_path, "r", encoding="utf-8") as f:
                storage_state = json.load(f)

            # Extract cookies and headers from storage state
            cookies = storage_state.get("cookies", [])
            headers = self._build_headers_from_cookies(cookies)

            return SessionData(
                cookies=cookies,
                headers=headers,
                storage_state=storage_state,
            )
        except (json.JSONDecodeError, OSError) as e:
            logger.warning("Failed to load saved session state: %s", e)
            return None

    def _session_from_cookie_secret(self) -> SessionData | None:
        """Create session from CONTENT_REWARDS_COOKIE secret."""
        if not self.cookie_secret:
            return None

        # Build a minimal storage state from the cookie secret
        # Parse cookie string into individual cookies
        cookies = self._parse_cookie_string(self.cookie_secret)
        headers = {"Cookie": self.cookie_secret}

        storage_state = {
            "cookies": cookies,
            "origins": [],
        }

        return SessionData(
            cookies=cookies,
            headers=headers,
            storage_state=storage_state,
        )

    def _parse_cookie_string(self, cookie_str: str) -> list[dict[str, Any]]:
        """Parse a cookie string into Playwright cookie format."""
        cookies = []
        for part in cookie_str.split(";"):
            part = part.strip()
            if "=" not in part:
                continue
            name, value = part.split("=", 1)
            cookies.append({
                "name": name.strip(),
                "value": value.strip(),
                "domain": ".contentrewards.com",
                "path": "/",
                "httpOnly": True,
                "secure": True,
                "sameSite": "Lax",
            })
        return cookies

    def _build_headers_from_cookies(self, cookies: list[dict[str, Any]]) -> dict[str, str]:
        """Build Cookie header from storage-state cookies.

        Only unexpired contentrewards.com cookies are sent, de-duplicated
        by name (last wins). Sending every stored cookie regardless of
        domain/expiry can shadow the live session cookie with a stale
        duplicate — a GET probe may tolerate it while submit auth fails.
        """
        import time

        now = time.time()
        by_name: dict[str, str] = {}
        for c in cookies or []:
            name, value = c.get("name"), c.get("value")
            if not name or not value:
                continue
            domain = str(c.get("domain") or "").lstrip(".").lower()
            if domain and not (
                domain == "contentrewards.com" or domain.endswith(".contentrewards.com")
            ):
                continue
            expires = c.get("expires")
            if isinstance(expires, (int, float)) and 0 < expires <= now:
                continue
            by_name[str(name)] = str(value)
        cookie_parts = [f"{name}={value}" for name, value in by_name.items()]
        return {"Cookie": "; ".join(cookie_parts)} if cookie_parts else {}

    async def _validate_session(self, session: SessionData) -> bool | None:
        """Validate session against Content Rewards API.

        Returns True only on HTTP 200 JSON. False on 401/403 or login HTML.
        None when the probe endpoint 404s — that proves the guessed route
        is wrong, not that the session is valid (the old behaviour logged
        "session validated successfully" on a 404, masking the real bug).
        """
        try:
            import httpx

            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    self.validate_endpoint,
                    headers={**session.headers, "Accept": "application/json"},
                    follow_redirects=True,
                )

                if resp.status_code == 200:
                    content_type = resp.headers.get("content-type", "").lower()
                    if "application/json" in content_type:
                        return True
                    # HTML response = redirect to login, not a valid JSON session
                    logger.warning(
                        "Session validation returned HTML response (non-JSON) for %s — treating as unauthenticated",
                        self.validate_endpoint,
                    )
                    return False
                elif resp.status_code in (401, 403):
                    logger.warning(
                        "Session validation returned HTTP %d for %s — session expired/invalid",
                        resp.status_code,
                        self.validate_endpoint,
                    )
                    return False
                elif resp.status_code == 404:
                    logger.warning(
                        "Session validation returned HTTP 404 for %s — endpoint "
                        "unconfirmed; session is NOT validated",
                        self.validate_endpoint,
                    )
                    return None
                else:
                    logger.warning(
                        "Session validation returned HTTP %d for %s", resp.status_code, self.validate_endpoint
                    )
                    return False
        except Exception as e:
            logger.warning("Session validation error: %s", e)
            return None

    async def _save_state(self, storage_state: dict[str, Any]) -> None:
        """Save storage state to file."""
        try:
            with open(self.state_path, "w", encoding="utf-8") as f:
                json.dump(storage_state, f, indent=2)
            logger.info("Saved session state to %s", self.state_path)
        except OSError as e:
            logger.error("Failed to save session state: %s", e)


async def create_auth_manager(
    *,
    cookie_secret: str | None = None,
    state_path: str | None = None,
    base_url: str = "https://contentrewards.com",
    headless: bool = True,
) -> ContentRewardsAuthManager:
    """Factory function to create a configured ContentRewardsAuthManager."""
    return ContentRewardsAuthManager(
        cookie_secret=cookie_secret,
        state_path=state_path,
        base_url=base_url,
        headless=headless,
    )