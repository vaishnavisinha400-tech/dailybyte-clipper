"""Discord webhook notifications for pipeline status and alerts."""

from __future__ import annotations

import logging
from typing import Any

import requests

logger = logging.getLogger(__name__)


class DiscordNotifier:
    def __init__(self, webhook_url: str) -> None:
        self.webhook_url = webhook_url.strip()

    def send(
        self,
        title: str,
        description: str,
        *,
        color: int = 0x5865F2,
        fields: list[dict[str, Any]] | None = None,
    ) -> bool:
        if not self.webhook_url:
            logger.info("[Discord disabled] %s: %s", title, description)
            return False

        embed: dict[str, Any] = {
            "title": title,
            "description": description,
            "color": color,
        }
        if fields:
            embed["fields"] = fields

        try:
            resp = requests.post(
                self.webhook_url,
                json={"embeds": [embed]},
                timeout=15,
            )
            resp.raise_for_status()
            return True
        except requests.RequestException as exc:
            logger.warning("Failed to send Discord notification: %s", exc)
            return False

    def notify_success(
        self,
        *,
        campaign_title: str,
        hook_title: str,
        reel_permalink: str,
        submitted: bool,
        rpm_label: str,
    ) -> None:
        self.send(
            title="New Reel Published & Submitted" if submitted else "New Reel Published (Submit Pending)",
            description=f"**{hook_title}**",
            color=0x2ECC71 if submitted else 0xF1C40F,
            fields=[
                {"name": "Campaign", "value": campaign_title, "inline": True},
                {"name": "RPM", "value": rpm_label, "inline": True},
                {"name": "Instagram Reel", "value": reel_permalink or "N/A", "inline": False},
                {
                    "name": "Content Rewards",
                    "value": "Submitted automatically" if submitted else "Needs manual submission",
                    "inline": False,
                },
            ],
        )

    def notify_warning(self, title: str, message: str) -> None:
        self.send(title=title, description=message, color=0xF39C12)

    def notify_error(self, title: str, message: str) -> None:
        self.send(title=title, description=message, color=0xE74C3C)
