"""Unit tests for the cloud_clipper package."""

from __future__ import annotations

from pathlib import Path

from cloud_clipper.ai_analyzer import WordTiming, format_transcript_chunks
from cloud_clipper.content_rewards import (
    Campaign,
    accepts_instagram,
    matches_niche,
    rank_campaigns,
)
from cloud_clipper.state import PipelineState
from cloud_clipper.video_editor import build_ass_subtitles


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
