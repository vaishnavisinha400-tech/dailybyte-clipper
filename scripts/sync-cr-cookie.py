#!/usr/bin/env python3
"""Sync Content Rewards cookies and state to GitHub secrets using gh CLI."""

import json
import os
import sys
import base64
from pathlib import Path

REPO = "vaishnavisinha400-tech/dailybyte-clipper"


def main():
    state_path = os.environ.get("CONTENT_REWARDS_STATE_PATH", "data/content-rewards-state.json")

    print(f"[sync-cr-cookie] Reading storage state from: {state_path}")

    state_file = Path(state_path)
    if not state_file.exists():
        print(f"[WARN] State file not found: {state_path}; nothing to sync")
        sys.exit(0)

    try:
        state_data = json.loads(state_file.read_text())
    except json.JSONDecodeError as e:
        print(f"[WARN] Invalid JSON in {state_path}: {e}; nothing to sync")
        sys.exit(0)

    cookies = state_data.get("cookies", [])
    if not cookies:
        print(f"[WARN] No cookies found in {state_path}; nothing to sync")
        sys.exit(0)

    # Format as cookie header string: name=value; name2=value2
    cookie_parts = []
    for c in cookies:
        if c and c.get("name") and c.get("value"):
            cookie_parts.append(f'{c["name"]}={c["value"]}')

    if not cookie_parts:
        print(f"[WARN] Extracted cookie string is empty from {state_path}; nothing to sync")
        sys.exit(0)

    cookie_string = "; ".join(cookie_parts)
    print(f"[sync-cr-cookie] Successfully extracted {len(cookies)} cookie(s)")

    # Set CONTENT_REWARDS_COOKIE using gh CLI (already authenticated in runner)
    # Use gh secret set leveraging the already-authenticated GitHub CLI in the runner.
    # This approach works when GITHUB_TOKEN lacks sufficient scoping for the REST API.
    try:
        cookie_b64 = base64.b64encode(cookie_string.encode("utf-8")).decode()
    except Exception as e:
        print(f"[WARN] Failed to base64-encode cookie string: {e}; skipping CONTENT_REWARDS_COOKIE sync")
        cookie_b64 = ""

    if cookie_b64:
        result = subprocess.run(
            ["gh", "secret", "set", "CONTENT_REWARDS_COOKIE", "--repo", REPO, "--body", cookie_b64],
            capture_output=True, text=True,
        )
        if result.returncode == 0:
            print(f"[SUCCESS] Set CONTENT_REWARDS_COOKIE secret successfully (gh CLI)")
        else:
            print(f"[WARN] gh secret set failed for CONTENT_REWARDS_COOKIE: {result.stderr.strip()}")
            print(f"[WARN] This is expected if no PAT with repo scope is available; skipping secret sync")
    else:
        print(f"[WARN] gh command not available; skipping CONTENT_REWARDS_COOKIE sync")

    # Set CONTENT_REWARDS_STATE_JSON using gh CLI (already authenticated in runner)
    state_b64 = base64.b64encode(json.dumps(state_data).encode("utf-8")).decode()
    result = subprocess.run(
        ["gh", "secret", "set", "CONTENT_REWARDS_STATE_JSON", "--repo", REPO, "--body", state_b64],
        capture_output=True, text=True,
    )
    if result.returncode == 0:
        print(f"[SUCCESS] Set CONTENT_REWARDS_STATE_JSON secret successfully (gh CLI)")
    else:
        print(f"[WARN] gh secret set failed for CONTENT_REWARDS_STATE_JSON: {result.stderr.strip()}")
        print(f"[WARN] This is expected if no PAT with repo scope is available; skipping secret sync")

    print("[sync-cr-cookie] Done!")


if __name__ == "__main__":
    main()