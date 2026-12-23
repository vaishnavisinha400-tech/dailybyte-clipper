"""Main orchestrator for the cloud clipping automation pipeline."""

from __future__ import annotations

import argparse
import logging
import os
import re
import subprocess
import uuid
from pathlib import Path
from urllib.parse import urlsplit

try:
    from dotenv import load_dotenv
except ImportError:  # dotenv is optional for GitHub Actions and test environments
    def load_dotenv(*args, **kwargs) -> bool:
        return False

from cloud_clipper.ai_analyzer import (
    _determine_niche_category,
    select_viral_clip,
    transcribe_with_groq,
)
from cloud_clipper.config import Config
import asyncio

from cloud_clipper.content_rewards import (
    ContentRewardsClient,
    ManualCheckRequiredError,
    select_target_campaign,
    SessionExpiredError,
)
from cloud_clipper.cr_auth import (
    AuthenticationBlockedError,
    ContentRewardsAuthManager,
    SessionValidationError,
)
from cloud_clipper.downloader import (
    ResolvedSource,
    SourceResolutionError,
    download_source,
    resolve_source_videos,
    source_adapter,
)
from cloud_clipper.gdrive_source import (
    DriveVideoItem,
    build_drive_service,
    download_drive_video,
    list_drive_videos_recursive,
)
from cloud_clipper.instagram_publisher import InstagramPublisher
from cloud_clipper.notifier import DiscordNotifier
from cloud_clipper.state import PipelineState
from cloud_clipper.storage_github import GitHubReleaseStorage
from cloud_clipper.video_editor import render_vertical_reel

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("cloud_clipper")


def _source_host_label(url: str) -> str:
    """Return a source host for logs without query strings or embedded credentials."""
    return urlsplit(url).hostname or "unknown host"


def _verify_reel_live(reel_permalink: str, timeout: int = 15) -> bool:
    """Verify the Reel URL is live and accessible."""
    try:
        import requests
        resp = requests.head(reel_permalink, timeout=timeout, allow_redirects=True)
        if resp.status_code == 200:
            # Check if the response URL is not truncated (contains the full reel ID)
            final_url = str(resp.url)
            if "/reel/" in final_url and len(final_url) > len("https://www.instagram.com/reel/"):
                return True
        return False
    except Exception as e:
        logger.warning("Reel verification failed: %s", e)
        return False


def _submit_with_retry(cr_client: ContentRewardsClient, campaign_id: str, reel_url: str, max_retries: int = 3, backoff_seconds: int = 60) -> bool:
    """Submit clip with retry logic for transient Instagram propagation errors."""
    import time

    for attempt in range(1, max_retries + 1):
        try:
            return cr_client.submit_clip(campaign_id, reel_url)
        except Exception as exc:
            error_text = str(exc).lower()
            # Check for transient "couldn't read from platform" type errors
            is_transient = any(
                keyword in error_text
                for keyword in [
                    "couldn't read from platform",
                    "could not read from platform",
                    "unable to read",
                    "platform error",
                    "instagram propagation",
                    "temporarily unavailable",
                    "try again",
                ]
            )

            if is_transient and attempt < max_retries:
                logger.warning(
                    "Transient submission error (attempt %d/%d): %s. Retrying in %ds...",
                    attempt, max_retries, exc, backoff_seconds
                )
                time.sleep(backoff_seconds)
                continue
            raise


def _try_resolve_gdrive_candidates(folder_id: str) -> tuple[list[tuple[str, ResolvedSource]], dict[str, tuple[object, DriveVideoItem]]]:
    """Discover Drive videos recursively (including shortcuts); returns empty on failure."""
    if not folder_id.strip() or not os.environ.get("GDRIVE_SERVICE_ACCOUNT_JSON", "").strip():
        return [], {}
    try:
        service = build_drive_service()
        items = list_drive_videos_recursive(service, folder_id.strip())
    except Exception as exc:  # noqa: BLE001 - fall back cleanly to yt-dlp/campaign sources
        logger.warning("Google Drive discovery failed (%s); falling back to campaign sources", type(exc).__name__)
        return [], {}
    pool: list[tuple[str, ResolvedSource]] = []
    by_id: dict[str, tuple[object, DriveVideoItem]] = {}
    for item in items:
        gdrive_url = f"https://drive.google.com/file/d/{item.file_id}/view"
        resolved = ResolvedSource(
            video_id=item.file_id,
            title=item.path_trail or item.name,
            url=gdrive_url,
            duration_seconds=None,
        )
        pool.append((gdrive_url, resolved))
        by_id[item.file_id] = (service, item)
    logger.info("Discovered %d Google Drive video candidate(s) from folder %s", len(pool), folder_id.strip())
    return pool, by_id


