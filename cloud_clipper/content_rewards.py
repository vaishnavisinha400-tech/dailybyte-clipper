"""Authenticated Content Rewards client for campaign discovery and Reel submission."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

logger = logging.getLogger(__name__)


class SessionExpiredError(RuntimeError):
    """Raised when Content Rewards authentication has expired."""


class ManualCheckRequiredError(RuntimeError):
    """Raised when Content Rewards returns a challenge or requires manual action."""


class EndpointNotFoundError(RuntimeError):
    """The configured/guessed API route does not exist (HTML or JSON 404).

    Distinct from an expired session: refreshing cookies cannot fix a
    wrong endpoint, and retrying other clips against it only burns
    their attempt budget.
    """


class SubmissionRejectedError(RuntimeError):
    """Content Rewards answered JSON but reported the submission as failed."""


def classify_html_response(status_code: int, final_url: str, text: str) -> str:
    """Classify an HTML response: challenge | unauthenticated | not_found | html.

    A login page means unauthenticated whatever the status handling claims;
    an HTML 404 from a guessed /api/... route means the route likely does
    not exist, which is not evidence the session expired.
    """
    lowered = (text or "").lower()
    path = re.sub(r"^https?://[^/]+", "", final_url or "").lower()
    if any(
        marker in lowered
        for marker in ("captcha", "verify you are human", "cloudflare", "challenge-platform")
    ):
        return "challenge"
    if "/login" in path or any(
        marker in lowered
        for marker in (
            "sign in to content rewards",
            "log in to content rewards",
            "login to content rewards",
            'name="password"',
            "enter the 6-digit code",
            "one-time code",
        )
    ):
        return "unauthenticated"
    if status_code == 404:
        return "not_found"
    return "html"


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
    pinned: bool = False
    schedule_enabled: bool = True
    days_of_week: list[int] = field(default_factory=list)
    time_slots: list[int] = field(default_factory=list)
    timezone_name: str = "Asia/Kolkata"
    clips_per_day: int = 1
    cr_id: str = ""  # real Content Rewards campaign UUID, if known
    disclosure: str = ""  # brief-required ad disclosure, e.g. "#ad" ("" = use config default)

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


# Permanently excluded campaigns (Vishu, 2026-12-28): GTA / Grand Theft Auto.
EXCLUDED_CAMPAIGN_KEYWORDS = ("gta", "grand theft auto", "grand theft")

def is_excluded_campaign(campaign: Campaign) -> bool:
    haystack = re.sub(r"[^a-z0-9]+", " ", " ".join([
        campaign.title, campaign.description,
        " ".join(campaign.niche_tags), " ".join(campaign.required_hashtags),
    ]).lower()).strip()
    padded = f" {haystack} "
    return any(f" {kw} " in padded for kw in EXCLUDED_CAMPAIGN_KEYWORDS)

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


def _parse_time_slot_hours(raw_slots: object) -> list[int]:
    """Parse schedule time_slots into local hours.

    Accepts numbers (18, 18.0) and strings ("18:00", "22:02", "18").
    Invalid entries are dropped; order is preserved, duplicates removed.
    """
    hours: list[int] = []
    for slot in raw_slots or []:  # type: ignore[union-attr]
        hour: int | None = None
        if isinstance(slot, bool):
            continue
        if isinstance(slot, (int, float)):
            hour = int(slot)
        elif isinstance(slot, str):
            match = re.fullmatch(r"\s*(\d{1,2})(?::(\d{2}))?\s*", slot)
            if match and (match.group(2) is None or int(match.group(2)) <= 59):
                hour = int(match.group(1))
        if hour is not None and 0 <= hour <= 23 and hour not in hours:
            hours.append(hour)
    return hours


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
        schedule = item.get("schedule") if isinstance(item.get("schedule"), dict) else {}
        raw_budget = item.get("remaining_budget", item.get("remainingBudget", item.get("remaining_budget_usd")))
        source_urls = [str(u).strip() for u in raw_sources if str(u).strip()]
        drive_url = str(rules.get("drive_url") or "").strip()
        if drive_url and drive_url not in source_urls:
            source_urls.append(drive_url)
        days_of_week = [int(d) for d in (schedule.get("days_of_week") or []) if isinstance(d, (int, float))]
        time_slots = _parse_time_slot_hours(schedule.get("time_slots"))
        _uuid_re = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
        _cr_match = None
        for _candidate in [str(item.get("brief_url") or ""), str(rules.get("brief_url") or "")] + source_urls:
            _cr_match = re.search(_uuid_re, _candidate)
            if _cr_match:
                break
        campaigns.append(
            Campaign(
                id=str(item.get("id", "")),
                cr_id=_cr_match.group(0) if _cr_match else "",
                title=str(item.get("title") or item.get("name") or "Untitled Campaign"),
                description=str(item.get("description") or rules.get("notes") or ""),
                niche_tags=list(item.get("tags") or item.get("categories") or []),
                rpm_usd=float(item.get("rpm", item.get("rate_per_1k", item.get("rpm_usd", 0))) or 0),
                remaining_budget_usd=float(raw_budget) if raw_budget is not None else 1.0,
                status="active",
                source_urls=source_urls,
                required_hashtags=list(item.get("required_hashtags") or item.get("hashtags") or []),
                watermark_url=item.get("watermark_url") or item.get("watermarkUrl"),
                platforms=list(item.get("platforms") or []),
                pinned=bool(item.get("pinned", False)),
                schedule_enabled=bool(schedule.get("enabled", True)),
                days_of_week=days_of_week,
                time_slots=time_slots,
                timezone_name=str(schedule.get("timezone") or "Asia/Kolkata"),
                clips_per_day=int(schedule.get("clips_per_day") or 1),
                disclosure=str(item.get("disclosure") or rules.get("disclosure") or ""),
            )
        )
    logger.info("Loaded %d active fallback campaigns from %s", len(campaigns), campaigns_path)
    return campaigns


def _resolve_tz(tz_name: str):
    try:
        return ZoneInfo(tz_name or "Asia/Kolkata")
    except ZoneInfoNotFoundError:
        if (tz_name or "").strip() in ("", "Asia/Kolkata", "Asia/Calcutta", "IST"):
            return timezone(timedelta(hours=5, minutes=30))
        return timezone.utc


def _schedule_sort_key(
    campaign: Campaign,
    *,
    now: datetime | None = None,
    posts_today_by_campaign: dict[str, int] | None = None,
) -> tuple[int, int, int, int, int, int, float, float]:
    """Rank campaigns by schedule fit, daily quota remaining, and value.

    Higher tuple values sort first (used with reverse=True).

    This key is only the fallback ordering (e.g. Sunday, when no
    campaign matches the weekday). Normal alternate-days rotation is
    applied in select_campaigns_for_run and ignores posts_today, so
    both daily slots keep the same campaign.
    """
    ref_now = now or datetime.now(timezone.utc)
    tz = _resolve_tz(campaign.timezone_name)
    local_now = ref_now.astimezone(tz) if ref_now.tzinfo else ref_now.replace(tzinfo=timezone.utc).astimezone(tz)

    posted_today = (posts_today_by_campaign or {}).get(campaign.id, 0)
    needs_post_today = 1 if posted_today < max(1, campaign.clips_per_day) else 0
    unposted_today = 1 if posted_today == 0 else 0

    day_matches = 1 if (not campaign.days_of_week or local_now.isoweekday() in campaign.days_of_week) else 0
    if campaign.time_slots:
        min_hour_diff = min(abs(local_now.hour - slot) for slot in campaign.time_slots)
        slot_matches = 1 if min_hour_diff <= 2 else 0
        slot_proximity = -min_hour_diff
    else:
        slot_matches = 1
        slot_proximity = 0

    enabled_flag = 1 if campaign.schedule_enabled else 0
    return (
        enabled_flag,
        day_matches,
        unposted_today,
        needs_post_today,
        slot_matches,
        slot_proximity,
        campaign.rpm_usd,
        campaign.remaining_budget_usd,
    )


def _order_alternate_days(
    campaigns: list[Campaign], *, now: datetime | None = None
) -> list[Campaign]:
    """Order eligible campaigns for Vishu's alternate-days rotation.

    One campaign serves both the 18:00 and 22:00 slots on a given day;
    the next day switches to the next eligible campaign. The pick is
    deterministic from the local date ordinal over the eligible list
    (stable campaign-id order, independent of posts_today), so both slots independently compute the
    same campaign and posts_today never causes a mid-day switch.

    Eligible here means schedule-enabled with an explicit weekday
    schedule matching today; budget/Instagram/source filtering has
    Campaigns without a weekday schedule keep their incoming order.
    already happened in select_campaigns_for_run. Remaining campaigns
    stay after the rotated pool as download-failure fallbacks. If no
    campaign matches today (e.g. Sunday in campaigns.json), the
    incoming schedule-fit ordering is kept unchanged as fallback.
    """
    if not campaigns:
        return campaigns
    ref_now = now or datetime.now(timezone.utc)
    tz = _resolve_tz(campaigns[0].timezone_name)
    local_now = (
        ref_now.astimezone(tz)
        if ref_now.tzinfo
        else ref_now.replace(tzinfo=timezone.utc).astimezone(tz)
    )
    pool = [
        c
        for c in campaigns
        if c.schedule_enabled
        and c.days_of_week
        and local_now.isoweekday() in c.days_of_week
    ]
    if not pool:
        return campaigns
    pool = sorted(pool, key=lambda c: c.id)
    start = local_now.date().toordinal() % len(pool)
    rotated = pool[start:] + pool[:start]
    rest = [c for c in campaigns if c not in pool]
    return rotated + rest


def select_campaigns_for_run(
    campaigns: list[Campaign],
    *,
    target_name: str = "",
    target_id: str = "",
    fallback_enabled: bool = False,
    fallback_source_urls: list[str] | None = None,
    fallback_rpm_usd: float = 0.5,
    now: datetime | None = None,
    posts_today_by_campaign: dict[str, int] | None = None,
) -> list[tuple[Campaign, str]]:
    """Return eligible campaigns ordered by target pinning or schedule fit."""
    campaigns = [
        c for c in campaigns
        if not is_excluded_campaign(c)
        and str(getattr(c, "status", "active")).lower() in ("active", "")
    ]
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
        ordered = sorted(
            target_matches,
            key=lambda c: _schedule_sort_key(
                c, now=now, posts_today_by_campaign=posts_today_by_campaign
            ),
            reverse=True,
        )
        eligible: list[tuple[Campaign, str]] = []
        for candidate in ordered:
            if candidate.remaining_budget_usd <= 0:
                logger.info("Campaign %s has no remaining budget", candidate.title)
                continue
            if not accepts_instagram(candidate):
                logger.info("Campaign %s does not accept Instagram", candidate.title)
                continue
            if not candidate.source_urls:
                candidate.source_urls = list(effective_fallback_urls)
                if not candidate.source_urls:
                    logger.warning("Campaign %s has no source URLs", candidate.title)
                    continue
                logger.info("Filled missing source URLs for campaign %s from configuration", candidate.title)
            eligible.append((candidate, "live"))
        if eligible:
            ordered_campaigns = _order_alternate_days(
                [c for c, _ in eligible], now=now
            )
            source_by_id = {id(c): src for c, src in eligible}
            return [(c, source_by_id[id(c)]) for c in ordered_campaigns]
        return []

    if not fallback_enabled:
        return []

    sources = list(effective_fallback_urls)
    if not sources:
        logger.warning("TJR campaign fallback disabled for this run: no fallback source URLs configured")
        return []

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
    return [(campaign, "fallback")]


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
    candidates = select_campaigns_for_run(
        campaigns,
        target_name=target_name,
        target_id=target_id,
        fallback_enabled=fallback_enabled,
        fallback_source_urls=fallback_source_urls,
        fallback_rpm_usd=fallback_rpm_usd,
    )
    if not candidates:
        return None, "none"
    chosen, source = candidates[0]
    if source == "live":
        logger.info("Using live pinned campaign %s (%s)", chosen.title, chosen.id)
    return chosen, source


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
        # "live" only when the campaigns API actually answered JSON;
        # "fallback_404" when local campaigns.json was substituted. Health
        # checks must never report fallback data as a valid session.
        self.last_campaigns_source = ""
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
        """Update session authentication headers (never blank out a cookie)."""
        if headers:
            self.session.headers.update(
                {k: v for k, v in headers.items() if v}
            )
        if cookie:
            self.session.headers["Cookie"] = cookie
        if bearer:
            self.session.headers["Authorization"] = f"Bearer {bearer}"

    def _check_response(self, resp: requests.Response, *, operation: str = "request") -> Any:
        status = int(getattr(resp, "status_code", 0) or 0)
        final_path = re.sub(r"^https?://[^/]+", "", str(getattr(resp, "url", "") or ""))
        content_type = resp.headers.get("content-type", "").lower()
        if status in (401, 403):
            raise SessionExpiredError(
                f"Content Rewards {operation} unauthenticated (HTTP {status}"
                f"{', ' + final_path if final_path else ''}). "
                "Refresh CONTENT_REWARDS_COOKIE / BEARER."
            )
        if "text/html" in content_type or (resp.text or "").lstrip().lower().startswith(
            ("<!doctype html", "<html")
        ):
            kind = classify_html_response(status, str(getattr(resp, "url", "") or ""), resp.text or "")
            detail = f"HTTP {status}{', ' + final_path if final_path else ''}"
            if kind == "challenge":
                raise ManualCheckRequiredError(
                    f"Content Rewards {operation} returned a human-verification page ({detail}). "
                    "Please log in manually and refresh secrets."
                )
            if kind == "unauthenticated":
                raise SessionExpiredError(
                    f"Content Rewards {operation} unauthenticated: login page returned ({detail}). "
                    "Refresh CONTENT_REWARDS_COOKIE / BEARER."
                )
            if kind == "not_found":
                raise EndpointNotFoundError(
                    f"Content Rewards {operation} endpoint not found ({detail}, HTML response). "
                    "The configured/guessed API route likely does not exist; "
                    "this is not proof the session expired. Capture the real "
                    "request from the Content Rewards web app and set "
                    "CONTENT_REWARDS_SUBMIT_ENDPOINT / CONTENT_REWARDS_CAMPAIGNS_ENDPOINT."
                )
            raise SessionExpiredError(
                f"Content Rewards {operation} returned HTML instead of JSON ({detail}); "
                "treating as unauthenticated until the real endpoint is captured."
            )
        if status == 404:
            raise EndpointNotFoundError(
                f"Content Rewards {operation} endpoint not found (HTTP 404"
                f"{', ' + final_path if final_path else ''})."
            )
        resp.raise_for_status()
        if status == 204 or not (resp.text or "").strip():
            return {}
        try:
            return resp.json()
        except ValueError as exc:
            raise SubmissionRejectedError(
                f"Content Rewards {operation} returned non-JSON (HTTP {status}, "
                f"content-type {content_type or 'unknown'})."
            ) from exc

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
                payload = self._check_response(resp, operation="campaigns fetch")
                break
            except EndpointNotFoundError as exc:
                last_status = 404
                last_exc = exc
                continue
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
                self.last_campaigns_source = "fallback_404"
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
                    disclosure=str(item.get("disclosure") or ""),
                    cr_id=str(item.get("id", ""))
                    if re.match(
                        r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$",
                        str(item.get("id", "")),
                    )
                    else "",
                )
            )
        self.last_campaigns_source = "live"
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
        # Same-origin browser headers: a cookie-authenticated POST from a
        # non-browser client is exactly what Origin/Referer CSRF checks
        # reject, while a GET campaigns probe sails through. Sending them
        # matches what the Content Rewards web app itself sends.
        resp = self.session.post(
            url,
            json={"platform": "instagram", "url": reel_url},
            headers={
                "Origin": self.base_url,
                "Referer": f"{self.base_url}/c/campaigns/{campaign_id}",
            },
            timeout=self.timeout,
        )
        payload = self._check_response(resp, operation="clip submission")
        if isinstance(payload, dict):
            error = payload.get("error") or payload.get("errors")
            if error or payload.get("success") is False or payload.get("ok") is False:
                raise SubmissionRejectedError(
                    f"Content Rewards rejected submission for campaign {campaign_id}: "
                    f"{str(error or payload.get('message') or 'success=false')[:200]}"
                )
        logger.info("Submitted %s to campaign %s", reel_url, campaign_id)
        return True
