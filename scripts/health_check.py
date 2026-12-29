#!/usr/bin/env python3
"""Daily pre-slot health check (16:30 IST, before the 18:00/22:00 slots).

Checks IG token validity/expiry, Content Rewards session, fallback campaign
data freshness, and pipeline state. Sends a Discord alert on warn/critical.
Exits non-zero on critical failure. Never prints secret values.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cloud_clipper.config import Config
from cloud_clipper.content_rewards import ContentRewardsClient
from cloud_clipper.cr_session import (
    DEFAULT_REPO,
    persist_rotated_session,
    probe_and_rotate,
)
from cloud_clipper.health import (
    CheckResult,
    check_campaigns_file,
    check_content_rewards,
    check_ig,
    check_state_file,
    summarize,
)
from cloud_clipper.notifier import DiscordNotifier


def main() -> int:
    config = Config()
    results = []
    results += check_ig(
        config.ig_access_token,
        token_state_path=config.ig_token_state_path,
        graph_version=config.ig_graph_version,
    )
    has_cr = bool(config.content_rewards_cookie or config.content_rewards_bearer)
    fetch = None
    source = None
    if has_cr:
        client = ContentRewardsClient(
            config.content_rewards_base_url,
            cookie=config.content_rewards_cookie,
            bearer=config.content_rewards_bearer,
            campaigns_endpoint=config.content_rewards_campaigns_endpoint,
            submit_endpoint=config.content_rewards_submit_endpoint,
        )
        fetch = client.fetch_active_campaigns
        source = lambda: client.last_campaigns_source  # noqa: E731
    results += check_content_rewards(
        has_credentials=has_cr, fetch_campaigns=fetch, campaigns_source=source
    )

    # Session keep-alive + rotation: daily use keeps sliding-expiry sessions
    # alive; rotated cookies are written back to GitHub secrets so the next
    # cloud run never reuses a stale cookie. Invalid session = critical here,
    # so the Discord alert fires before the 18:00/22:00 posting slots.
    if config.content_rewards_cookie:
        existing_state = None
        if config.content_rewards_state_json:
            try:
                existing_state = json.loads(config.content_rewards_state_json)
            except json.JSONDecodeError:
                existing_state = None
        keepalive = probe_and_rotate(
            cookie_header=config.content_rewards_cookie,
            base_url=config.content_rewards_base_url,
            probe_url=config.content_rewards_campaigns_endpoint,
            existing_state=existing_state,
        )
        severity, message = persist_rotated_session(
            keepalive,
            state_path=config.content_rewards_state_path,
            repo=config.github_repository or DEFAULT_REPO,
            has_secret_write_token=bool(
                os.getenv("GH_TOKEN") or os.getenv("REPO_SECRETS_TOKEN")
            ),
        )
        results.append(CheckResult("content_rewards_session", severity, message))
    results += check_campaigns_file()
    results += check_state_file(config.state_path)

    exit_code, summary = summarize(results)
    print(summary)
    problems = [r for r in results if r.severity in ("warn", "critical")]
    if problems:
        notifier = DiscordNotifier(config.discord_webhook_url)
        title = (
            "DailyByte health check CRITICAL"
            if exit_code
            else "DailyByte health check warning"
        )
        notifier.send(title=title, description=summary[:1800], color=0xE74C3C if exit_code else 0xF39C12)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
