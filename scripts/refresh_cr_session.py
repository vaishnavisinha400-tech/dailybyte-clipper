#!/usr/bin/env python3
"""One-click Content Rewards session refresh (run locally on Vishu's PC).

Opens a dedicated Playwright persistent browser profile, lets you log in to
Content Rewards manually (email OTP / Google), then exports the session and
writes it to the CONTENT_REWARDS_COOKIE + CONTENT_REWARDS_STATE_JSON GitHub
secrets via the gh CLI. Cookie values are never printed.

Usage:
    python scripts/refresh_cr_session.py [--profile-dir DIR] [--repo OWNER/REPO]

Defaults: profile dir ~/.dailybyte-cr-profile (override with
DAILYBYTE_CR_PROFILE_DIR), repo vaishnavisinha400-tech/dailybyte-clipper.

Prerequisites (one time):
    pip install playwright
    playwright install chromium
    gh auth login        (use the "Vaishnavi" Chrome profile account)

Log in with the Content Rewards account ayushjaiswal1204@gmail.com.
See docs/CR_SESSION.md for the full flow.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cloud_clipper.cr_session import (  # noqa: E402
    DEFAULT_REPO,
    cookie_header_from_state_cookies,
    write_secrets_via_gh,
)

LOGIN_URL = "https://contentrewards.com/login"
DISCOVER_URL = "https://contentrewards.com/c/discover"
STATE_PATH = Path("data/content-rewards-state.json")
WAIT_SECONDS = 600  # 10 minutes to complete OTP login


def _looks_logged_in(page) -> bool:
    url = (page.url or "").lower()
    return "contentrewards.com" in url and "/login" not in url


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile-dir",
        default=os.environ.get(
            "DAILYBYTE_CR_PROFILE_DIR", str(Path.home() / ".dailybyte-cr-profile")
        ),
        help="Persistent browser profile directory (default ~/.dailybyte-cr-profile)",
    )
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", DEFAULT_REPO))
    args = parser.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright is not installed. One-time setup:")
        print("    pip install playwright")
        print("    playwright install chromium")
        print("Then re-run this script. See docs/CR_SESSION.md.")
        return 2

    profile_dir = Path(args.profile_dir).expanduser()
    profile_dir.mkdir(parents=True, exist_ok=True)
    print(f"Opening dedicated Content Rewards profile: {profile_dir}")
    print("Log in as ayushjaiswal1204@gmail.com (OTP/Google).")
    print("This window stays open until login is detected (max 10 min).")
    print("Do NOT sign out afterwards — this profile is only for the session.")

    with sync_playwright() as pw:
        context = pw.chromium.launch_persistent_context(
            str(profile_dir), headless=False
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(DISCOVER_URL)
        deadline = time.time() + WAIT_SECONDS
        while time.time() < deadline:
            if _looks_logged_in(page):
                # Give the app a moment to finish setting cookies.
                page.wait_for_timeout(3000)
                if _looks_logged_in(page):
                    break
            page.wait_for_timeout(2000)
        else:
            print("Login not detected within 10 minutes; nothing synced.")
            context.close()
            return 1

        print("Login detected. Exporting session (values not shown)...")
        state = context.storage_state()
        context.close()

    cookies = [
        c for c in state.get("cookies", []) if "contentrewards" in (c.get("domain") or "")
    ]
    if not cookies:
        print("No Content Rewards cookies found after login; nothing synced.")
        return 1
    state = {"cookies": cookies, "origins": state.get("origins", [])}

    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(f"Saved local state to {STATE_PATH} ({len(cookies)} cookie(s))")

    result = write_secrets_via_gh(
        cookie_header=cookie_header_from_state_cookies(cookies),
        storage_state=state,
        repo=args.repo,
    )
    print(result.message)
    if not result.ok:
        print("Secret sync failed. Check `gh auth status` (GitHub account),")
        print("then re-run: python scripts/sync-cr-cookie.py")
        return 1
    print("Done. The cloud pipeline will use the fresh session on its next run;")
    print("daily health-check keep-alive + rotation keeps it alive from here.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
