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
    - Session validation against API
    - Auto re-authentication via Playwright
    - CAPTCHA/OAuth block detection
    """

    LOGIN_URL = "https://contentrewards.com/login"
    VALIDATION_URL = "https://contentrewards.com/api/user"  # Lightweight endpoint

    def __init__(
        self,
        *,
        email: str | None = None,
        password: str | None = None,
        cookie_secret: str | None = None,
        state_path: str | None = None,
        base_url: str = "https://contentrewards.com",
        headless: bool = True,
        timeout_ms: int = 30000,
    ) -> None:
        """Initialize the auth manager.

        Args:
            email: CONTENT_REWARDS_EMAIL secret (required for re-auth)
            password: CONTENT_REWARDS_PASSWORD secret (required for re-auth)
            cookie_secret: CONTENT_REWARDS_COOKIE secret (fallback)
            state_path: Path to storage state file (default from env or data/content-rewards-state.json)
            base_url: Content Rewards base URL
            headless: Run browser in headless mode
            timeout_ms: Default timeout for Playwright operations
        """
        self.email = email or os.getenv("CONTENT_REWARDS_EMAIL", "")
        self.password = password or os.getenv("CONTENT_REWARDS_PASSWORD", "")
        self.cookie_secret = cookie_secret or os.getenv("CONTENT_REWARDS_COOKIE", "")
        self.base_url = base_url.rstrip("/")
        self.headless = headless
        self.timeout_ms = timeout_ms

        # State file path
        self.state_path = Path(
            state_path or os.getenv("CONTENT_REWARDS_STATE_PATH", "data/content-rewards-state.json")
        )
        self.state_path.parent.mkdir(parents=True, exist_ok=True)

        self._browser = None
        self._context = None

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
        # Try 1: Load saved session state
        session = await self._try_load_saved_state()
        if session:
            if await self._validate_session(session):
                logger.info("Using saved session state")
                return session
            logger.info("Saved session state invalid, will re-authenticate")

        # Try 2: Fallback to cookie secret
        if self.cookie_secret:
            session = self._session_from_cookie_secret()
            if session and await self._validate_session(session):
                logger.info("Using CONTENT_REWARDS_COOKIE secret")
                await self._save_state(session.storage_state)
                return session
            logger.info("CONTENT_REWARDS_COOKIE secret invalid or expired")

        # Try 3: Re-authenticate via Playwright
        if not self.email or not self.password:
            raise SessionValidationError(
                "No valid session found and CONTENT_REWARDS_EMAIL/PASSWORD not configured for re-auth"
            )

        logger.info("Attempting automated re-authentication via Playwright")
        session = await self._reauthenticate()
        await self._save_state(session.storage_state)
        return session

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
        """Build Cookie header from cookie list."""
        cookie_parts = [f"{c['name']}={c['value']}" for c in cookies if c.get("name") and c.get("value")]
        return {"Cookie": "; ".join(cookie_parts)} if cookie_parts else {}

    async def _validate_session(self, session: SessionData) -> bool:
        """Validate session against Content Rewards API."""
        try:
            import httpx

            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    f"{self.base_url}/api/user",
                    headers={**session.headers, "Accept": "application/json"},
                    follow_redirects=True,
                )

                if resp.status_code == 200:
                    content_type = resp.headers.get("content-type", "").lower()
                    if "application/json" in content_type:
                        return True
                    # HTML response = redirect to login
                    return False
                elif resp.status_code in (401, 403):
                    return False
                else:
                    logger.warning("Session validation returned HTTP %d", resp.status_code)
                    return False
        except Exception as e:
            logger.warning("Session validation error: %s", e)
            return False

    async def _reauthenticate(self) -> SessionData:
        """Perform automated login via Playwright."""
        # Lazy import to avoid ImportError in environments without playwright
        from playwright.async_api import async_playwright

        if not self.email or not self.password:
            raise SessionValidationError("Email and password required for re-authentication")

        playwright = await async_playwright().start()
        try:
            self._browser = await playwright.chromium.launch(headless=self.headless)
            self._context = await self._browser.new_context(
                viewport={"width": 1280, "height": 720},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            )

            page = await self._context.new_page()

            # Navigate to login page
            await page.goto(self.LOGIN_URL, wait_until="networkidle", timeout=self.timeout_ms)

            # Check for CAPTCHA/OAuth blocks before filling
            if await self._is_blocked(page):
                raise AuthenticationBlockedError(
                    "Login page shows CAPTCHA, 2FA, or OAuth challenge. "
                    "Automated login cannot proceed. Please log in manually and update secrets."
                )

            # Fill credentials
            await self._fill_login_form(page)

            # Wait for login to complete
            await self._wait_for_login(page)

            # Final block check after login attempt
            if await self._is_blocked(page):
                raise AuthenticationBlockedError(
                    "Post-login challenge detected (CAPTCHA/2FA/OAuth). "
                    "Automated login cannot complete. Please log in manually and update secrets."
                )

            # Get storage state
            storage_state = await self._context.storage_state()

            # Extract cookies and headers
            cookies = storage_state.get("cookies", [])
            headers = self._build_headers_from_cookies(cookies)

            return SessionData(
                cookies=cookies,
                headers=headers,
                storage_state=storage_state,
            )
        finally:
            await self.close()
            await playwright.stop()

    async def _fill_login_form(self, page, email_selectors_override=None, password_selectors_override=None) -> None:
        """Fill login form with credentials."""
        # Try common selectors for email/password fields
        email_selectors = email_selectors_override or [
            'input[type="email"]',
            'input[name="email"]',
            'input[id="email"]',
            'input[autocomplete="email"]',
        ]
        password_selectors = password_selectors_override or [
            'input[type="password"]',
            'input[name="password"]',
            'input[id="password"]',
            'input[autocomplete="current-password"]',
        ]

        email_filled = False
        for selector in email_selectors:
            try:
                await page.fill(selector, self.email, timeout=5000)
                email_filled = True
                break
            except Exception:
                continue

        if not email_filled:
            raise SessionValidationError("Could not find email input field on login page")

        password_filled = False
        for selector in password_selectors:
            try:
                await page.fill(selector, self.password, timeout=5000)
                password_filled = True
                break
            except Exception:
                continue

        if not password_filled:
            raise SessionValidationError("Could not find password input field on login page")

        # Submit form - try common submit selectors
        submit_selectors = [
            'button[type="submit"]',
            'input[type="submit"]',
            'button:has-text("Sign in")',
            'button:has-text("Log in")',
            'button:has-text("Login")',
            'button:has-text("Continue")',
        ]

        submitted = False
        for selector in submit_selectors:
            try:
                await page.click(selector, timeout=5000)
                submitted = True
                break
            except Exception:
                continue

        if not submitted:
            # Try pressing Enter on password field
            try:
                await page.press(password_selectors[0], "Enter", timeout=5000)
                submitted = True
            except Exception:
                pass

        if not submitted:
            raise SessionValidationError("Could not find or click login submit button")

    async def _wait_for_login(self, page) -> None:
        """Wait for login to complete by checking for navigation or success indicators."""
        try:
            # Wait for navigation away from login page or for a logged-in indicator
            await page.wait_for_url(
                lambda url: "login" not in url.lower(),
                timeout=self.timeout_ms,
            )
        except Exception:
            # Fallback: wait for network idle and check for logged-in elements
            await page.wait_for_load_state("networkidle", timeout=self.timeout_ms)

            # Check if still on login page
            if "login" in page.url.lower():
                # Check for error messages
                error_text = await page.text_content("body")
                if error_text and any(
                    keyword in error_text.lower()
                    for keyword in ["invalid", "incorrect", "wrong", "failed", "error"]
                ):
                    raise SessionValidationError(f"Login failed: {error_text[:200]}")
                raise SessionValidationError("Login did not complete - still on login page")

    async def _is_blocked(self, page) -> bool:
        """Check if page shows CAPTCHA, 2FA, or OAuth challenge."""
        try:
            content = await page.content()
            content_lower = content.lower()

            # CAPTCHA indicators
            captcha_indicators = [
                "captcha",
                "recaptcha",
                "hcaptcha",
                "turnstile",
                "verify you are human",
                "prove you're human",
                "cloudflare",
                "challenge",
            ]

            # 2FA indicators
            twofa_indicators = [
                "two-factor",
                "2fa",
                "two factor",
                "authenticator",
                "verification code",
                "enter code",
                "backup code",
            ]

            # OAuth indicators
            oauth_indicators = [
                "continue with google",
                "sign in with google",
                "continue with github",
                "sign in with github",
                "oauth",
                "sso",
                "single sign-on",
            ]

            all_indicators = captcha_indicators + twofa_indicators + oauth_indicators

            for indicator in all_indicators:
                if indicator in content_lower:
                    logger.warning("Detected block indicator: %s", indicator)
                    return True

            return False
        except Exception:
            return False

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
    email: str | None = None,
    password: str | None = None,
    cookie_secret: str | None = None,
    state_path: str | None = None,
    base_url: str = "https://contentrewards.com",
    headless: bool = True,
) -> ContentRewardsAuthManager:
    """Factory function to create a configured ContentRewardsAuthManager."""
    return ContentRewardsAuthManager(
        email=email,
        password=password,
        cookie_secret=cookie_secret,
        state_path=state_path,
        base_url=base_url,
        headless=headless,
    )