def _source_resolution_error_label(exc: Exception) -> str:
    """Summarize downloader failures using a small safe allowlist of diagnostics."""
    if isinstance(exc, SourceResolutionError):
        return str(exc)
    if not isinstance(exc, subprocess.CalledProcessError):
        return type(exc).__name__

    stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else str(exc.stderr or "")
    stderr_lower = stderr.lower()
    if "http error 403" in stderr_lower or "http error 401" in stderr_lower:
        reason = "HTTP access denied"
    elif "http error 429" in stderr_lower:
        reason = "HTTP rate limited"
    elif "sign in to confirm" in stderr_lower or "confirm you’re not a bot" in stderr_lower:
        reason = "platform login or anti-bot challenge"
    elif "unsupported url" in stderr_lower:
        reason = "unsupported source URL"
    elif "video unavailable" in stderr_lower or "private video" in stderr_lower:
        reason = "video unavailable or private"
    elif "http error" in stderr_lower:
        reason = "HTTP request failed"
    else:
        reason = "source resolution failed"
    return f"yt-dlp exit {exc.returncode}: {reason}"


_YT_AUTH_RE = re.compile(
    r"sign in to confirm"
    r"|confirm you.{0,3}re not a bot"
    r"|cookies? (?:may have )?expired"
    r"|login or anti-bot"
)


def _exception_error_text(exc: BaseException) -> str:
    """Collect exception messages, causes, and subprocess stderr for keyword checks."""
    parts: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        parts.append(str(current))
        stderr = getattr(current, "stderr", None)
        if isinstance(stderr, bytes):
            stderr = stderr.decode(errors="replace")
        if stderr:
            parts.append(str(stderr))
        current = current.__cause__ or current.__context__
    return "\n".join(parts)


def _make_youtube_auth_warn_handler(notifier: DiscordNotifier, config: Config):
    """Return a handler that warns on Discord at most once per run.

    Fires only when a YouTube source fails with an auth/bot-check error while
    YT_COOKIES was provided; never includes cookie material or URLs with query
    strings in the notification.
    """
    warned = False

    def handle(source_url: str, exc: BaseException) -> None:
        nonlocal warned
        if warned or _source_host_label(source_url) != "www.youtube.com":
            return
        if not os.environ.get("YT_COOKIES", "").strip():
            return
        if not _YT_AUTH_RE.search(_exception_error_text(exc).lower()):
            return
        warned = True
        logger.warning(
            "YouTube authentication failed despite configured YT_COOKIES; notifying Discord"
        )
        notifier.notify_warning(
            "YouTube cookies may have expired",
            "\u26a0\ufe0f YouTube cookies may have expired \u2014 re-export YT_COOKIES to restore YouTube sources",
        )

    return handle



def _format_alert_campaign_label(campaign, campaign_source: str) -> str:
    title = (getattr(campaign, "title", "") or "").strip()
    cid = (getattr(campaign, "id", "") or "").strip()
    src = (campaign_source or "").strip().lower()
    if src in ("fallback", "pinned_fallback", "unverified"):
        suffix = f" ({cid})" if cid else ""
        return f"Unverified / Fallback{suffix}"
    return title or cid or "Unassigned Campaign"

