"""Phase 2/3/4 tests: scoring, dead-air, hook/cover/captions, phash,
insights, weekly report/ROI, YouTube gating, pinned comment, disclosure."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from cloud_clipper.ai_analyzer import (
    ClipPlan,
    WordTiming,
    candidate_weighted_score,
    cap_hook_title,
    pick_best_candidate,
    select_viral_clip,
)
from cloud_clipper.config import Config
from cloud_clipper.insights import (
    InsightsClient,
    collect_insights,
    load_insights,
    save_insights,
    winner_hook_examples,
)
from cloud_clipper.instagram_publisher import InstagramPublisher
from cloud_clipper.main import ensure_disclosure, pinned_comment_question
from cloud_clipper.phash import dhash_from_gray, find_near_duplicate, frame_phash, hamming
from cloud_clipper.state import PipelineState
from cloud_clipper.video_editor import build_ass_subtitles, compute_keep_segments, remap_words
from cloud_clipper.weekly_report import build_weekly_report, campaign_roi
from cloud_clipper.youtube_uploader import upload_short, youtube_configured


# --- Phase 2.7 multi-candidate scoring -------------------------------------

def test_pick_best_candidate_weighted():
    data = {"candidates": [
        {"start_sec": 0, "end_sec": 30, "hook_title": "A", "hook_score": 9, "retention_score": 5, "share_score": 5},
        {"start_sec": 40, "end_sec": 70, "hook_title": "B", "hook_score": 8, "retention_score": 9, "share_score": 9},
        {"start_sec": 80, "end_sec": 110, "hook_title": "C", "hook_score": 3, "retention_score": 3, "share_score": 3},
    ]}
    best, rejected = pick_best_candidate(data)
    assert best["hook_title"] == "B"
    assert [r["hook_title"] for r in rejected] == ["A", "C"]
    assert candidate_weighted_score(best) == pytest.approx(0.45 * 8 + 0.35 * 9 + 0.20 * 9)


def test_pick_best_candidate_single_backward_compat():
    data = {"start_sec": 5, "end_sec": 35, "hook_title": "Solo"}
    best, rejected = pick_best_candidate(data)
    assert best is data and rejected == []


def test_select_viral_clip_parses_candidates(monkeypatch):
    words = [WordTiming(f"w{i}", float(i), float(i) + 0.4) for i in range(120)]
    payload = {"candidates": [
        {"start_sec": 0, "end_sec": 30, "hook_title": "Weak one here",
         "instagram_caption": "x", "hook_score": 2, "retention_score": 2, "share_score": 2},
        {"start_sec": 50, "end_sec": 85, "hook_title": "This changes everything today now really fast wow",
         "instagram_caption": "y #tag", "hook_score": 9, "retention_score": 9, "share_score": 8},
    ]}

    class FakeModels:
        def generate_content(self, model, contents):
            assert "TOP 3" in contents
            assert "best-performing past reels" in contents  # winner examples injected
            return SimpleNamespace(text=json.dumps(payload))

    monkeypatch.setattr(
        "google.genai.Client", lambda api_key: SimpleNamespace(models=FakeModels())
    )
    plan = select_viral_clip(
        words, source_title="t", required_hashtags=["#tag"], min_sec=30, max_sec=60,
        gemini_api_key="test", winner_examples=["Past winner hook"],
    )
    assert plan.start_sec == 50
    assert len(plan.hook_title.split()) <= 7
    assert plan.scores["hook_score"] == 9
    assert plan.rejected_candidates and plan.rejected_candidates[0]["hook_title"] == "Weak one here"


def test_cap_hook_title():
    assert cap_hook_title("one two three") == "one two three"
    assert cap_hook_title("one two three four five six seven eight nine") == "one two three four five six seven"


# --- Phase 2.8 dead-air ------------------------------------------------------

def _words(*spans):
    return [WordTiming(f"w{i}", s, e) for i, (s, e) in enumerate(spans)]


def test_dead_air_segments_and_remap():
    words = _words((0.5, 0.9), (1.0, 1.4), (3.0, 3.4), (3.5, 3.9))  # 1.6s gap
    segments = compute_keep_segments(words, 4.5)
    assert len(segments) == 2
    assert segments[0][0] == pytest.approx(0.38)
    assert segments[1][1] == pytest.approx(4.2)  # trailing trim to last word +0.3
    remapped = remap_words(words, segments)
    assert remapped[0].start == pytest.approx(0.12)
    # third word starts right after first segment length
    seg_len = segments[0][1] - segments[0][0]
    assert remapped[2].start == pytest.approx(seg_len + 0.12)
    assert all(b.start >= a.start for a, b in zip(remapped, remapped[1:]))


def test_dead_air_no_change_cases():
    assert compute_keep_segments([], 30.0) == []
    tight = _words((0.0, 0.4), (0.5, 0.9), (1.0, 29.8))
    assert compute_keep_segments(tight, 30.0) == []


# --- Phase 2.9/2.11 hook banner + caption safe zone --------------------------

def test_ass_hook_three_seconds_and_safe_zone(tmp_path):
    out = tmp_path / "subs.ass"
    build_ass_subtitles(
        _words((0.0, 0.4), (0.5, 0.9)),
        hook_title="one two three four five six seven eight",
        clip_duration=30.0, output_path=out,
    )
    text = out.read_text()
    assert "Dialogue: 1,0:00:00.00,0:00:03.00,Hook" in text
    assert "ONE TWO THREE FOUR FIVE SIX SEVEN" in text
    assert "EIGHT" not in text
    # Caption style MarginV 400 of 1920 = bottom 20.8% kept clear of IG UI
    caption_style = [l for l in text.splitlines() if l.startswith("Style: Caption")][0]
    assert ",400," in caption_style


# --- Phase 2 phash -------------------------------------------------------------

def test_dhash_and_near_duplicate():
    gradient = [[255 - x * 20 for x in range(9)] for _ in range(8)]
    inverse = [[x * 20 for x in range(9)] for _ in range(8)]
    h1, h2 = dhash_from_gray(gradient), dhash_from_gray(inverse)
    assert hamming(h1, h1) == 0
    assert hamming(h1, h2) == 64
    assert find_near_duplicate(h1, [h2, h1 ^ 0b101]) == h1 ^ 0b101
    assert find_near_duplicate(h1, [h2]) is None
    assert find_near_duplicate(None, [h1]) is None


def test_frame_phash_missing_file():
    assert frame_phash(Path("/nonexistent/video.mp4")) is None


def test_state_clip_hashes_roundtrip(tmp_path):
    state = PipelineState()
    state.record_post(source_id="s", campaign_id="c", campaign_title="C",
                      reel_permalink="https://www.instagram.com/reel/X/", submitted=True,
                      hook_title="Hook", clip_duration_sec=32, slot_label="18:00",
                      media_id="m1", phash_value=12345, youtube_video_id="yt1")
    path = tmp_path / "state.json"
    state.save(path)
    loaded = PipelineState.load(path)
    assert loaded.clip_hashes == [12345]
    clip = loaded.posted_clips[0]
    assert clip["hook_title"] == "Hook" and clip["media_id"] == "m1"
    assert clip["youtube_video_id"] == "yt1" and clip["slot_label"] == "18:00"


# --- Phase 3 insights ----------------------------------------------------------

class _FakeResp:
    def __init__(self, payload, status=200):
        self._payload, self.status_code = payload, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise __import__("requests").HTTPError("err")

    def json(self):
        return self._payload


def test_collect_insights_joins_state(monkeypatch, tmp_path):
    def fake_get(url, params=None, timeout=None):
        if url.endswith("/media"):
            return _FakeResp({"data": [{
                "id": "m1", "permalink": "https://www.instagram.com/reel/X/",
                "timestamp": "2026-12-28T12:30:00+0000",
            }]})
        return _FakeResp({"data": [
            {"name": "views", "values": [{"value": 10000}]},
            {"name": "shares", "values": [{"value": 200}]},
            {"name": "saved", "values": [{"value": 100}]},
            {"name": "ig_reels_avg_watch_time", "values": [{"value": 21000}]},
        ]})

    monkeypatch.setattr("cloud_clipper.insights.requests.get", fake_get)
    client = InsightsClient(ig_user_id="u", access_token="tok")
    clips = [{"reel_permalink": "https://www.instagram.com/reel/X/", "campaign_id": "c1",
              "campaign_title": "Camp", "hook_title": "Big hook", "clip_duration_sec": 30,
              "slot_label": "18:00", "submitted": True}]
    data = collect_insights(client, state_posted_clips=clips, existing={"reels": {}})
    entry = data["reels"]["m1"]
    assert entry["metrics"]["views"] == 10000
    assert entry["hook_title"] == "Big hook" and entry["slot_label"] == "18:00"
    path = tmp_path / "insights.json"
    save_insights(path, data)
    assert load_insights(path)["reels"]["m1"]["metrics"]["shares"] == 200
    assert winner_hook_examples(data) == ["Big hook"]


def test_winner_examples_ranking_and_floor():
    insights = {"reels": {
        "a": {"hook_title": "Low", "metrics": {"views": 10000, "shares": 10, "saved": 0}},
        "b": {"hook_title": "High", "metrics": {"views": 10000, "shares": 500, "saved": 500}},
        "c": {"hook_title": "Tiny", "metrics": {"views": 50, "shares": 50, "saved": 50}},
    }}
    assert winner_hook_examples(insights) == ["High", "Low"]


# --- Phase 3 report / ROI -------------------------------------------------------

def _fixture_insights():
    return {"reels": {
        "m1": {"campaign_id": "c1", "campaign_title": "Camp One", "hook_title": "Hook one",
               "clip_duration_sec": 30, "slot_label": "18:00", "submitted": True,
               "metrics": {"views": 20000, "shares": 400, "saved": 200,
                           "ig_reels_avg_watch_time": 21000}},
        "m2": {"campaign_id": "c1", "campaign_title": "Camp One", "hook_title": "Hook two words",
               "clip_duration_sec": 40, "slot_label": "22:00", "submitted": False,
               "metrics": {"views": 10000, "shares": 100, "saved": 50,
                           "ig_reels_avg_watch_time": 20000}},
    }}


def test_weekly_report_and_roi():
    clips = [
        {"campaign_id": "c1", "campaign_title": "Camp One", "submitted": True},
        {"campaign_id": "c1", "campaign_title": "Camp One", "submitted": False},
    ]
    roi = campaign_roi(_fixture_insights(), clips, {"c1": 0.5})
    assert roi[0]["posted"] == 2 and roi[0]["submitted"] == 1 and roi[0]["pending"] == 1
    assert roi[0]["views"] == 30000 and roi[0]["est_credit_usd"] == 15.0
    report = build_weekly_report(_fixture_insights(), clips, {"c1": 0.5}, generated_on="2026-12-29")
    assert "By campaign" in report and "By slot" in report and "Campaign ROI" in report
    assert "Camp One" in report and "60.0" in report  # median watch % of 70 and 50


def test_weekly_report_empty():
    report = build_weekly_report({"reels": {}}, [], {})
    assert "No insights collected yet" in report


# --- Phase 4 YouTube -------------------------------------------------------------

def test_youtube_gated_without_secrets(tmp_path):
    assert not youtube_configured({})
    assert upload_short(tmp_path / "x.mp4", title="t", description="d", env={}) is None


def test_youtube_upload_mocked(tmp_path):
    video = tmp_path / "reel.mp4"
    video.write_bytes(b"\x00" * 1024)
    calls = {}

    class FakeSession:
        def post(self, url, headers=None, json=None, timeout=None):
            calls["init"] = (url, json)
            resp = _FakeResp({})
            resp.headers = {"Location": "https://upload.example/session"}
            return resp

        def put(self, url, headers=None, data=None, timeout=None):
            calls["put_url"] = url
            return _FakeResp({"id": "yt123"})

    env = {"YT_CLIENT_ID": "a", "YT_CLIENT_SECRET": "b", "YT_REFRESH_TOKEN": "c",
           "_access_token": "tok"}
    assert upload_short(video, title="My hook", description="desc", env=env,
                        session=FakeSession()) == "yt123"
    assert "#Shorts" in calls["init"][1]["snippet"]["title"]


# --- Phase 4 pinned comment + disclosure -----------------------------------------

def test_publisher_comment_graceful(monkeypatch):
    def boom(*a, **k):
        raise __import__("requests").ConnectionError("down")

    monkeypatch.setattr("cloud_clipper.instagram_publisher.requests.post", boom)
    pub = InstagramPublisher(ig_user_id="u", access_token="t")
    assert pub.post_comment("m1", "hi") is None
    assert pub.pin_comment("c1") is False


def test_publisher_thumb_offset(monkeypatch):
    seen = {}

    def fake_post(url, data=None, timeout=None):
        seen.setdefault("posts", []).append((url, data))
        if url.endswith("/media"):
            return _FakeResp({"id": "container1"})
        return _FakeResp({"id": "media1"})

    def fake_get(url, params=None, timeout=None):
        if "status_code" in str(params):
            return _FakeResp({"status_code": "FINISHED"})
        return _FakeResp({"permalink": "https://www.instagram.com/reel/Y/"})

    monkeypatch.setattr("cloud_clipper.instagram_publisher.requests.post", fake_post)
    monkeypatch.setattr("cloud_clipper.instagram_publisher.requests.get", fake_get)
    pub = InstagramPublisher(ig_user_id="u", access_token="t")
    permalink, media_id = pub.publish_reel_with_id(
        video_url="https://example.com/v.mp4", caption="c", thumb_offset_ms=4200
    )
    assert media_id == "media1" and permalink.endswith("/Y/")
    assert seen["posts"][0][1]["thumb_offset"] == "4200"


def test_disclosure_and_question():
    campaign = SimpleNamespace(disclosure="")
    cfg = Config()
    assert ensure_disclosure("caption", campaign, cfg).endswith("#ad")
    assert ensure_disclosure("caption #ad", campaign, cfg) == "caption #ad"
    custom = SimpleNamespace(disclosure="Paid partnership with Brand")
    assert ensure_disclosure("caption", custom, cfg).endswith("Paid partnership with Brand")
    q = pinned_comment_question("This changes everything")
    assert "agree or disagree" in q
