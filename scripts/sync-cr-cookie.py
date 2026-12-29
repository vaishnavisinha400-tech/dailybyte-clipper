#!/usr/bin/env python3
"""Sync Content Rewards cookies + storage state to GitHub secrets via gh CLI.

Reads the Playwright storage state (default data/content-rewards-state.json)
and writes RAW values to the CONTENT_REWARDS_COOKIE (cookie header string)
and CONTENT_REWARDS_STATE_JSON (JSON) secrets via stdin — consumers expect
raw values, not base64. Cookie values are never printed.

Requires an authenticated gh CLI (locally: `gh auth login`; in Actions:
GH_TOKEN set from the REPO_SECRETS_TOKEN secret). See docs/CR_SESSION.md.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cloud_clipper.cr_session import (  # noqa: E402
    DEFAULT_REPO,
    cookie_header_from_state_cookies,
    write_secrets_via_gh,
)


def main() -> int:
    state_path = Path(
        os.environ.get("CONTENT_REWARDS_STATE_PATH", "data/content-rewards-state.json")
    )
    repo = os.environ.get("GITHUB_REPOSITORY", DEFAULT_REPO)

    print(f"[sync-cr-cookie] Reading storage state from: {state_path}")
    if not state_path.exists():
        print("[WARN] State file not found; nothing to sync")
        return 0
    try:
        state_data = json.loads(state_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        print(f"[WARN] State file unreadable ({type(exc).__name__}); nothing to sync")
        return 0

    cookies = state_data.get("cookies", [])
    cookie_header = cookie_header_from_state_cookies(cookies)
    if not cookie_header:
        print("[WARN] No cookies in storage state; nothing to sync")
        return 0
    print(f"[sync-cr-cookie] Extracted {len(cookies)} cookie(s) (values not shown)")

    result = write_secrets_via_gh(
        cookie_header=cookie_header, storage_state=state_data, repo=repo
    )
    print(f"[sync-cr-cookie] {'OK' if result.ok else 'WARN'}: {result.message}")
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
