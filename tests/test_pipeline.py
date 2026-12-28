"""Unit tests for the cloud_clipper package."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from cloud_clipper.ai_analyzer import (
    WordTiming,
    _determine_niche_category,
    format_transcript_chunks,
    select_viral_clip,
)
from cloud_clipper.config import Config
from cloud_clipper.content_rewards import (
    Campaign,
    accepts_instagram,
    matches_niche,
    rank_campaigns,
    select_target_campaign,
)
from cloud_clipper.downloader import (
    ResolvedSource,
    SourceResolutionError,
    resolve_source_videos,
)
from cloud_clipper.state import PipelineState, utc_today
from cloud_clipper.video_editor import build_ass_subtitles
from cloud_clipper.main import _source_resolution_error_label, run_pipeline


def test_state_roundtrip_and_daily_limit(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    state = PipelineState.load(state_file)
    assert state.posts_today("2026-12-16") == 0

    state.record_post(
        source_id="vid_123",
        campaign_id="camp_1",
        campaign_title="AI Podcast",
        reel_permalink="https://instagram.com/reel/abc",
        submitted=True,
        day="2026-12-16",
    )
    state.save(state_file)

    reloaded = PipelineState.load(state_file)
    assert reloaded.posts_today("2026-12-16") == 1
    assert reloaded.has_processed_source("vid_123") is True
    assert reloaded.has_processed_source("vid_999") is False


def test_niche_filter_and_ranking() -> None:
    tech_low = Campaign(
        id="1",
        title="New AI Coding Tool",
        description="Developer workflow",
        niche_tags=["ai", "tech"],
        rpm_usd=1.5,
        remaining_budget_usd=500,
        source_urls=["https://youtube.com/watch?v=1"],
        platforms=["Instagram Reels"],
    )
    tech_high = Campaign(
        id="2",
        title="LLM Startup Podcast",
        description="Founders talk software",
        niche_tags=["startup"],
        rpm_usd=3.0,
        remaining_budget_usd=200,
        source_urls=["https://youtube.com/watch?v=2"],
        platforms=["Instagram"],
    )
    gaming = Campaign(
        id="3",
        title="Fortnite Streamer",
        description="Gaming highlights",
        niche_tags=["gaming"],
        rpm_usd=5.0,
        remaining_budget_usd=1000,
        source_urls=["https://twitch.tv/test"],
        platforms=["TikTok"],
    )

    keywords = ["tech", "ai", "startup", "software"]
    matched = [
        c
        for c in [tech_low, tech_high, gaming]
        if matches_niche(c, keywords) and accepts_instagram(c)
    ]
    ranked = rank_campaigns(matched)
    assert [c.id for c in ranked] == ["2", "1"]


def test_campaign_category_detection_covers_all_expansion_niches() -> None:
    cases = [
        (["#IShowSpeed"], [], "creator_streamer"),
        (["#IShowSpeed", "#Clips"], [], "creator_streamer"),
        (["#MovieClips", "captioning"], [], "movie_paid"),
        (["#Sponsored", "product review"], [], "brand_promo"),
        (["#YouTubeGaming", "esports"], [], "gaming_streaming"),
        ([], ["Streaming Platforms & Gamers"], "gaming_streaming"),
        ([], [], "tech_ai"),
    ]
    for hashtags, tags, expected in cases:
        assert _determine_niche_category(hashtags, tags) == expected


def test_tjr_live_campaign_is_pinned_and_source_is_filled() -> None:
    live = Campaign(
        id="tjr-live-id",
        title="TJR $100,000 Clipping Campaign",
        description="Clip the streamer",
        niche_tags=[],
        rpm_usd=0.5,
        remaining_budget_usd=1200.0,
        source_urls=[],
        platforms=["Instagram", "TikTok"],
    )
    selected, source = select_target_campaign(
        [live],
        target_name="TJR $100,000 Clipping Campaign",
        target_id="tjr-live-id",
        fallback_enabled=True,
        fallback_source_urls=["https://youtube.com/@TJRTrades"],
    )
    assert selected is live
    assert source == "live"
    assert selected.source_urls == ["https://youtube.com/@TJRTrades"]


def test_tjr_fallback_selected_when_campaign_discovery_is_empty() -> None:
    selected, source = select_target_campaign(
        [],
        target_name="TJR $100,000 Clipping Campaign",
        target_id="tjr-live-id",
        fallback_enabled=True,
        fallback_source_urls=["https://youtube.com/@TJRTrades", "https://kick.com/tjr"],
        fallback_rpm_usd=0.5,
    )
    assert source == "fallback"
    assert selected is not None
    assert selected.id == "tjr-live-id"
    assert selected.source_urls == ["https://youtube.com/@TJRTrades", "https://kick.com/tjr"]
    assert selected.remaining_budget_usd == 0


def test_campaign_override_disables_fallback_or_selects_custom_target() -> None:
    custom = Campaign(
        id="custom-id",
        title="Custom Creator Campaign",
        description="",
        niche_tags=[],
        rpm_usd=1.0,
        remaining_budget_usd=50.0,
        source_urls=["https://youtube.com/@custom"],
    )
    selected, source = select_target_campaign(
        [custom],
        target_name="Custom Creator Campaign",
        target_id="custom-id",
        fallback_enabled=False,
    )
    assert selected is custom
    assert source == "live"

    selected, source = select_target_campaign(
        [],
        target_name="Custom Creator Campaign",
        target_id="custom-id",
        fallback_enabled=False,
    )
    assert selected is None
    assert source == "none"


def test_source_resolution_error_logging_is_safe_and_specific() -> None:
    import subprocess

    error = subprocess.CalledProcessError(
        1,
        ["yt-dlp", "source"],
        stderr="ERROR: HTTP Error 403: Forbidden https://example.test/watch?token=private-value",
    )
    label = _source_resolution_error_label(error)
    assert label == "yt-dlp exit 1: HTTP access denied"
    assert "private-value" not in label


def test_youtube_channel_resolution_uses_rss_and_skips_shorts(monkeypatch) -> None:
    import cloud_clipper.downloader as downloader

    channel_id = "UCGHBUXjDCeiIXNdKR0HUZnA"
    entries = (
        ("short000001", "Short clip"),
        ("long0000001", "Long video"),
    )
    durations = {"short000001": 45, "long0000001": 1800}
    titles = dict(entries)
    monkeypatch.setattr(downloader, "_youtube_channel_videos", lambda url: [])
    monkeypatch.setattr(downloader, "_youtube_feed_entries", lambda cid, limit=20: entries)
    monkeypatch.setattr(
        downloader,
        "_youtube_page_metadata",
        lambda vid: (durations[vid], False, titles[vid]),
    )

    resolved = resolve_source_videos(
        f"https://www.youtube.com/channel/{channel_id}",
        min_duration_seconds=120,
        max_duration_seconds=7200,
    )

    assert [item.video_id for item in resolved] == ["long0000001"]
    assert resolved[0].url == "https://www.youtube.com/watch?v=long0000001"
    assert resolved[0].duration_seconds == 1800


def test_pick_download_offset_prefers_mp4_quality_below_1080p() -> None:
    import cloud_clipper.downloader as downloader

    fmt = (
        "401 mp4 3840x2160 2160p 30fps,399 mp4 1920x1080 1080p 30fps,"
        "137 mp4 1920x1080 1080p 30fps,136 mp4 1280x720 720p 30fps,"
        "251 webm audio only,140 m4a audio only,18 mp4 640x360 360p"
    )
    assert downloader._pick_download_offset("18 mp4 640x360 360p") == "18"
    assert downloader._pick_download_offset("401 mp4 3840x2160 2160p 30fps") is None
    assert downloader._pick_download_offset(
        "399 mp4 1920x1080 1080p 30fps,137 mp4 1920x1080 1080p 30fps,136 mp4 1280x720 720p"
    ) == "399"
    assert downloader._pick_download_offset("137+140 mp4 1920x1080 1080p") == "137+140"
    assert downloader._pick_download_offset(fmt) == "399"
    assert downloader._pick_download_offset("251 webm audio only") is None
    assert downloader._pick_download_offset("hls-2345 mp4 1920x1080 1080p m3u8") == "hls-2345"


def test_probe_streams_logs_default_selector_and_returns_capped_mp4(monkeypatch, caplog) -> None:
    import cloud_clipper.downloader as downloader

    caplog.set_level("INFO")
    monkeypatch.setattr(
        downloader.subprocess,
        "run",
        lambda cmd, **kwargs: SimpleNamespace(returncode=0, stdout="401+251\n", stderr=""),
    )
    assert downloader._probe_streams("https://www.youtube.com/watch?v=5gB_xiugdMg") == "399"
    assert "default mp4 selector: 401+251" in caplog.text
    assert "format 399 is available, using it" in caplog.text


def test_kick_resolution_uses_videos_api_and_vod_urls(monkeypatch) -> None:
    import cloud_clipper.downloader as downloader

    payload = [
        {
            "is_live": True,
            "session_title": "LIVE NOW",
            "video": {"uuid": "live-uuid"},
        },
        {
            "is_live": False,
            "session_title": "LIVE TRADING MARKET OPEN",
            "duration": 4493000,
            "video": {"uuid": "01a27f4a-c018-7da3-a0b4-58c509b40051"},
        },
        {
            "is_live": False,
            "session_title": "Too short",
            "duration": 30000,
            "video": {"uuid": "short-uuid"},
        },
    ]

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return payload

    monkeypatch.setattr(downloader.requests, "get", lambda *a, **kw: FakeResponse())
    resolved = resolve_source_videos(
        "https://kick.com/tjr",
        min_duration_seconds=120,
        max_duration_seconds=7200,
    )
    assert [item.video_id for item in resolved] == ["01a27f4a-c018-7da3-a0b4-58c509b40051"]
    assert resolved[0].url == "https://kick.com/tjr/videos/01a27f4a-c018-7da3-a0b4-58c509b40051"
    assert resolved[0].duration_seconds == 4493


def test_youtube_cookies_env_writes_temp_cookie_file_and_never_logs(monkeypatch, caplog, tmp_path) -> None:
    import cloud_clipper.downloader as downloader

    caplog.set_level("INFO")
    monkeypatch.setenv("YT_COOKIES", "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t2098172400\tSID\tvalue\n")
    monkeypatch.setattr(downloader, "_cookie_file_path", None)
    path = downloader._cookie_file()
    assert path is not None
    written = Path(path).read_text(encoding="utf-8")
    assert "SID" in written
    # Only the path may appear in logs, never the cookie material.
    assert "value" not in caplog.text
    assert "SID" not in caplog.text

    commands = []

    def fake_run(cmd, **kwargs):
        commands.append(cmd)
        return SimpleNamespace(returncode=0, stdout="399\n", stderr="")

    monkeypatch.setattr(downloader.subprocess, "run", fake_run)
    downloader._probe_streams("https://www.youtube.com/watch?v=5gB_xiugdMg")
    assert any("--cookies" in cmd for cmd in commands)
    downloader._cookie_file_path = None
    downloader._cleanup_cookie_file()
    assert downloader._cookie_file_path == ""


def test_cookie_args_apply_only_to_youtube_and_cleanup_removes_file(monkeypatch) -> None:
    import cloud_clipper.downloader as downloader

    monkeypatch.setenv(
        "YT_COOKIES",
        "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t2098172400\tSID\tvalue\n",
    )
    monkeypatch.setattr(downloader, "_cookie_file_path", None)

    yt_args = downloader._cookie_args("https://www.youtube.com/watch?v=5gB_xiugdMg")
    assert len(yt_args) == 2 and yt_args[0] == "--cookies"
    assert Path(yt_args[1]).exists()

    # Non-YouTube hosts must never receive the cookie file.
    assert downloader._cookie_args("https://kick.com/tjr/videos/abc") == []
    assert downloader._cookie_args("https://www.instagram.com/tjr/") == []

    downloader._cleanup_cookie_file()
    assert not Path(yt_args[1]).exists()
    # Cleanup is idempotent and safe to call repeatedly.
    downloader._cleanup_cookie_file()


def test_probe_streams_treats_missing_stream_as_fallback(monkeypatch) -> None:
    import cloud_clipper.downloader as downloader

    def fake_run(cmd, **kwargs):
        return SimpleNamespace(
            returncode=1,
            stdout="",
            stderr="ERROR: [youtube] 5gB_xiugdMg: Requested format is not available.",
        )

    monkeypatch.setattr(downloader.subprocess, "run", fake_run)
    assert downloader._probe_streams("https://www.youtube.com/watch?v=5gB_xiugdMg") is None


def test_probe_streams_reports_network_failures_as_resolution_errors(monkeypatch) -> None:
    import cloud_clipper.downloader as downloader

    def fake_run(cmd, **kwargs):
        return SimpleNamespace(
            returncode=1,
            stdout="",
            stderr="ERROR: Unable to download webpage: HTTP Error 503",
        )

    monkeypatch.setattr(downloader.subprocess, "run", fake_run)
    with pytest.raises(SourceResolutionError):
        downloader._probe_streams("https://www.youtube.com/watch?v=5gB_xiugdMg")


def test_source_adapter_labels_extraction_path() -> None:
    from cloud_clipper.downloader import source_adapter

    assert source_adapter("https://www.youtube.com/watch?v=5gB_xiugdMg") == "direct"
    assert source_adapter("https://kick.com/tjr") == "kick"
    assert source_adapter("https://example.test/vod") == "yt-dlp"


def test_run_pipeline_moves_to_next_candidate_when_download_fails(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    caplog.set_level("INFO")
    candidates = [
        ResolvedSource("blocked-video", "Blocked", "https://www.youtube.com/watch?v=blocked-video", 600),
        ResolvedSource("good-video", "Good", "https://www.youtube.com/watch?v=good-video", 900),
    ]
    attempts = []

    def fail_discovery(self):
        raise RuntimeError("endpoint unavailable")

    def fake_download(source_url, work_dir, *, max_duration_seconds, resolved):
        attempts.append(resolved.video_id)
        if resolved.video_id == "blocked-video":
            raise subprocess.CalledProcessError(
                1,
                ["yt-dlp"],
                stderr="ERROR: [youtube] blocked-video: Sign in to confirm you\u2019re not a bot.",
            )
        raise AssertionError("pipeline should stop after reporting the download failure")

    monkeypatch.setattr("cloud_clipper.main.ContentRewardsClient.fetch_active_campaigns", fail_discovery)
    monkeypatch.setattr("cloud_clipper.main.resolve_source_videos", lambda url, **kw: candidates)
    monkeypatch.setattr("cloud_clipper.main.download_source", fake_download)
    config = Config(
        state_path=str(tmp_path / "state.json"),
        work_dir=str(tmp_path / "work"),
        dry_run=False,
        target_campaign_source_urls=["https://youtube.com/@TJRTrades"],
    )

    with pytest.raises(AssertionError):
        run_pipeline(config)
    assert attempts == ["blocked-video", "good-video"]
    assert "trying the next candidate" in caplog.text
    assert "platform login or anti-bot challenge" in caplog.text


def test_run_pipeline_falls_back_across_source_urls_when_download_blocked(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    caplog.set_level("INFO")
    yt_candidates = [
        ResolvedSource("yt-video", "YT Video", "https://www.youtube.com/watch?v=yt-video", 1500),
    ]
    kick_candidates = [
        ResolvedSource("kick-vod", "Kick VOD", "https://kick.com/tjr/videos/kick-vod", 4493),
    ]
    attempts = []

    def fail_discovery(self):
        raise RuntimeError("endpoint unavailable")

    def fake_resolve(url, **kw):
        if "youtube" in url:
            return yt_candidates
        return kick_candidates

    def fake_download(source_url, work_dir, *, max_duration_seconds, resolved):
        attempts.append((source_url, resolved.video_id))
        if "youtube" in source_url:
            raise subprocess.CalledProcessError(
                1,
                ["yt-dlp"],
                stderr="ERROR: [youtube] yt-video: Sign in to confirm you\u2019re not a bot.",
            )
        return SimpleNamespace(
            source_id=resolved.video_id,
            title=resolved.title,
            source_url=resolved.url,
            video_path=tmp_path / "video.mp4",
            audio_path=tmp_path / "audio.mp3",
        )

    monkeypatch.setattr("cloud_clipper.main.ContentRewardsClient.fetch_active_campaigns", fail_discovery)
    monkeypatch.setattr("cloud_clipper.main.resolve_source_videos", fake_resolve)
    monkeypatch.setattr("cloud_clipper.main.download_source", fake_download)
    # Stop right after the download succeeds; rendering would need FFmpeg fixtures.
    monkeypatch.setattr(
        "cloud_clipper.main.transcribe_with_groq",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("stop after download")),
    )
    config = Config(
        state_path=str(tmp_path / "state.json"),
        work_dir=str(tmp_path / "work"),
        dry_run=False,
        target_campaign_source_urls=[
            "https://www.youtube.com/@TJRTrades",
            "https://kick.com/tjr",
        ],
        fallback_campaign_tjr=True,
    )

    with pytest.raises(RuntimeError, match="stop after download"):
        run_pipeline(config)

    assert attempts == [
        ("https://www.youtube.com/@TJRTrades", "yt-video"),
        ("https://kick.com/tjr", "kick-vod"),
    ]
    assert "trying the next candidate" in caplog.text
    assert "Fell back to a different campaign source" in caplog.text


def test_youtube_channel_videos_page_parses_titles_and_durations(monkeypatch) -> None:
    import cloud_clipper.downloader as downloader

    def lockup(video_id: str, title: str, badge: str) -> dict:
        return {
            "richItemRenderer": {
                "content": {
                    "lockupViewModel": {
                        "contentId": video_id,
                        "contentType": "LOCKUP_CONTENT_TYPE_VIDEO",
                        "metadata": {"lockupMetadataViewModel": {"title": {"content": title}}},
                        "contentImage": {
                            "thumbnailViewModel": {
                                "overlays": [
                                    {
                                        "thumbnailBottomOverlayViewModel": {
                                            "badges": [{"thumbnailBadgeViewModel": {"text": badge}}]
                                        }
                                    }
                                ]
                            }
                        },
                    }
                }
            }
        }

    payload = {
        "contents": [
            lockup("short000001", "A short", "0:45"),
            lockup("long0000001", "A long video", "19:25"),
        ]
    }
    page = "<html><script>var ytInitialData = " + json.dumps(payload) + ";</script></html>"
    monkeypatch.setattr(downloader, "_fetch_text", lambda url, timeout=20.0: page)

    resolved = resolve_source_videos(
        "https://www.youtube.com/@TJRTrades",
        min_duration_seconds=120,
        max_duration_seconds=7200,
    )

    assert [item.video_id for item in resolved] == ["long0000001"]
    assert resolved[0].title == "A long video"
    assert resolved[0].duration_seconds == 1165


def test_direct_youtube_source_rejects_video_below_minimum(monkeypatch) -> None:
    import cloud_clipper.downloader as downloader

    monkeypatch.setattr(downloader, "_youtube_page_metadata", lambda vid: (45, False, "Short clip"))
    with pytest.raises(SourceResolutionError):
        resolve_source_videos("https://youtu.be/short000001", min_duration_seconds=120)


def test_pipeline_skips_processed_video_and_selects_next_candidate(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    caplog.set_level("INFO")
    state = PipelineState(processed_sources=["newest-video"])
    state.save(tmp_path / "state.json")

    def fail_discovery(self):
        raise RuntimeError("endpoint unavailable")

    monkeypatch.setattr("cloud_clipper.main.ContentRewardsClient.fetch_active_campaigns", fail_discovery)
    monkeypatch.setattr(
        "cloud_clipper.main.resolve_source_videos",
        lambda url, **kwargs: [
            ResolvedSource("newest-video", "Newest", "https://www.youtube.com/watch?v=newest-video", 600),
            ResolvedSource("older-video", "Older video", "https://www.youtube.com/watch?v=older-video", 900),
        ],
    )
    config = Config(
        state_path=str(tmp_path / "state.json"),
        work_dir=str(tmp_path / "work"),
        dry_run=True,
        target_campaign_source_urls=["https://youtube.com/@TJRTrades"],
    )

    assert run_pipeline(config) == 0
    assert "Skipping already-processed source newest-video" in caplog.text
    assert "Would process source older-video" in caplog.text
    assert not (tmp_path / "work").exists()


def test_run_pipeline_uses_fallback_after_discovery_error_in_dry_run(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    caplog.set_level("INFO")

    def fail_discovery(self):
        raise RuntimeError("endpoint unavailable")

    monkeypatch.setattr("cloud_clipper.main.ContentRewardsClient.fetch_active_campaigns", fail_discovery)
    monkeypatch.setattr(
        "cloud_clipper.main.resolve_source_videos",
        lambda url, **kwargs: [
            ResolvedSource(
                video_id="fresh-tjr-video",
                title="TJR latest video",
                url="https://www.youtube.com/watch?v=fresh-tjr-video",
                duration_seconds=600,
            )
        ],
    )
    config = Config(
        state_path=str(tmp_path / "state.json"),
        work_dir=str(tmp_path / "work"),
        dry_run=True,
        target_campaign_source_urls=["https://youtube.com/@TJRTrades"],
        fallback_campaign_tjr=True,
    )

    assert run_pipeline(config) == 0
    assert "trying configured pinned campaign fallback" in caplog.text
    assert "selected via fallback source" in caplog.text
    assert not (tmp_path / "state.json").exists()
    assert not (tmp_path / "work").exists()


def test_daily_limit_prevents_campaign_discovery_and_fallback(tmp_path: Path, monkeypatch) -> None:
    state = PipelineState()
    state.daily_post_counts[utc_today()] = 2
    state.save(tmp_path / "state.json")

    def fail_if_called(self):
        raise AssertionError("campaign discovery must be gated by the daily cap")

    monkeypatch.setattr("cloud_clipper.main.ContentRewardsClient.fetch_active_campaigns", fail_if_called)
    config = Config(
        state_path=str(tmp_path / "state.json"),
        work_dir=str(tmp_path / "work"),
        max_posts_per_day=2,
        dry_run=True,
    )
    assert run_pipeline(config) == 0
    assert not (tmp_path / "work").exists()


def test_live_target_with_no_budget_does_not_use_unverified_fallback() -> None:
    exhausted = Campaign(
        id="tjr-live-id",
        title="TJR $100,000 Clipping Campaign",
        description="",
        niche_tags=[],
        rpm_usd=0.5,
        remaining_budget_usd=0,
        source_urls=["https://youtube.com/@TJRTrades"],
    )
    selected, source = select_target_campaign(
        [exhausted],
        target_name="TJR $100,000 Clipping Campaign",
        target_id="tjr-live-id",
        fallback_enabled=True,
        fallback_source_urls=["https://youtube.com/@TJRTrades"],
    )
    assert selected is None
    assert source == "none"


def test_niche_matching_uses_whole_terms_and_phrases() -> None:
    campaign = Campaign(
        id="1",
        title="Brand sponsorship for gaming highlights",
        description="Paid movie captioning campaign",
        niche_tags=["YouTube Gaming"],
        rpm_usd=1.0,
        remaining_budget_usd=100,
    )
    assert matches_niche(campaign, ["sponsorship", "movie captioning"])
    assert not matches_niche(campaign, ["ad"])


def test_select_viral_clip_includes_transcript_and_niche_prompt(monkeypatch) -> None:
    prompts = []

    class FakeClient:
        def __init__(self, *, api_key):
            assert api_key == "test-key"
            self.models = SimpleNamespace(generate_content=self.generate_content)

        def generate_content(self, *, model, contents):
            prompts.append(contents)
            return SimpleNamespace(
                text='{"start_sec": 1, "end_sec": 35, "hook_title": "Movie Moment", "instagram_caption": "Watch this"}'
            )

    import google

    monkeypatch.setattr(google, "genai", SimpleNamespace(Client=FakeClient), raising=False)
    words = [WordTiming("A", 0.0, 0.5), WordTiming("memorable", 1.0, 1.5)]
    plan = select_viral_clip(
        words,
        source_title="Movie trailer",
        required_hashtags=["#MovieClips"],
        min_sec=30,
        max_sec=60,
        gemini_api_key="test-key",
        niche_category="movie_paid",
    )
    assert "Movie/Entertainment" in prompts[0]
    assert "[0.0s] A memorable" in prompts[0]
    assert plan.start_sec == 1
    assert plan.end_sec == 35
    assert "#MovieClips" in plan.instagram_caption
    assert [word.word for word in plan.words] == ["memorable"]


def test_select_viral_clip_falls_back_when_gemini_model_is_retired(monkeypatch) -> None:
    tried_models = []

    class FakeClient:
        def __init__(self, *, api_key):
            self.models = SimpleNamespace(generate_content=self.generate_content)

        def generate_content(self, *, model, contents):
            tried_models.append(model)
            if model == "gemini-3.5-flash-lite":
                raise RuntimeError(
                    "google.genai.errors.ClientError: 404 NOT_FOUND. "
                    "'This model is no longer available to new users.'"
                )
            return SimpleNamespace(
                text='{"start_sec": 2, "end_sec": 40, "hook_title": "Fallback Works", "instagram_caption": "ok"}'
            )

    import google

    monkeypatch.setattr(google, "genai", SimpleNamespace(Client=FakeClient), raising=False)
    words = [WordTiming("hello", 2.0, 2.5)]
    plan = select_viral_clip(
        words,
        source_title="Stream",
        required_hashtags=[],
        min_sec=30,
        max_sec=60,
        gemini_api_key="test-key",
        gemini_model="gemini-3.5-flash-lite",
    )
    assert tried_models[0] == "gemini-3.5-flash-lite"
    assert any(model != "gemini-3.5-flash-lite" for model in tried_models)
    assert plan.hook_title == "Fallback Works"


def test_transcribe_with_groq_splits_long_audio_and_offsets_timestamps(monkeypatch, tmp_path) -> None:
    import sys
    import types

    import cloud_clipper.ai_analyzer as analyzer

    audio = tmp_path / "vod.mp3"
    audio.write_bytes(b"fake-audio")

    fake_groq = types.ModuleType("groq")

    class FakeGroq:
        def __init__(self, api_key):
            self.api_key = api_key
            self.audio = SimpleNamespace(transcriptions=SimpleNamespace(create=self._create))

        def _create(self, **kwargs):
            name = kwargs["file"][0]
            index = int(name.split("_")[1].split(".")[0])
            return SimpleNamespace(words=[{"word": "hello", "start": 1.0, "end": 1.5}])

    fake_groq.Groq = FakeGroq
    monkeypatch.setitem(sys.modules, "groq", fake_groq)
    monkeypatch.setattr(analyzer, "_audio_duration_seconds", lambda path: 3600.0)

    commands = []

    def fake_run(cmd, **kwargs):
        commands.append(cmd)
        # ffmpeg chunk command writes to the final path argument.
        if isinstance(cmd[0], str) and cmd[0].endswith("ffmpeg"):
            Path(cmd[-1]).write_bytes(b"chunk")
        return SimpleNamespace(returncode=0)

    import subprocess

    monkeypatch.setattr(subprocess, "run", fake_run)

    words = analyzer.transcribe_with_groq(audio, "test-key")
    assert len(words) == 3  # 3600s audio -> chunks at 0s, 1500s, 3000s
    assert [word.start for word in words] == [1.0, 1501.0, 3001.0]
    assert len(commands) == 3


def test_youtube_auth_warning_fires_once_with_cookies_set(monkeypatch) -> None:
    import cloud_clipper.main as main

    warnings = []

    class FakeNotifier:
        def notify_warning(self, title, message):
            warnings.append((title, message))

    monkeypatch.setenv("YT_COOKIES", "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t2098172400\tSID\tsecret-value")
    handler = main._make_youtube_auth_warn_handler(FakeNotifier(), Config())

    error = subprocess.CalledProcessError(
        1,
        ["yt-dlp"],
        stderr="ERROR: [youtube] abc123: Sign in to confirm you\u2019re not a bot.",
    )
    handler("https://www.youtube.com/@TJRTrades", error)
    handler("https://www.youtube.com/watch?v=abc123", error)  # must not fire twice

    assert len(warnings) == 1
    title, message = warnings[0]
    assert "cookies may have expired" in title
    assert "YT_COOKIES" in message
    # Never leak cookie material or URL query strings into the notification.
    assert "secret-value" not in message
    assert "SID" not in message


def test_youtube_auth_warning_requires_cookies_and_youtube_host(monkeypatch) -> None:
    import cloud_clipper.main as main

    warnings = []

    class FakeNotifier:
        def notify_warning(self, title, message):
            warnings.append((title, message))

    error = subprocess.CalledProcessError(
        1, ["yt-dlp"], stderr="ERROR: [youtube] abc123: Sign in to confirm you\u2019re not a bot."
    )

    # Without YT_COOKIES, a bot-check failure is expected noise, not a stale-cookie alert.
    monkeypatch.delenv("YT_COOKIES", raising=False)
    handler = main._make_youtube_auth_warn_handler(FakeNotifier(), Config())
    handler("https://www.youtube.com/@TJRTrades", error)
    assert warnings == []

    # Non-YouTube hosts never trigger the YouTube cookie alert.
    monkeypatch.setenv("YT_COOKIES", "# Netscape HTTP Cookie File")
    handler = main._make_youtube_auth_warn_handler(FakeNotifier(), Config())
    handler("https://kick.com/tjr", error)
    assert warnings == []

    # Non-auth errors do not trigger it either.
    other = subprocess.CalledProcessError(1, ["yt-dlp"], stderr="ERROR: HTTP Error 403: Forbidden")
    handler("https://www.youtube.com/@TJRTrades", other)
    assert warnings == []


def test_exception_error_text_walks_causes_and_stderr() -> None:
    import cloud_clipper.main as main

    root = RuntimeError("cookies may have expired")
    exc = subprocess.CalledProcessError(
        1, ["yt-dlp"], stderr=b"Sign in to confirm you're not a bot."
    )
    exc.__cause__ = root
    text = main._exception_error_text(exc)
    assert "Sign in to confirm" in text
    assert "cookies may have expired" in text


def test_transcript_chunks_and_ass_subtitles(tmp_path: Path) -> None:
    words = [
        WordTiming("AI", 0.0, 0.4),
        WordTiming("just", 0.4, 0.7),
        WordTiming("changed", 0.7, 1.1),
        WordTiming("everything", 5.5, 6.0),
    ]
    chunks = format_transcript_chunks(words, chunk_sec=5.0)
    assert "[0.0s] AI just changed" in chunks
    assert "[5.5s] everything" in chunks

    ass_file = tmp_path / "out.ass"
    build_ass_subtitles(
        words,
        hook_title="AI JUST CHANGED",
        clip_duration=10.0,
        output_path=ass_file,
    )
    content = ass_file.read_text(encoding="utf-8")
    assert "AI JUST CHANGED" in content
    assert r"{\c&H00FFFF&}AI{\c&HFFFFFF&}" in content
