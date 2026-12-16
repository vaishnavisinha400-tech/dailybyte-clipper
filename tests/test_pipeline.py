"""Unit tests for the cloud_clipper package."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from cloud_clipper.ai_analyzer import (
    WordTiming,
    _determine_niche_category,
    format_transcript_chunks,
    select_viral_clip,
)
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
