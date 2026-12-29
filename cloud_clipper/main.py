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
    EndpointNotFoundError,
    ManualCheckRequiredError,
    _load_fallback_campaigns_from_json,
    select_campaigns_for_run,
    select_target_campaign,
    SessionExpiredError,
)
from cloud_clipper.cr_auth import (
    AuthenticationBlockedError,
    ContentRewardsAuthManager,
    SessionUnconfirmedError,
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
from cloud_clipper import buffer_queue
from cloud_clipper.insights import load_insights, winner_hook_examples
from cloud_clipper.phash import find_near_duplicate, frame_phash
from cloud_clipper.state import PipelineState
from cloud_clipper.storage_github import GitHubReleaseStorage
from cloud_clipper.video_editor import render_vertical_reel, select_cover_offset_ms
from cloud_clipper.youtube_uploader import upload_short, youtube_configured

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


def _overlay_background_audio(reel_path, work_dir):
    """Duck catalog background music under narration BEFORE upload/publish.

    Controlled by CLIP_MODE env (intense/classical/news/podcast/none).
    Any failure returns the original reel unchanged.
    """
    import json as _json, os as _os, random as _random, subprocess as _sp
    from pathlib import Path as _P
    mode = _os.environ.get("CLIP_MODE", "intense").strip().lower()
    if mode in ("", "none"):
        return reel_path
    catalog = _P(__file__).parent / "assets" / "music" / "catalog.json"
    try:
        tracks = _json.loads(catalog.read_text(encoding="utf-8")).get(mode, [])
        if not tracks:
            return reel_path
        track = _P(__file__).parent / _random.choice(tracks)
        if not track.exists():
            logger.warning("Background track missing: %s", track)
            return reel_path
        out = _P(work_dir) / (reel_path.stem + "_bgm.mp4")
        gain = _os.environ.get("DUCK_GAIN", "0.35")
        fc = (f"[1:a]aloop=loop=-1:size=2e+09,volume={gain}[bg];"
              "[bg][0:a]sidechaincompress=threshold=0.08:ratio=6:attack=20:release=250:makeup=1[ducked];"
              "[0:a][ducked]amix=inputs=2:duration=first:dropout_transition=2,loudnorm=I=-14:TP=-1.5:LRA=11[aout]")
        _sp.run(["ffmpeg","-y","-threads","2","-i",str(reel_path),"-i",str(track),
                 "-filter_complex",fc,"-map","0:v","-map","[aout]","-c:v","copy",
                 "-c:a","aac","-b:a","192k","-ar","48000","-ac","2",
                 "-movflags","+faststart",str(out)],
                check=True, capture_output=True, timeout=300)
        logger.info("Background audio (%s) mixed before publish -> %s", mode, out)
        return out
    except Exception as exc:
        logger.warning("Background audio overlay failed (%s); publishing original reel", type(exc).__name__)
        return reel_path

def ensure_disclosure(caption: str, campaign, config: Config) -> str:
    """Append the brief/config ad disclosure once (Content Rewards terms)."""
    disclosure = (getattr(campaign, "disclosure", "") or config.campaign_disclosure or "").strip()
    if not disclosure:
        return caption
    if disclosure.lower() in caption.lower():
        return caption
    return f"{caption.rstrip()}\n\n{disclosure}".strip()


def pinned_comment_question(hook_title: str, campaign_title: str = "") -> str:
    """A genuine discussion question for the pinned comment (no bait)."""
    hook = (hook_title or "").strip().rstrip(".!?")
    if hook:
        return f"\u201c{hook}\u201d \u2014 agree or disagree? Tell us why \U0001f447"
    return "What did you think of this one? Tell us below \U0001f447"


def _post_pinned_comment(config: Config, publisher, media_id: str, hook_title: str) -> None:
    """Best-effort pinned question comment; never fails the post."""
    if not config.pinned_comment or not media_id:
        return
    try:
        comment_id = publisher.post_comment(media_id, pinned_comment_question(hook_title))
        if comment_id:
            publisher.pin_comment(comment_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Pinned comment failed (non-fatal): %s", type(exc).__name__)


def _winner_examples(config: Config) -> list[str]:
    try:
        return winner_hook_examples(load_insights(config.insights_path))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Winner-hook load failed (%s); continuing without", type(exc).__name__)
        return []


def _youtube_cross_post(config: Config, state: PipelineState, reel_path, plan, caption: str) -> str:
    """Gated YouTube Shorts cross-post with a daily quota cap. Returns video id or ''."""
    if not youtube_configured():
        return ""
    from cloud_clipper.state import utc_today

    today = utc_today()
    uploaded_today = sum(
        1 for c in state.posted_clips
        if c.get("date") == today and c.get("youtube_video_id")
    )
    if uploaded_today >= config.yt_max_uploads_per_day:
        logger.info("YouTube daily upload cap reached (%d); skipping cross-post", uploaded_today)
        return ""
    return upload_short(Path(reel_path), title=plan.hook_title, description=caption) or ""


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


_GDRIVE_FOLDER_RE = re.compile(r"drive\.google\.com/drive/(?:u/\d+/)?folders/([A-Za-z0-9_-]+)")
_GDRIVE_FILE_RE = re.compile(r"drive\.google\.com/file/d/([A-Za-z0-9_-]+)")
_NON_VIDEO_SOURCE_HOSTS = (
    "contentrewards.com",
    "docs.google.com",
    "reachclipping.whop.site",
)


def _is_non_video_source_url(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if any(host == h or host.endswith(f".{h}") for h in _NON_VIDEO_SOURCE_HOSTS):
        return True
    if host.startswith("brief-") and "vectorclips.com" in host:
        return True
    return False


def _try_resolve_gdrive_file(file_id: str) -> tuple[list[tuple[str, ResolvedSource]], dict[str, tuple[object, DriveVideoItem]]]:
    """Build a single DriveVideoItem candidate for a direct Drive file URL."""
    if not file_id.strip() or not os.environ.get("GDRIVE_SERVICE_ACCOUNT_JSON", "").strip():
        return [], {}
    try:
        service = build_drive_service()
        meta = (
            service.files()
            .get(fileId=file_id.strip(), fields="id,name,mimeType,size", supportsAllDrives=True)
            .execute()
        )
        item = DriveVideoItem(
            file_id=meta.get("id", file_id.strip()),
            name=meta.get("name", f"{file_id.strip()}.mp4"),
            mime_type=meta.get("mimeType", "video/mp4"),
            path_trail=meta.get("name", file_id.strip()),
            size_bytes=int(meta["size"]) if meta.get("size") is not None else None,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Google Drive file lookup failed for %s (%s)", file_id, type(exc).__name__)
        return [], {}
    gdrive_url = f"https://drive.google.com/file/d/{item.file_id}/view"
    resolved = ResolvedSource(
        video_id=item.file_id,
        title=item.path_trail or item.name,
        url=gdrive_url,
        duration_seconds=None,
    )
    return [(gdrive_url, resolved)], {item.file_id: (service, item)}


def _collect_campaign_candidates(
    campaign,
    *,
    state: PipelineState,
    config: Config,
    warn_youtube_auth,
) -> tuple[list[tuple[str, ResolvedSource]], dict[str, tuple[object, DriveVideoItem]]]:
    """Resolve unprocessed video candidates from a campaign's own sources."""
    candidate_pool: list[tuple[str, ResolvedSource]] = []
    gdrive_items_by_id: dict[str, tuple[object, DriveVideoItem]] = {}
    seen_video_ids: set[str] = set()

    def _add_candidate(src_url: str, candidate: ResolvedSource) -> None:
        if candidate.video_id in seen_video_ids:
            return
        if state.has_processed_source(candidate.video_id):
            logger.info(
                "Skipping already-processed source %s (%s) for campaign %s",
                candidate.video_id,
                candidate.title,
                campaign.id,
            )
            return
        seen_video_ids.add(candidate.video_id)
        candidate_pool.append((src_url, candidate))

    for src_url in campaign.source_urls:
        if _is_non_video_source_url(src_url):
            logger.debug("Skipping non-video brief/campaign URL on %s", _source_host_label(src_url))
            continue

        folder_match = _GDRIVE_FOLDER_RE.search(src_url)
        if folder_match:
            g_pool, g_by_id = _try_resolve_gdrive_candidates(folder_match.group(1))
            gdrive_items_by_id.update(g_by_id)
            for g_url, g_cand in g_pool:
                _add_candidate(g_url, g_cand)
            continue

        file_match = _GDRIVE_FILE_RE.search(src_url)
        if file_match:
            g_pool, g_by_id = _try_resolve_gdrive_file(file_match.group(1))
            gdrive_items_by_id.update(g_by_id)
            for g_url, g_cand in g_pool:
                _add_candidate(g_url, g_cand)
            continue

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
            _add_candidate(src_url, candidate)

    return candidate_pool, gdrive_items_by_id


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


def _current_slot(config: Config) -> tuple[str, str]:
    """Return (IST date, slot label) for idempotency keys. Slots: 18:00/22:00 IST."""
    from datetime import datetime, timedelta, timezone

    ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    label = config.slot_label or ("18:00" if ist.hour < 20 else "22:00")
    return ist.strftime("%Y-%m-%d"), label


def _slot_key(config: Config, campaign_id: str) -> str:
    day, label = _current_slot(config)
    return f"{day}T{label}IST:{campaign_id}"


def _reconcile_pending_submissions(state, cr_client, config, notifier, *, now=None) -> None:
    """Retry actionable Content Rewards submissions, newest first.

    Same-day failures alert immediately (once per clip per IST day, so the
    18:00 and 22:00 runs do not spam). Endpoint/auth failures stop the
    batch: every remaining clip would fail the same way and only burn
    its attempt budget.
    """
    if config.dry_run or config.prepare_buffer_count:
        return
    from datetime import datetime as _dt, timedelta, timezone as _tz

    ref_now = now or _dt.now(_tz.utc)
    pending = state.pending_submissions(now=ref_now)
    if not pending:
        return
    logger.info(
        "Reconciling %d actionable pending Content Rewards submission(s), newest first",
        len(pending),
    )
    changed = False
    for clip in pending[:3]:
        cr_id = clip.get("cr_campaign_id") or clip.get("campaign_id", "")
        clip["submit_attempts"] = int(clip.get("submit_attempts", 0) or 0) + 1
        clip["last_submit_attempt_at"] = ref_now.isoformat()
        changed = True
        try:
            if _submit_with_retry(cr_client, cr_id, clip["reel_permalink"], max_retries=1):
                clip["last_submit_error"] = ""
                state.mark_submitted(clip["reel_permalink"])
                logger.info("Reconciled submission for %s", clip["reel_permalink"])
                continue
            raise RuntimeError("submit returned False")
        except Exception as exc:  # noqa: BLE001 - classified below
            clip["last_submit_error"] = f"{type(exc).__name__}: {exc}"[:300]
            logger.warning("Pending submission retry failed for %s: %s", clip["reel_permalink"], exc)
            # Same-day visibility without spam: one alert per clip per IST day.
            ist_day = (ref_now + timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")
            try:
                posted = _dt.fromisoformat(str(clip.get("timestamp", "")).replace("Z", "+00:00"))
                if posted.tzinfo is None:
                    posted = posted.replace(tzinfo=_tz.utc)
                age_hours = (ref_now - posted).total_seconds() / 3600
            except ValueError:
                age_hours = 999.0
            exhausted = int(clip["submit_attempts"]) >= 5
            if (age_hours <= 24 or exhausted) and clip.get("last_submit_alert_day") != ist_day:
                clip["last_submit_alert_day"] = ist_day
                notifier.notify_error(
                    "Content Rewards Submission Still Failing" if exhausted
                    else "Manual Content Rewards Submission Needed Today",
                    f"Reel {clip['reel_permalink']} could not be auto-submitted "
                    f"(attempt {clip['submit_attempts']}/5): {exc}. "
                    "Please submit manually in Content Rewards today; "
                    "auto-retry continues newest-first each slot.",
                )
            if isinstance(exc, (EndpointNotFoundError, SessionExpiredError, ManualCheckRequiredError)):
                logger.warning(
                    "Stopping submission reconciliation: %s affects every clip; "
                    "remaining attempt budgets preserved",
                    type(exc).__name__,
                )
                break
    if changed:
        state.save(config.state_path)


def _publish_buffered_clip(config, state, cr_client, notifier, *, reason: str) -> int | None:
    """Post a pre-rendered buffer clip when the fresh path fails.

    Returns 0 on success/skip, None when no buffer clip is available.
    """
    entry = buffer_queue.peek_ready(config.buffer_queue_path)
    if not entry:
        logger.warning("No ready buffer clip available (%s)", reason)
        return None
    slot_key = _slot_key(config, entry.get("campaign_id", "buffer"))
    existing = state.claim_slot(slot_key, campaign_id=entry.get("campaign_id", ""))
    if existing:
        logger.info("Slot %s already published (%s); skipping buffer post", slot_key, existing.get("reel_permalink"))
        buffer_queue.mark_consumed(config.buffer_queue_path, entry["video_url"])
        return 0
    state.save(config.state_path)
    logger.warning("Fresh path failed (%s); publishing buffer clip for campaign %s", reason, entry.get("campaign_title") or entry.get("campaign_id"))
    publisher = InstagramPublisher(
        ig_user_id=config.ig_user_id,
        access_token=config.ig_access_token,
        graph_version=config.ig_graph_version,
    )
    try:
        reel_permalink, media_id = publisher.publish_reel_with_id(
            video_url=entry["video_url"], caption=entry.get("caption", ""),
            thumb_offset_ms=entry.get("thumb_offset_ms"),
        )
    except Exception:
        state.mark_slot(slot_key, status="failed")
        state.save(config.state_path)
        raise
    _post_pinned_comment(config, publisher, media_id, entry.get("hook_title", ""))
    submitted = False
    submit_error = ""
    try:
        submitted = _submit_with_retry(
            cr_client, entry.get("cr_campaign_id") or entry.get("campaign_id", ""), reel_permalink
        )
    except Exception as exc:  # noqa: BLE001
        submit_error = f"{type(exc).__name__}: {exc}"
        logger.warning("Buffer clip auto-submit failed: %s", exc)
        notifier.notify_error(
            "Manual Content Rewards Submission Needed",
            f"Buffer Reel published at {reel_permalink}, but auto-submit failed: {exc}",
        )
    state.record_post(
        source_id=entry.get("source_id", ""),
        campaign_id=entry.get("campaign_id", ""),
        campaign_title=entry.get("campaign_title", ""),
        reel_permalink=reel_permalink,
        submitted=submitted,
        slot_key=slot_key,
        cr_campaign_id=entry.get("cr_campaign_id", ""),
        hook_title=entry.get("hook_title", ""),
        clip_duration_sec=float(entry.get("clip_duration_sec", 0) or 0),
        slot_label=_current_slot(config)[1],
        media_id=media_id,
        phash_value=entry.get("phash"),
        submit_error=submit_error,
    )
    state.save(config.state_path)
    buffer_queue.mark_consumed(config.buffer_queue_path, entry["video_url"])
    if entry.get("release_id") and entry.get("release_tag"):
        try:
            GitHubReleaseStorage(repo=config.github_repository, token=config.github_token).delete_release(
                int(entry["release_id"]), entry["release_tag"]
            )
        except Exception as cleanup_exc:  # noqa: BLE001
            logger.warning("Failed to delete buffer GitHub Release %s: %s", entry["release_tag"], cleanup_exc)
    notifier.notify_success(
        campaign_title=entry.get("campaign_title", ""),
        hook_title=entry.get("hook_title", "Buffer clip"),
        reel_permalink=reel_permalink,
        submitted=submitted,
        rpm_label="buffer",
    )
    return 0



def _prepare_buffer(config, state, campaign, campaign_source, candidate_pool, gdrive_items_by_id, warn_youtube_auth) -> int:
    """Pre-render up to N clips into the ready-clip buffer; never posts."""
    work_dir = Path(config.work_dir)
    niche_category = _determine_niche_category(
        campaign.required_hashtags,
        [*campaign.niche_tags, campaign.title, campaign.description],
    )
    prepared = 0
    for source_url, candidate in candidate_pool:
        if prepared >= config.prepare_buffer_count:
            break
        try:
            if candidate.video_id in gdrive_items_by_id:
                service, item = gdrive_items_by_id[candidate.video_id]
                downloaded = download_drive_video(service, item, work_dir)
            else:
                downloaded = download_source(
                    source_url, work_dir,
                    max_duration_seconds=config.max_source_duration_seconds,
                    resolved=candidate,
                )
            words = transcribe_with_groq(downloaded.audio_path, config.groq_api_key)
            plan = select_viral_clip(
                words,
                source_title=downloaded.title,
                required_hashtags=campaign.required_hashtags,
                min_sec=config.min_clip_seconds,
                max_sec=config.max_clip_seconds,
                gemini_api_key=config.gemini_api_key,
                gemini_model=config.gemini_model,
                groq_api_key=config.groq_api_key,
                niche_category=niche_category,
                winner_examples=_winner_examples(config),
            )
            reel_path = work_dir / f"reel_{downloaded.source_id}_{uuid.uuid4().hex[:6]}.mp4"
            render_vertical_reel(
                downloaded.video_path, plan, reel_path,
                watermark_url=campaign.watermark_url,
            )
            reel_path = _overlay_background_audio(reel_path, work_dir)
            clip_duration = max(1.0, plan.end_sec - plan.start_sec)
            phash_value = frame_phash(reel_path)
            if find_near_duplicate(phash_value, state.clip_hashes) is not None:
                logger.warning("Buffer candidate %s is a near-duplicate moment; skipping", downloaded.source_id)
                if downloaded.source_id not in state.processed_sources:
                    state.processed_sources.append(downloaded.source_id)
                continue
            thumb_offset_ms = select_cover_offset_ms(reel_path, clip_duration)
            storage = GitHubReleaseStorage(repo=config.github_repository, token=config.github_token)
            tag_name = f"buffer-reel-{downloaded.source_id}-{uuid.uuid4().hex[:6]}"
            public_video_url, release_id, _ = storage.upload_mp4(reel_path, tag_name)
            buffer_queue.enqueue(
                config.buffer_queue_path,
                video_url=public_video_url,
                caption=ensure_disclosure(plan.instagram_caption, campaign, config),
                campaign_id=campaign.id,
                cr_campaign_id=campaign.cr_id or "",
                campaign_title=campaign.title,
                source_id=downloaded.source_id,
                hook_title=plan.hook_title,
                release_id=release_id,
                release_tag=tag_name,
                clip_duration_sec=clip_duration,
                phash_value=phash_value,
                thumb_offset_ms=thumb_offset_ms,
            )
            if downloaded.source_id not in state.processed_sources:
                state.processed_sources.append(downloaded.source_id)
            prepared += 1
            logger.info("Buffered clip %d/%d for campaign %s (%s)", prepared, config.prepare_buffer_count, campaign.id, plan.hook_title)
        except Exception as exc:  # noqa: BLE001 - try next candidate
            warn_youtube_auth(source_url, exc)
            logger.warning("Buffer preparation failed for %s (%s); trying next candidate", candidate.video_id, type(exc).__name__)
    buffer_queue.prune(config.buffer_queue_path)
    state.save(config.state_path)
    logger.info("Buffer preparation complete: %d clip(s) queued", prepared)
    return 0 if prepared else 1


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

    if not config.prepare_buffer_count and posts_today >= config.max_posts_per_day:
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
        except SessionUnconfirmedError as exc:
            # Probe endpoint 404: neither valid nor expired. Proceed with
            # the configured cookie; the submit response classification is
            # the real evidence. Health check already warns — no alert spam.
            logger.warning("Content Rewards session unconfirmed: %s", exc)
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
        cookie=config.content_rewards_cookie,
        bearer=config.content_rewards_bearer,
        campaigns_endpoint=config.content_rewards_campaigns_endpoint,
        submit_endpoint=config.content_rewards_submit_endpoint,
    )
    # Update client with valid auth headers if we have a session
    if session_data:
        cr_client.update_auth(headers=session_data.headers)

    _reconcile_pending_submissions(state, cr_client, config, notifier)

    try:
        campaigns = cr_client.fetch_active_campaigns()
        logger.info("Fetched %d campaign records from Content Rewards", len(campaigns))
    except (SessionExpiredError, ManualCheckRequiredError) as exc:
        logger.error("Content Rewards auth/check error: %s; loading local campaigns.json", exc)
        notifier.notify_error("Content Rewards Action Needed", str(exc))
        campaigns = _load_fallback_campaigns_from_json()
    except Exception as exc:
        if config.fallback_campaign_tjr:
            logger.warning(
                "Campaign discovery failed (%s); trying configured pinned campaign fallback",
                type(exc).__name__,
            )
            campaigns = []
        else:
            campaigns = _load_fallback_campaigns_from_json()
            if not campaigns:
                logger.exception("Failed to fetch Content Rewards campaigns")
                notifier.notify_error("Content Rewards Fetch Error", str(exc))
                return 1
            logger.warning(
                "Campaign discovery failed (%s); using %d active campaign(s) from data/campaigns.json",
                type(exc).__name__,
                len(campaigns),
            )

    eligible_campaigns = select_campaigns_for_run(
        campaigns,
        target_name=config.target_campaign_name,
        target_id=config.target_campaign_id,
        fallback_enabled=config.fallback_campaign_tjr,
        fallback_source_urls=config.target_campaign_source_urls,
        fallback_rpm_usd=config.target_campaign_rpm_usd,
        posts_today_by_campaign=state.posts_today_by_campaign(),
    )
    if not eligible_campaigns:
        msg = (
            f"Target campaign '{config.target_campaign_name or config.target_campaign_id or 'default'}' is unavailable, ineligible, "
            "or has no budget; skipping post."
        )
        logger.info(msg)
        notifier.notify_warning("Pinned Campaign Unavailable", msg)
        return 0

    selected_campaign = None
    campaign_source = "none"
    selected_source_url = None
    selected_resolved: ResolvedSource | None = None
    candidate_pool: list[tuple[str, ResolvedSource]] = []
    gdrive_items_by_id: dict[str, tuple[object, DriveVideoItem]] = {}
    work_dir = Path(config.work_dir)
    downloaded = None
    downloaded_source_url = None
    slot_key = ""
    last_download_exc: Exception | None = None
    # Bounded fallback: a dead source host (e.g. Dropbox crash 2026-12-29)
    # must fall through to the next eligible campaign, not kill the slot.
    MAX_CAMPAIGN_ATTEMPTS = 3
    MAX_DOWNLOADS_PER_CAMPAIGN = 3
    campaign_attempts = 0

    for cand_campaign, cand_source in eligible_campaigns:
        if cand_campaign.status != "active":
            logger.info(
                "Campaign '%s' (id=%s) is not active (status=%s); skipping.",
                _format_alert_campaign_label(cand_campaign, cand_source),
                cand_campaign.id,
                cand_campaign.status,
            )
            continue
        if campaign_attempts >= MAX_CAMPAIGN_ATTEMPTS:
            logger.warning(
                "Download fallback bound reached (%d campaigns tried); stopping",
                MAX_CAMPAIGN_ATTEMPTS,
            )
            break

        logger.info(
            "Evaluating campaign %s via %s source (%d candidate source URLs)",
            cand_campaign.title,
            cand_source,
            len(cand_campaign.source_urls),
        )
        pool, g_by_id = _collect_campaign_candidates(
            cand_campaign,
            state=state,
            config=config,
            warn_youtube_auth=warn_youtube_auth,
        )
        if not pool:
            continue
        campaign_attempts += 1
        selected_campaign = cand_campaign
        campaign_source = cand_source
        candidate_pool = pool
        gdrive_items_by_id = g_by_id
        selected_source_url, selected_resolved = pool[0]

        if config.dry_run or config.prepare_buffer_count:
            break  # selection only; handled below without downloading

        slot_key = _slot_key(config, selected_campaign.id)
        existing_slot = state.slot_record(slot_key)
        if existing_slot and existing_slot.get("status") == "published":
            logger.info(
                "Slot %s already published (%s); skipping duplicate post",
                slot_key, existing_slot.get("reel_permalink"),
            )
            return 0

        logger.info(
            "Downloading source %s via the %s extraction path",
            selected_resolved.video_id,
            source_adapter(selected_resolved.url),
        )
        pending = list(candidate_pool[:MAX_DOWNLOADS_PER_CAMPAIGN])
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
            except AssertionError:
                raise  # programming error, not a host failure; never mask it
            except Exception as exc:
                last_download_exc = exc
                warn_youtube_auth(pending_source_url, exc)
                logger.warning(
                    "Could not download source %s (%s); trying the next candidate",
                    candidate.video_id,
                    _source_resolution_error_label(exc),
                )
        if downloaded is not None:
            if downloaded_source_url != selected_source_url:
                logger.info(
                    "Fell back to a different campaign source (%s) after the primary host was unavailable",
                    _source_host_label(downloaded_source_url),
                )
            break
        logger.warning(
            "All downloads failed for campaign '%s'; falling through to next eligible campaign",
            selected_campaign.title,
        )
        selected_campaign = None
        selected_resolved = None
        selected_source_url = None

    if config.dry_run and selected_campaign and selected_resolved:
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

    if config.prepare_buffer_count and selected_campaign:
        return _prepare_buffer(
            config, state, selected_campaign, campaign_source,
            candidate_pool, gdrive_items_by_id, warn_youtube_auth,
        )

    if downloaded is None or not selected_campaign:
        if not config.dry_run and not config.prepare_buffer_count:
            reason = (
                "all campaign downloads failed"
                if last_download_exc is not None
                else "no unprocessed source resolved"
            )
            buffered = _publish_buffered_clip(
                config, state, cr_client, notifier, reason=reason
            )
            if buffered is not None:
                return buffered
            if last_download_exc is not None:
                raise last_download_exc
        first_campaign, first_source = eligible_campaigns[0]
        msg = f"No unprocessed source video could be resolved for campaign '{_format_alert_campaign_label(first_campaign, first_source)}'."
        logger.info(msg)
        notifier.notify_warning("No New Source Videos", msg)
        return 0

    niche_category = _determine_niche_category(
        selected_campaign.required_hashtags,
        [*selected_campaign.niche_tags, selected_campaign.title, selected_campaign.description],
    )
    logger.info("Campaign category for clip selection: %s", niche_category)

    logger.info("Source downloaded: %s (%s)", downloaded.title, downloaded.source_id)
    try:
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
            winner_examples=_winner_examples(config),
        )

        reel_path = work_dir / f"reel_{downloaded.source_id}_{uuid.uuid4().hex[:6]}.mp4"
        logger.info("Rendering selected clip (%s) to %s", niche_category, reel_path)
        render_vertical_reel(
            downloaded.video_path,
            plan,
            reel_path,
            watermark_url=selected_campaign.watermark_url,
        )

        reel_path = _overlay_background_audio(reel_path, work_dir)
        clip_duration = max(1.0, plan.end_sec - plan.start_sec)
        phash_value = frame_phash(reel_path)
        if find_near_duplicate(phash_value, state.clip_hashes) is not None:
            if downloaded.source_id not in state.processed_sources:
                state.processed_sources.append(downloaded.source_id)
                state.save(config.state_path)
            raise RuntimeError("near-duplicate moment (perceptual hash); using buffer fallback")
        thumb_offset_ms = select_cover_offset_ms(reel_path, clip_duration)
        caption = ensure_disclosure(plan.instagram_caption, selected_campaign, config)

        storage = GitHubReleaseStorage(
            repo=config.github_repository,
            token=config.github_token,
        )
        tag_name = f"temp-reel-{downloaded.source_id}-{uuid.uuid4().hex[:6]}"
        public_video_url, release_id, _ = storage.upload_mp4(reel_path, tag_name)
        logger.info("Temporary Reel hosted in GitHub Release %s", tag_name)
    except Exception as exc:  # noqa: BLE001 - buffer fallback before giving up the slot
        logger.error("Transcribe/render/upload failed (%s)", type(exc).__name__)
        buffered = _publish_buffered_clip(
            config, state, cr_client, notifier, reason="transcribe/render/upload failed"
        )
        if buffered is not None:
            return buffered
        raise

    publisher = InstagramPublisher(
        ig_user_id=config.ig_user_id,
        access_token=config.ig_access_token,
        graph_version=config.ig_graph_version,
    )
    existing_claim = state.claim_slot(slot_key, campaign_id=selected_campaign.id)
    if existing_claim:
        logger.info("Slot %s already published; skipping duplicate publish", slot_key)
        try:
            storage.delete_release(release_id, tag_name)
        except Exception as cleanup_exc:
            logger.warning("Failed to delete temporary GitHub Release %s: %s", tag_name, cleanup_exc)
        return 0
    state.save(config.state_path)
    try:
        logger.info("Publishing Reel to Instagram")
        reel_permalink, media_id = publisher.publish_reel_with_id(
            video_url=public_video_url,
            caption=caption,
            thumb_offset_ms=thumb_offset_ms,
        )
    except Exception:
        state.mark_slot(slot_key, status="failed")
        state.save(config.state_path)
        raise
    finally:
        try:
            storage.delete_release(release_id, tag_name)
        except Exception as cleanup_exc:
            logger.warning("Failed to delete temporary GitHub Release %s: %s", tag_name, cleanup_exc)

    _post_pinned_comment(config, publisher, media_id, plan.hook_title)
    youtube_video_id = _youtube_cross_post(config, state, reel_path, plan, caption)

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

    submit_error = ""
    try:
        logger.info("Submitting published Reel to campaign %s", selected_campaign.id)
        submitted = _submit_with_retry(cr_client, selected_campaign.cr_id or selected_campaign.id, reel_permalink)
    except EndpointNotFoundError as exc:
        # Wrong/guessed route: refreshing the session cannot fix it.
        submit_error = f"{type(exc).__name__}: {exc}"
        logger.error("Content Rewards submit endpoint error: %s", exc)
        notifier.notify_error(
            "Manual Content Rewards Submission Needed Today",
            f"Reel published at {reel_permalink}, but auto-submit failed: {exc}. "
            "Please submit manually within 30 minutes.",
        )
    except (SessionExpiredError, ManualCheckRequiredError) as exc:
        submit_error = f"{type(exc).__name__}: {exc}"
        logger.error("Content Rewards auth error during submission: %s", exc)
        # Try to refresh auth and retry once
        try:
            logger.info("Attempting to refresh Content Rewards session and retry...")
            session_data = asyncio.run(auth_manager.get_valid_session())
            cr_client.update_auth(headers=session_data.headers)
            submitted = _submit_with_retry(cr_client, selected_campaign.cr_id or selected_campaign.id, reel_permalink)
        except (SessionValidationError, AuthenticationBlockedError, SessionExpiredError, ManualCheckRequiredError, EndpointNotFoundError) as retry_exc:
            submit_error = f"{type(retry_exc).__name__}: {retry_exc}"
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
        submit_error = f"{type(exc).__name__}: {exc}"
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
        slot_key=slot_key,
        cr_campaign_id=selected_campaign.cr_id or "",
        hook_title=plan.hook_title,
        clip_duration_sec=clip_duration,
        slot_label=_current_slot(config)[1],
        media_id=media_id,
        phash_value=phash_value,
        youtube_video_id=youtube_video_id,
        submit_error=submit_error,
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
    parser.add_argument(
        "--prepare-buffer", type=int, default=0, metavar="N",
        help="Pre-render N clips into the ready-clip buffer instead of posting",
    )
    args = parser.parse_args()

    cfg = Config()
    if args.dry_run:
        cfg = Config(dry_run=True)
    if args.prepare_buffer:
        cfg = Config(prepare_buffer_count=args.prepare_buffer)
    return run_pipeline(cfg)


if __name__ == "__main__":
    raise SystemExit(main())
