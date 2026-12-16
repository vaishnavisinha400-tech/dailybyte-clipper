"""Authenticated Content Rewards client for campaign discovery and Reel submission."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

import requests

logger = logging.getLogger(__name__)


class SessionExpiredError(RuntimeError):
    """Raised when Content Rewards authentication has expired."""


class ManualCheckRequiredError(RuntimeError):
    """Raised when Content Rewards returns a challenge or requires manual action."""


@dataclass
class Campaign:
    id: str
    title: str
    description: str
    niche_tags: list[str]
    rpm_usd: float
    remaining_budget_usd: float
    source_urls: list[str] = field(default_factory=list)
    required_hashtags: list[str] = field(default_factory=list)
    watermark_url: str | None = None
    platforms: list[str] = field(default_factory=list)

    @property
    def rpm_label(self) -> str:
        return f"${self.rpm_usd:.2f} / 1k views"


def matches_niche(campaign: Campaign, niche_keywords: list[str]) -> bool:
    """Match campaign against niche keywords.

    Supports case-insensitive single terms and multi-word phrases, matching only
    complete normalized terms across title, description, tags, and hashtags.
    """
    haystack = re.sub(
        r"[^a-z0-9]+", " ",
        " ".join([
            campaign.title,
            campaign.description,
            " ".join(campaign.niche_tags),
            " ".join(campaign.required_hashtags),
        ]).lower(),
    ).strip()
    padded_haystack = f" {haystack} "
    return any(
        keyword
        and f" {re.sub(r'[^a-z0-9]+', ' ', keyword.lower()).strip()} " in padded_haystack
        for keyword in niche_keywords
    )


def accepts_instagram(campaign: Campaign) -> bool:
    if not campaign.platforms:
        return True
    normalized = {p.lower() for p in campaign.platforms}
    return any("insta" in p or "ig" == p or "reels" in p for p in normalized)


def rank_campaigns(campaigns: list[Campaign]) -> list[Campaign]:
    return sorted(
        campaigns,
        key=lambda c: (c.rpm_usd, c.remaining_budget_usd),
        reverse=True,
    )


class ContentRewardsClient:
    """Thin authenticated HTTP client for Content Rewards.

    Note: Content Rewards does not publish a public OAuth API for clipping bots.
    This client uses your own authenticated session cookie or bearer token stored
    in GitHub Secrets. If the session expires or an anti-bot challenge appears,
    it stops and notifies you on Discord rather than attempting any bypass.
    """

    def __init__(
        self,
        base_url: str,
        *,
        cookie: str = "",
        bearer: str = "",
        timeout: int = 25,
        campaigns_endpoint: str = "",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.campaigns_endpoint = campaigns_endpoint.strip() if campaigns_endpoint else ""
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Accept": "application/json",
                "User-Agent": "CloudClipper/1.0 (+https://github.com)",
            }
        )
        if cookie:
            self.session.headers["Cookie"] = cookie
        if bearer:
            self.session.headers["Authorization"] = f"Bearer {bearer}"

    def _check_response(self, resp: requests.Response) -> Any:
        if resp.status_code in (401, 403):
            raise SessionExpiredError(
                f"Content Rewards auth failed (HTTP {resp.status_code}). Refresh CONTENT_REWARDS_COOKIE / BEARER."
            )
        content_type = resp.headers.get("content-type", "").lower()
        if "text/html" in content_type:
            text_lower = resp.text.lower()
            if "captcha" in text_lower or "verify you are human" in text_lower or "cloudflare" in text_lower:
                raise ManualCheckRequiredError(
                    "Content Rewards returned a human-verification page. Please log in manually and refresh secrets."
                )
            raise SessionExpiredError(
                "Content Rewards returned HTML instead of JSON (likely redirected to login)."
            )
        resp.raise_for_status()
        return resp.json()

    def fetch_active_campaigns(self) -> list[Campaign]:
        if not (
            self.session.headers.get("Cookie")
            or self.session.headers.get("Authorization")
        ):
            raise SessionExpiredError(
                "Missing CONTENT_REWARDS_COOKIE and CONTENT_REWARDS_BEARER."
            )

        # Build endpoint list: custom endpoint first, then common fallbacks
        endpoints = []
        if self.campaigns_endpoint:
            endpoints.append(self.campaigns_endpoint)
        # Common API paths used by Content Rewards / Whop-backed portals;
        # adjust CONTENT_REWARDS_CAMPAIGNS_ENDPOINT if your portal path differs.
        endpoints.extend([
            f"{self.base_url}/api/campaigns?status=active",
            f"{self.base_url}/api/v1/campaigns?status=active",
        ])

        last_exc: Exception | None = None
        last_status: int | None = None
        payload: Any = None
        for url in endpoints:
            try:
                resp = self.session.get(url, timeout=self.timeout)
                if resp.status_code == 404:
                    last_status = resp.status_code
                    last_exc = RuntimeError("HTTP 404")
                    continue
                payload = self._check_response(resp)
                break
            except (SessionExpiredError, ManualCheckRequiredError):
                raise
            except requests.RequestException as exc:
                last_exc = exc
                last_status = getattr(getattr(exc, "response", None), "status_code", None)

        if payload is None:
            logger.error(
                "All %d Content Rewards campaign endpoint attempts failed (last HTTP status: %s)",
                len(endpoints),
                last_status if last_status is not None else "unavailable",
            )
            raise RuntimeError(
                "Could not fetch Content Rewards campaigns after trying configured endpoints. "
                "Check CONTENT_REWARDS_CAMPAIGNS_ENDPOINT and campaign API availability."
            ) from last_exc

        raw_items = (
            payload
            if isinstance(payload, list)
            else payload.get("campaigns")
            or payload.get("data")
            or payload.get("items")
            or []
        )

        campaigns: list[Campaign] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            budget = float(item.get("remaining_budget", item.get("remainingBudget", 0)) or 0)
            if budget <= 0:
                continue
            source_urls = item.get("source_urls") or item.get("sourceUrls") or []
            if isinstance(source_urls, str):
                source_urls = [source_urls]
            if not source_urls and item.get("source_url"):
                source_urls = [item["source_url"]]

            campaigns.append(
                Campaign(
                    id=str(item.get("id", "")),
                    title=str(item.get("title") or item.get("name") or "Untitled Campaign"),
                    description=str(item.get("description") or ""),
                    niche_tags=list(item.get("tags") or item.get("categories") or []),
                    rpm_usd=float(item.get("rpm", item.get("rate_per_1k", 0)) or 0),
                    remaining_budget_usd=budget,
                    source_urls=[str(u) for u in source_urls if u],
                    required_hashtags=list(item.get("required_hashtags") or item.get("hashtags") or []),
                    watermark_url=item.get("watermark_url") or item.get("watermarkUrl"),
                    platforms=list(item.get("platforms") or []),
                )
            )
        return campaigns

    def find_best_tech_campaigns(self, niche_keywords: list[str]) -> list[Campaign]:
        active = self.fetch_active_campaigns()
        logger.info("Fetched %d active campaigns", len(active))
        filtered = [
            c
            for c in active
            if matches_niche(c, niche_keywords)
            and accepts_instagram(c)
            and c.source_urls
        ]
        ranked = rank_campaigns(filtered)
        logger.info(
            "Campaign filtering: %d/%d matched niche, Instagram, budget, and source requirements",
            len(ranked),
            len(active),
        )
        return ranked

    def submit_clip(self, campaign_id: str, reel_url: str) -> bool:
        url = f"{self.base_url}/api/campaigns/{campaign_id}/submissions"
        resp = self.session.post(
            url,
            json={"platform": "instagram", "url": reel_url},
            timeout=self.timeout,
        )
        self._check_response(resp)
        logger.info("Submitted %s to campaign %s", reel_url, campaign_id)
        return True
