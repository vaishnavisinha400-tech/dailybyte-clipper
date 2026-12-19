#!/usr/bin/env python3
"""Sync Content Rewards cookies and state to GitHub secrets using REST API."""

import json
import os
import sys
from pathlib import Path

GITHUB_API = "https://api.github.com"
REPO = "vaishnavisinha400-tech/dailybyte-clipper"


def github_api(method: str, endpoint: str, headers: dict = None, data: bytes = None) -> tuple:
    """Make a GitHub API call."""
    url = f"{GITHUB_API}{endpoint}"
    if headers is None:
        headers = {}
    # Use GITHUB_TOKEN for authentication
    token = os.environ.get("GITHUB_TOKEN", "")
    if token:
        headers["Authorization"] = f"Bearer {token}"
        headers["X-GitHub-Api-Version"] = "2022-11-28"

    import urllib.request
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as e:
        body = e.read().decode() if e.read() else ""
        return e.code, body


def set_github_secret(secret_name: str, secret_value: str) -> bool:
    """Set a GitHub secret via REST API."""
    endpoint = f"/repos/{REPO}/actions/secrets/{secret_name}"
    status, body = github_api("PUT", endpoint, data=secret_value)

    if status == 200 or status == 201:
        print(f"[SUCCESS] Updated GitHub secret: {secret_name}")
        return True
    elif status == 403:
        print(f"[ERROR] Failed to set secret {secret_name}: HTTP 403 - Resource not accessible by integration")
        print(f"Response: {body[:500]}")
        return False
    else:
        print(f"[ERROR] Failed to set secret {secret_name}: HTTP {status}")
        print(f"Response: {body[:500]}")
        return False


def main():
    state_path = os.environ.get("CONTENT_REWARDS_STATE_PATH", "data/content-rewards-state.json")

    print(f"[sync-cr-cookie] Reading storage state from: {state_path}")

    state_file = Path(state_path)
    if not state_file.exists():
        print(f"[ERROR] State file not found: {state_path}")
        sys.exit(1)

    try:
        state_data = json.loads(state_file.read_text())
    except json.JSONDecodeError as e:
        print(f"[ERROR] Failed to parse JSON from {state_path}: {e}")
        sys.exit(1)

    cookies = state_data.get("cookies", [])
    if not cookies:
        print(f"[ERROR] No cookies found in storage state file: {state_path}")
        sys.exit(1)

    # Format as cookie header string: name=value; name2=value2
    cookie_parts = []
    for c in cookies:
        if c and c.get("name") and c.get("value"):
            cookie_parts.append(f'{c["name"]}={c["value"]}')

    if not cookie_parts:
        print("[ERROR] Extracted cookie string is empty")
        sys.exit(1)

    cookie_string = "; ".join(cookie_parts)
    print(f"[sync-cr-cookie] Successfully extracted {len(cookies)} cookie(s)")

    # 1. Set CONTENT_REWARDS_COOKIE
    if not set_github_secret("CONTENT_REWARDS_COOKIE", cookie_string.encode("utf-8")):
        sys.exit(1)

    # 2. Set CONTENT_REWARDS_STATE_JSON
    state_json_bytes = json.dumps(state_data).encode("utf-8")
    if not set_github_secret("CONTENT_REWARDS_STATE_JSON", state_json_bytes):
        sys.exit(1)

    print("[sync-cr-cookie] Done!")

if __name__ == "__main__":
    main()