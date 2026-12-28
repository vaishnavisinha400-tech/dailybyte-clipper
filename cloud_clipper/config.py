"""Configuration for the cloud clipping automation pipeline."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _split_csv(value: str, default: list[str]) -> list[str]:
    if not value.strip():
        return default
    return [item.strip().lower() for item in value.split(",") if item.strip()]


def _split_list(value: str, default: list[str]) -> list[str]:
    if not value.strip():
        return default
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Config:
    # Niche & cadence
    niche_keywords: list[str] = field(
        default_factory=lambda: _split_csv(
            os.getenv("NICHE_KEYWORDS", ""),
            [
                # 1. Creator, Streamer & Growing YouTuber Clipping
                "ishowspeed", "streamer", "streamers", "clipping", "clips",
                "creator", "creators", "youtuber", "youtubers", "vlog", "irl",
                "podcast", "highlight", "highlights",
                # 2. Paid Movie Clip & Caption Campaigns
                "movie", "movies", "film", "films", "cinema", "trailer", "trailers",
                "captions", "caption", "captioning", "subtitle", "subtitles", "edit", "edits",
                "show", "shows", "series", "anime", "entertainment",
                # 3. Brand Promotions
                "brand", "brands", "brand promotion", "sponsored", "sponsor",
                "sponsorship", "sponsorships", "promo", "promos", "promotion", "promotions", "campaign", "product",
                "launch", "review", "ad", "ads",
                # 4. Streaming Platforms, Gamers & Gaming Promotions
                "gaming", "gamer", "gamers", "game", "games", "gameplay",
                "esports", "twitch", "youtube gaming", "kick", "streaming",
                "live", "livestream", "live streaming", "console", "pc gaming",
                # Existing terms (preserved)
                "tech", "ai", "artificial intelligence", "software", "coding",
                "startup", "saas", "developer", "llm", "gpt", "crypto",
                "finance", "business", "podcast",
            ],
        )
    )
    max_posts_per_day: int = int(os.getenv("MAX_POSTS_PER_DAY", "2"))
    min_clip_seconds: int = int(os.getenv("MIN_CLIP_SECONDS", "30"))
    max_clip_seconds: int = int(os.getenv("MAX_CLIP_SECONDS", "60"))
    max_source_duration_seconds: int = int(os.getenv("MAX_SOURCE_DURATION_SECONDS", "7200"))
    min_source_video_seconds: int = int(os.getenv("MIN_SOURCE_VIDEO_SECONDS", "120"))

    # State & working paths
    state_path: str = os.getenv("STATE_PATH", "data/state.json")
    work_dir: str = os.getenv("WORK_DIR", "/tmp/cloud_clipper")

    # Content Rewards
    content_rewards_base_url: str = os.getenv(
        "CONTENT_REWARDS_BASE_URL", "https://contentrewards.com"
    ).rstrip("/")
    content_rewards_cookie: str = os.getenv("CONTENT_REWARDS_COOKIE", "")
    content_rewards_bearer: str = os.getenv("CONTENT_REWARDS_BEARER", "")
    content_rewards_campaigns_endpoint: str = os.getenv("CONTENT_REWARDS_CAMPAIGNS_ENDPOINT", "")
    content_rewards_submit_endpoint: str = os.getenv("CONTENT_REWARDS_SUBMIT_ENDPOINT", "")
    content_rewards_state_path: str = os.getenv("CONTENT_REWARDS_STATE_PATH", "data/content-rewards-state.json")
    # Allow CI to inject pre-exported state JSON when CONTENT_REWARDS_COOKIE is masked
    content_rewards_state_json: str | None = os.getenv("CONTENT_REWARDS_STATE_JSON", None)

    # Pin processing to the joined TJR campaign; these non-secret values are
    # overridable in deployment environments without changing older settings.
    target_campaign_name: str = os.getenv(
        "TARGET_CAMPAIGN_NAME", ""
    ).strip()
    target_campaign_id: str = os.getenv(
        "TARGET_CAMPAIGN_ID", ""
    ).strip()
    fallback_campaign_tjr: bool = os.getenv(
        "FALLBACK_CAMPAIGN_TJR", "false"
    ).strip().lower() in ("1", "true", "yes")
    target_campaign_source_urls: list[str] = field(
        default_factory=lambda: _split_list(
            os.getenv("TARGET_CAMPAIGN_SOURCE_URLS", ""),
            [
                "https://www.youtube.com/@TJRTrades",
                "https://www.youtube.com/@TRichesTrades",
                "https://kick.com/tjr",
            ],
        )
    )
    target_campaign_rpm_usd: float = float(os.getenv("TARGET_CAMPAIGN_RPM_USD", "0.50"))

    # AI APIs (free tiers)
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()

    # GitHub Releases temporary hosting (auto-populated in GitHub Actions)
    github_repository: str = os.getenv("GITHUB_REPOSITORY", "")
    github_token: str = os.getenv("GITHUB_TOKEN", "")

    # Instagram Graph API
    ig_user_id: str = os.getenv("IG_USER_ID", "")
    ig_access_token: str = os.getenv("IG_ACCESS_TOKEN", "")
    ig_graph_version: str = os.getenv("IG_GRAPH_VERSION", "v21.0")

    # Notifications
    discord_webhook_url: str = os.getenv("DISCORD_WEBHOOK_URL", "")

    # Reliability (Phase 1)
    buffer_queue_path: str = os.getenv("BUFFER_QUEUE_PATH", "data/buffer_queue.json")
    ig_token_state_path: str = os.getenv("IG_TOKEN_STATE_PATH", "data/ig_token_state.json")
    slot_label: str = os.getenv("PIPELINE_SLOT", "").strip()  # e.g. "18:00"; auto-detected if empty
    prepare_buffer_count: int = int(os.getenv("PREPARE_BUFFER_COUNT", "0"))

    # Phases 2-4
    insights_path: str = os.getenv("INSIGHTS_PATH", "data/insights.json")
    pinned_comment: bool = os.getenv("PINNED_COMMENT", "true").strip().lower() in ("1", "true", "yes")
    # Ad disclosure appended to campaign captions (Content Rewards terms).
    # Set CAMPAIGN_DISCLOSURE="" to disable, or override the wording.
    campaign_disclosure: str = os.getenv("CAMPAIGN_DISCLOSURE", "#ad")
    yt_max_uploads_per_day: int = int(os.getenv("YT_MAX_UPLOADS_PER_DAY", "2"))

    # Execution mode
    dry_run: bool = os.getenv("DRY_RUN", "false").lower() in ("1", "true", "yes")