"""Main orchestrator for the cloud clipping automation pipeline."""

from __future__ import annotations

import argparse
import logging
import uuid
from pathlib import Path

from dotenv import load_dotenv

from cloud_clipper.ai_analyzer import select_viral_clip, transcribe_with_groq
from cloud_clipper.config import Config
from cloud_clipper.content_rewards import (
    ContentRewardsClient,
    ManualCheckRequiredError,
    SessionExpiredError,
)
from cloud_clipper.downloader import download_source, resolve_latest_video_url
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


def run_pipeline(config: Config) -> int:
    notifier = DiscordNotifier(config.discord_webhook_url)
    state = PipelineState.load(config.state_path)

    if state.posts_today() >= config.max_posts_per_day:
        logger.info(
            "Daily limit reached (%d/%d posts today). Skipping.",
            state.posts_today(),
            config.max_posts_per_day,
        )
        return 0

    cr_client = ContentRewardsClient(
        config.content_rewards_base_url,
        cookie=config.content_rewards_cookie,
        bearer=config.content_rewards_bearer,
        campaigns_endpoint=config.content_rewards_campaigns_endpoint,
    )

    try:
        campaigns = cr_client.find_best_tech_campaigns(config.niche_keywords)
    except (SessionExpiredError, ManualCheckRequiredError) as exc:
        logger.error("Content Rewards auth/check error: %s", exc)
        notifier.notify_error("Content Rewards Action Needed", str(exc))
        return 1
    except Exception as exc:
        logger.exception("Failed to fetch Content Rewards campaigns")
        notifier.notify_error("Content Rewards Fetch Error", str(exc))
        return 1

    if not campaigns:
        msg = (
            "No active Tech/AI/Business campaigns with remaining budget found on "
            "Content Rewards. Skipping post to keep @thedailybyte__ on-niche."
        )
        logger.info(msg)
        notifier.notify_warning("No Matching Tech/AI Campaigns", msg)
        return 0

    selected_campaign = None
    selected_source_url = None
    for camp in campaigns:
        for src_url in camp.source_urls:
            try:
                vid_id, _ = resolve_latest_video_url(src_url)
            except Exception as exc:
                logger.warning("Could not inspect %s: %s", src_url, exc)
                continue
            if not state.has_processed_source(vid_id):
                selected_campaign = camp
                selected_source_url = src_url
                break
        if selected_campaign:
            break

    if not selected_campaign or not selected_source_url:
        msg = "All source videos from active Tech/AI campaigns have already been clipped."
        logger.info(msg)
        notifier.notify_warning("No New Source Videos", msg)
        return 0

    work_dir = Path(config.work_dir)
    if config.dry_run:
        logger.info(
            "[DRY RUN] Would clip %s for campaign '%s' (%s)",
            selected_source_url,
            selected_campaign.title,
            selected_campaign.rpm_label,
        )
        return 0

    downloaded = download_source(
        selected_source_url,
        work_dir,
        max_duration_seconds=config.max_source_duration_seconds,
    )

    words = transcribe_with_groq(downloaded.audio_path, config.groq_api_key)
    plan = select_viral_clip(
        words,
        source_title=downloaded.title,
        required_hashtags=selected_campaign.required_hashtags,
        min_sec=config.min_clip_seconds,
        max_sec=config.max_clip_seconds,
        gemini_api_key=config.gemini_api_key,
        groq_api_key=config.groq_api_key,
    )

    reel_path = work_dir / f"reel_{downloaded.source_id}_{uuid.uuid4().hex[:6]}.mp4"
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

    publisher = InstagramPublisher(
        ig_user_id=config.ig_user_id,
        access_token=config.ig_access_token,
        graph_version=config.ig_graph_version,
    )
    try:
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
    try:
        submitted = cr_client.submit_clip(selected_campaign.id, reel_permalink)
    except (SessionExpiredError, ManualCheckRequiredError) as exc:
        notifier.notify_error(
            "Manual Content Rewards Submission Needed",
            f"Reel published at {reel_permalink}, but auto-submit failed: {exc}",
        )
    except Exception as exc:
        logger.warning("Auto-submit failed: %s", exc)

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