def run_pipeline(config: Config) -> int:
    notifier = DiscordNotifier(config.discord_webhook_url)
    warn_youtube_auth = _make_youtube_auth_warn_handler(notifier, config)
    state = PipelineState.load(config.state_path)

    posts_today = state.posts_today()
    logger.info(
        "Pipeline start: dry_run=%s, posts_today=%d, daily_limit=%d, niche_keywords=%d",
        config.dry_run,
        posts_today,
        config.max_posts_per_day,
        len(config.niche_keywords),
    )

    if posts_today >= config.max_posts_per_day:
        logger.info(
            "Daily limit reached (%d/%d posts today). Skipping.",
            state.posts_today(),
            config.max_posts_per_day,
        )
        return 0

    # Initialize Content Rewards auth manager
    auth_manager = ContentRewardsAuthManager(
        cookie_secret=config.content_rewards_cookie or None,
        state_path=config.content_rewards_state_path,
        base_url=config.content_rewards_base_url,
    )

    # Get valid session if credentials are available; otherwise proceed without auto-submission
    session_data = None
    if config.content_rewards_cookie:
        try:
            session_data = asyncio.run(auth_manager.get_valid_session())
            logger.info("Content Rewards session validated successfully")
        except (SessionValidationError, AuthenticationBlockedError) as exc:
            logger.error("Content Rewards auth error: %s", exc)
            # If we can't get a valid session, proceed without auto-submission
            # The user will need to manually submit within 30 minutes
            notifier.notify_error(
                "Content Rewards Action Needed",
                str(exc),
            )
    else:
        logger.info("No Content Rewards credentials configured; proceeding without auto-submission")

    cr_client = ContentRewardsClient(
        config.content_rewards_base_url,
        cookie="",
        bearer="",
        campaigns_endpoint=config.content_rewards_campaigns_endpoint,
        submit_endpoint=config.content_rewards_submit_endpoint,
    )
    # Update client with valid auth headers if we have a session
    if session_data:
        cr_client.update_auth(headers=session_data.headers)

    try:
        campaigns = cr_client.fetch_active_campaigns()
        logger.info("Fetched %d campaign records from Content Rewards", len(campaigns))
    except (SessionExpiredError, ManualCheckRequiredError) as exc:
        logger.error("Content Rewards auth/check error: %s; proceeding with fallback", exc)
        notifier.notify_error("Content Rewards Action Needed", str(exc))
        campaigns = []
    except Exception as exc:
        if not config.fallback_campaign_tjr:
            logger.exception("Failed to fetch Content Rewards campaigns")
            notifier.notify_error("Content Rewards Fetch Error", str(exc))
            return 1
        logger.warning(
            "Campaign discovery failed (%s); trying configured pinned campaign fallback",
            type(exc).__name__,
        )
        campaigns = []

    selected_campaign, campaign_source = select_target_campaign(
        campaigns,
        target_name=config.target_campaign_name,
        target_id=config.target_campaign_id,
        fallback_enabled=config.fallback_campaign_tjr,
        fallback_source_urls=config.target_campaign_source_urls,
        fallback_rpm_usd=config.target_campaign_rpm_usd,
    )
    if not selected_campaign:
        msg = (
            f"Target campaign '{config.target_campaign_name or config.target_campaign_id or 'default'}' is unavailable, ineligible, "
            "or has no budget; skipping post."
        )
        logger.info(msg)
        notifier.notify_warning("Pinned Campaign Unavailable", msg)
        return 0

    # Guard: skip closed/ended/inactive campaigns
    if selected_campaign.status != "active":
        msg = (
            f"Campaign '{_format_alert_campaign_label(selected_campaign, campaign_source)}' (id={selected_campaign.id}) is "
            f"not active (status={selected_campaign.status}); skipping render/publish/submit."
        )
        logger.info(msg)
        notifier.notify_warning("Campaign Inactive", msg)
        return 0

    logger.info(
        "Evaluating pinned campaign %s via %s source (%d candidate source URLs)",
        selected_campaign.title,
        campaign_source,
        len(selected_campaign.source_urls),
    )
    selected_source_url = None
    selected_resolved: ResolvedSource | None = None
    gdrive_folder_id = os.environ.get("GDRIVE_SOURCE_FOLDER_ID", "").strip()
    candidate_pool, gdrive_items_by_id = _try_resolve_gdrive_candidates(gdrive_folder_id)
    if candidate_pool:
        selected_source_url, selected_resolved = candidate_pool[0]
    for src_url in ( [] if candidate_pool else selected_campaign.source_urls ):
        try:
            candidates = resolve_source_videos(
                src_url,
                min_duration_seconds=config.min_source_video_seconds,
                max_duration_seconds=config.max_source_duration_seconds,
            )
        except Exception as exc:
            logger.warning(
                "Could not resolve campaign source on %s (%s)",
                _source_host_label(src_url),
                _source_resolution_error_label(exc),
            )
            warn_youtube_auth(src_url, exc)
            continue

        logger.info(
            "Resolved %d candidate source video(s) from %s",
            len(candidates),
            _source_host_label(src_url),
        )
        for candidate in candidates:
            if state.has_processed_source(candidate.video_id):
                logger.info(
                    "Skipping already-processed source %s (%s) for campaign %s",
                    candidate.video_id,
                    candidate.title,
                    selected_campaign.id,
                )
                continue
            candidate_pool.append((src_url, candidate))
            if selected_resolved is None:
                selected_resolved = candidate
                selected_source_url = src_url

    if not selected_resolved or not selected_source_url:
        msg = f"No unprocessed source video could be resolved for pinned campaign '{_format_alert_campaign_label(selected_campaign, campaign_source)}'."
        logger.info(msg)
        notifier.notify_warning("No New Source Videos", msg)
        return 0

    work_dir = Path(config.work_dir)
    if config.dry_run:
        duration_label = (
            f"{selected_resolved.duration_seconds}s"
            if selected_resolved.duration_seconds is not None
            else "unknown duration"
        )
        logger.info(
            "[DRY RUN] Would process source %s '%s' (%s) on %s for campaign '%s' (%s, selected via %s source); no download, render, publish, submission, or state mutation performed",
            selected_resolved.video_id,
            selected_resolved.title,
            duration_label,
            _source_host_label(selected_resolved.url),
            selected_campaign.title,
            selected_campaign.rpm_label,
            campaign_source,
        )
        return 0

    niche_category = _determine_niche_category(
        selected_campaign.required_hashtags,
        [*selected_campaign.niche_tags, selected_campaign.title, selected_campaign.description],
    )
    logger.info("Campaign category for clip selection: %s", niche_category)
    logger.info(
        "Downloading source %s via the %s extraction path",
        selected_resolved.video_id,
        source_adapter(selected_resolved.url),
    )

    pool_index = next(
        index
        for index, (url, resolved) in enumerate(candidate_pool)
        if url == selected_source_url and resolved is selected_resolved
    )
    pending = candidate_pool[pool_index:]
    downloaded = None
    downloaded_source_url = selected_source_url
    while pending and downloaded is None:
        pending_source_url, candidate = pending.pop(0)
        downloaded_source_url = pending_source_url
        try:
            if candidate.video_id in gdrive_items_by_id:
                gdrive_service, gdrive_item = gdrive_items_by_id[candidate.video_id]
                downloaded = download_drive_video(gdrive_service, gdrive_item, work_dir)
            else:
                downloaded = download_source(
                    pending_source_url,
                    work_dir,
                    max_duration_seconds=config.max_source_duration_seconds,
                    resolved=candidate,
                )
        except Exception as exc:
            warn_youtube_auth(pending_source_url, exc)
            if not pending:
                logger.error(
                    "Could not download source %s (%s)",
                    candidate.video_id,
                    _source_resolution_error_label(exc),
                )
                raise
            logger.warning(
                "Could not download source %s (%s); trying the next candidate",
                candidate.video_id,
                _source_resolution_error_label(exc),
            )

    if downloaded is not None and downloaded_source_url != selected_source_url:
        logger.info(
            "Fell back to a different campaign source (%s) after the primary host was unavailable",
            _source_host_label(downloaded_source_url),
        )

    logger.info("Source downloaded: %s (%s)", downloaded.title, downloaded.source_id)
    words = transcribe_with_groq(downloaded.audio_path, config.groq_api_key)

    plan = select_viral_clip(
        words,
        source_title=downloaded.title,
        required_hashtags=selected_campaign.required_hashtags,
        min_sec=config.min_clip_seconds,
        max_sec=config.max_clip_seconds,
        gemini_api_key=config.gemini_api_key,
        gemini_model=config.gemini_model,
        groq_api_key=config.groq_api_key,
        niche_category=niche_category,
    )

    reel_path = work_dir / f"reel_{downloaded.source_id}_{uuid.uuid4().hex[:6]}.mp4"
    logger.info("Rendering selected clip (%s) to %s", niche_category, reel_path)
    render_vertical_reel(
        downloaded.video_path,
        plan,
        reel_path,
        watermark_url=selected_campaign.watermark_url,
    )

    storage = GitHubReleaseStorage(
        repo=config.github_repository,
        token=config.github_token,
    )
    tag_name = f"temp-reel-{downloaded.source_id}-{uuid.uuid4().hex[:6]}"
    public_video_url, release_id, _ = storage.upload_mp4(reel_path, tag_name)
    logger.info("Temporary Reel hosted in GitHub Release %s", tag_name)

    publisher = InstagramPublisher(
        ig_user_id=config.ig_user_id,
        access_token=config.ig_access_token,
        graph_version=config.ig_graph_version,
    )
    try:
        logger.info("Publishing Reel to Instagram")
        reel_permalink = publisher.publish_reel(
            video_url=public_video_url,
            caption=plan.instagram_caption,
        )
    finally:
        try:
            storage.delete_release(release_id, tag_name)
        except Exception as cleanup_exc:
            logger.warning("Failed to delete temporary GitHub Release %s: %s", tag_name, cleanup_exc)

    submitted = False
    # Verify Reel is live before submitting
    logger.info("Verifying Reel is live at %s", reel_permalink)
    if not _verify_reel_live(reel_permalink):
        logger.warning("Reel verification failed - URL may not be accessible yet")
        if config.discord_webhook_url:
            notifier.notify_warning(
                "Reel Verification Failed",
                f"Reel published at {reel_permalink} for campaign '{_format_alert_campaign_label(selected_campaign, campaign_source)}', but verification failed. "
                f"Will attempt submission anyway.",
            )

    try:
        logger.info("Submitting published Reel to campaign %s", selected_campaign.id)
        submitted = _submit_with_retry(cr_client, selected_campaign.id, reel_permalink)
    except (SessionExpiredError, ManualCheckRequiredError) as exc:
        logger.error("Content Rewards auth error during submission: %s", exc)
        # Try to refresh auth and retry once
        try:
            logger.info("Attempting to refresh Content Rewards session and retry...")
            session_data = asyncio.run(auth_manager.get_valid_session())
            cr_client.update_auth(headers=session_data.headers)
            submitted = _submit_with_retry(cr_client, selected_campaign.id, reel_permalink)
        except (SessionValidationError, AuthenticationBlockedError, SessionExpiredError, ManualCheckRequiredError) as retry_exc:
            notifier.notify_error(
                "Manual Content Rewards Submission Needed",
                f"Reel published at {reel_permalink}, but auto-submit failed: {retry_exc}",
            )
            if config.discord_webhook_url:
                notifier.notify_error(
                    "Content Rewards Submission Failed",
                    f"Reel published at {reel_permalink} for campaign '{_format_alert_campaign_label(selected_campaign, campaign_source)}'. Auto-submit failed: {retry_exc}. "
                    f"Please manually submit within 30 minutes at the Content Rewards dashboard.",
                )
    except Exception as exc:
        logger.warning("Auto-submit failed: %s", exc)
        # Alert on Discord when submission fails unexpectedly
        if config.discord_webhook_url:
            notifier.notify_error(
                "Content Rewards Submission Failed",
                f"Reel published at {reel_permalink} for campaign '{_format_alert_campaign_label(selected_campaign, campaign_source)}'. "
                f"Auto-submit raised unexpected error: {exc}. Please manually submit within 30 minutes.",
            )

    state.record_post(
        source_id=downloaded.source_id,
        campaign_id=selected_campaign.id,
        campaign_title=selected_campaign.title,
        reel_permalink=reel_permalink,
        submitted=submitted,
    )
    state.save(config.state_path)

    notifier.notify_success(
        campaign_title=selected_campaign.title,
        hook_title=plan.hook_title,
        reel_permalink=reel_permalink,
        submitted=submitted,
        rpm_label=selected_campaign.rpm_label,
    )
    return 0


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Cloud clipping automation for @thedailybyte__")
    parser.add_argument("--dry-run", action="store_true", help="Discover campaign without rendering/posting")
    args = parser.parse_args()

    cfg = Config()
    if args.dry_run:
        cfg = Config(dry_run=True)
    return run_pipeline(cfg)


if __name__ == "__main__":
    raise SystemExit(main())
