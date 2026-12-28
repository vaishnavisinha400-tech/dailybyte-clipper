#!/usr/bin/env python3
"""Refresh the IG long-lived token when <14 days remain (or expiry unknown
and last refresh >7 days ago), updating the IG_ACCESS_TOKEN GitHub secret via
gh CLI using the REPO_SECRETS_TOKEN (GH_TOKEN env). Alerts on Discord and
exits non-zero if refresh is due but cannot be persisted. Never logs tokens.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cloud_clipper.config import Config
from cloud_clipper.ig_token import refresh_if_needed
from cloud_clipper.notifier import DiscordNotifier


def main() -> int:
    config = Config()
    exit_code, message = refresh_if_needed(
        access_token=config.ig_access_token,
        state_path=config.ig_token_state_path,
        repo=config.github_repository or os.getenv("GITHUB_REPOSITORY", ""),
        has_secret_write_token=bool(os.getenv("GH_TOKEN", "").strip()),
    )
    print(message)
    if exit_code != 0:
        DiscordNotifier(config.discord_webhook_url).notify_error(
            "IG token refresh needs attention", message
        )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
