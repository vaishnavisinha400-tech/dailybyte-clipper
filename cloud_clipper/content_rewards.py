"""Authenticated Content Rewards client for campaign discovery and Reel submission."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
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
    status: str = "active"  # "active", "closed", "ended"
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


_LEGACY_TJR_URL_MARKERS = ("@tjrtrades", "@trichestrades", "kick.com/tjr")


def _filter_legacy_tjr_urls(urls: list[str] | None, *, fallback_enabled: bool) -> list[str]:
    cleaned = [url.strip() for url in (urls or []) if url and url.strip()]
    if fallback_enabled:
        return cleaned
    filtered = [
        url
        for url in cleaned
        if not any(marker in url.lower() for marker in _LEGACY_TJR_URL_MARKERS)
    ]
    if len(filtered) != len(cleaned):
        logger.info("Ignoring legacy TJR/Kick TARGET_CAMPAIGN_SOURCE_URLS because FALLBACK_CAMPAIGN_TJR is disabled")
    return filtered


def _load_fallback_campaigns_from_json(path: Path | None = None) -> list[Campaign]:
    campaigns_path = path or (Path(__file__).resolve().parent.parent / "data" / "campaigns.json")
    try:
        data = json.loads(campaigns_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Failed to load fallback campaigns from %s: %s", campaigns_path, exc)
        return []

    raw_items = data.get("campaigns") if isinstance(data, dict) else []
    if not isinstance(raw_items, list):
        return []

    campaigns: list[Campaign] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        status = str(item.get("status") or "").strip().lower()
        if status != "active":
            continue
        raw_sources = item.get("sources") or item.get("source_urls") or item.get("sourceUrls") or []
        if isinstance(raw_sources, str):
            raw_sources = [raw_sources]
        rules = item.get("rules") if isinstance(item.get("rules"), dict) else {}
        raw_budget = item.get("remaining_budget", item.get("remainingBudget", item.get("remaining_budget_usd")))
        campaigns.append(
            Campaign(
                id=str(item.get("id", "")),
                title=str(item.get("title") or item.get("name") or "Untitled Campaign"),
                description=str(item.get("description") or rules.get("notes") or ""),
                niche_tags=list(item.get("tags") or item.get("categories") or []),
                rpm_usd=float(item.get("rpm", item.get("rate_per_1k", item.get("rpm_usd", 0))) or 0),
                remaining_budget_usd=float(raw_budget) if raw_budget is not None else 1.0,
                status="active",
                source_urls=[str(u).strip() for u in raw_sources if str(u).strip()],
                required_hashtags=list(item.get("required_hashtags") or item.get("hashtags") or []),
                watermark_url=item.get("watermark_url") or item.get("watermarkUrl"),
                platforms=list(item.get("platforms") or []),
            )
        )
    logger.info("Loaded %d active fallback campaigns from %s", len(campaigns), campaigns_path)
    return campaigns


def select_target_campaign(
    campaigns: list[Campaign],
    *,
    target_name: str,
    target_id: str = "",
    fallback_enabled: bool = True,
    fallback_source_urls: list[str] | None = None,
    fallback_rpm_usd: float = 0.5,
) -> tuple[Campaign | None, str]:
    """Pin selection to a configured campaign and safely construct its fallback.

    Returns the campaign and a source label ("live", "fallback", or "none").
    A live target with exhausted budget is never replaced by an assumed-active
    fallback.
    """
    effective_fallback_urls = _filter_legacy_tjr_urls(
        fallback_source_urls, fallback_enabled=fallback_enabled
    )
    target_id = target_id.strip()
    target_name_normalized = re.sub(r"[^a-z0-9]+", " ", target_name.lower()).strip()
    if not target_id and not target_name_normalized:
        target_matches = [c for c in campaigns if c.status == "active"]
    else:
        target_matches = [
            campaign
            for campaign in campaigns
            if (target_id and campaign.id == target_id)
            or (
                target_name_normalized
                and re.sub(r"[^a-z0-9]+", " ", campaign.title.lower()).strip()
                == target_name_normalized
            )
        ]
    if target_matches:
        live_campaign = rank_campaigns(target_matches)[0]
        if live_campaign.remaining_budget_usd <= 0:
            logger.info("Pinned live campaign %s has no remaining budget", live_campaign.title)
            return None, "none"
        if not accepts_instagram(live_campaign):
            logger.info("Pinned live campaign %s does not accept Instagram", live_campaign.title)
            return None, "none"
        if not live_campaign.source_urls:
            live_campaign.source_urls = list(effective_fallback_urls)
            if not live_campaign.source_urls:
                logger.warning("Pinned live campaign %s has no source URLs", live_campaign.title)
                return None, "none"
            logger.info("Filled missing source URLs for pinned live campaign %s from configuration", live_campaign.title)
        logger.info("Using live pinned campaign %s (%s)", live_campaign.title, live_campaign.id)
        return live_campaign, "live"

    if not fallback_enabled:
        return None, "none"

    sources = list(effective_fallback_urls)
    if not sources:
        logger.warning("TJR campaign fallback disabled for this run: no fallback source URLs configured")
        return None, "none"

    campaign = Campaign(
        id=target_id or "tjr-100k-clipping-fallback",
        title=target_name or "TJR $100,000 Clipping Campaign",
        description=(
            "Configured local fallback for the joined TJR clipping campaign. "
            "Live status and remaining budget were not confirmed."
        ),
        niche_tags=["TJR", "creator", "streamer", "clipping", "highlights"],
        rpm_usd=max(0.0, fallback_rpm_usd),
        remaining_budget_usd=0.0,
        source_urls=sources,
        required_hashtags=["#TJR", "#TJRClips"],
        platforms=["Instagram Reels"],
    )
    logger.warning(
        "Using configured campaign fallback %s (%s); live campaign status/budget is unverified",
        campaign.title,
        campaign.id,
    )
    return campaign, "fallback"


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
        submit_endpoint: str = "",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.campaigns_endpoint = campaigns_endpoint.strip() if campaigns_endpoint else ""
        self.submit_endpoint = submit_endpoint.strip() if submit_endpoint else ""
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

    def update_auth(self, *, cookie: str = "", bearer: str = "", headers: dict[str, str] | None = None) -> None:
        """Update session authentication headers."""
        if headers:
            self.session.headers.update(headers)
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
                "Missing CONTENT_REWARDS_COOKIE and CONTENT_REWARDS_BEARER. "
                "Set CONTENT_REWARDS_COOKIE or CONTENT_REWARDS_BEARER env vars, "
                "or ensure a saved state file exists at CONTENT_REWARDS_STATE_PATH."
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
            if last_status == 404:
                logger.warning(
                    "All %d Content Rewards campaign endpoints returned HTTP 404; falling back to data/campaigns.json",
                    len(endpoints),
                )
                return _load_fallback_campaigns_from_json()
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
        """Return matching eligible campaigns (kept for callers using the legacy API)."""
        active = self.fetch_active_campaigns()
        logger.info("Fetched %d active campaigns", len(active))
        filtered = [
            campaign
            for campaign in active
            if campaign.remaining_budget_usd > 0
            and matches_niche(campaign, niche_keywords)
            and accepts_instagram(campaign)
            and campaign.source_urls
        ]
        ranked = rank_campaigns(filtered)
        logger.info(
            "Campaign filtering: %d/%d matched niche, Instagram, budget, and source requirements",
            len(ranked),
            len(active),
        )
        return ranked

    def submit_clip(self, campaign_id: str, reel_url: str) -> bool:
        if self.submit_endpoint:
            url = self.submit_endpoint.rstrip("/")
            # Ensure the URL has the right format: base + /campaigns/{id}/submissions
            if not url.endswith("/campaigns/") and "/campaigns/" not in url:
                # If custom submit endpoint doesn't contain campaign path, construct it
                url = f"{url}/campaigns/{campaign_id}/submissions"
        else:
            url = f"{self.base_url}/api/campaigns/{campaign_id}/submissions"
        resp = self.session.post(
            url,
            json={"platform": "instagram", "url": reel_url},
            timeout=self.timeout,
        )
        self._check_response(resp)
        logger.info("Submitted %s to campaign %s", reel_url, campaign_id)
        return True
