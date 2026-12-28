#!/usr/bin/env python3
"""Daily pre-slot health check (16:30 IST, before the 18:00/22:00 slots).

Checks IG token validity/expiry, Content Rewards session, fallback campaign
data freshness, and pipeline state. Sends a Discord alert on warn/critical.
Exits non-zero on critical failure. Never prints secret values.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cloud_clipper.config import Config
from cloud_clipper.content_rewards import ContentRewardsClient
from cloud_clipper.health import (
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
    if has_cr:
        client = ContentRewardsClient(
            config.content_rewards_base_url,
            cookie=config.content_rewards_cookie,
            bearer=config.content_rewards_bearer,
            campaigns_endpoint=config.content_rewards_campaigns_endpoint,
            submit_endpoint=config.content_rewards_submit_endpoint,
        )
        fetch = client.fetch_active_campaigns
    results += check_content_rewards(has_credentials=has_cr, fetch_campaigns=fetch)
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
