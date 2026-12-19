#!/usr/bin/env python3
"""Sync Content Rewards cookies and state to GitHub secrets."""

import json
import os
import subprocess
import sys
from pathlib import Path

def run_gh_secret_set(secret_name: str, secret_value: str, repo: str = None) -> bool:
    """Set a GitHub secret using gh CLI."""
    cmd = ["gh", "secret", "set", secret_name]
    if repo:
        cmd.extend(["--repo", repo])

    try:
        result = subprocess.run(
            cmd,
            input=secret_value,
            capture_output=True,
            text=True,
            check=True,
        )
        print(f"[SUCCESS] Updated GitHub secret: {secret_name}")
        return True
    except subprocess.CalledProcessError as e:
        print(f"[ERROR] Failed to set secret {secret_name}:")
        print(e.stderr or e.stdout)
        return False
    except FileNotFoundError:
        print("[ERROR] 'gh' CLI not found. Make sure GitHub CLI is installed.")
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

    # Authenticate gh CLI with GITHUB_TOKEN
    github_token = os.environ.get("GITHUB_TOKEN")
    if github_token:
        try:
            subprocess.run(
                ["gh", "auth", "login", "--with-token"],
                input=github_token,
                capture_output=True,
                text=True,
                check=True,
            )
            print("[sync-cr-cookie] Authenticated gh CLI with GITHUB_TOKEN")
        except subprocess.CalledProcessError as e:
            print(f"[ERROR] Failed to authenticate gh CLI: {e.stderr}")

    # 1. Set CONTENT_REWARDS_COOKIE
    if not run_gh_secret_set("CONTENT_REWARDS_COOKIE", cookie_string):
        sys.exit(1)

    # 2. Set CONTENT_REWARDS_STATE_JSON
    state_json_str = json.dumps(state_data)
    if not run_gh_secret_set("CONTENT_REWARDS_STATE_JSON", state_json_str):
        sys.exit(1)

    print("[sync-cr-cookie] Done!")

if __name__ == "__main__":
    main()