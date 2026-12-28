"""Phase 1 reliability: idempotency, reconciliation, buffer, token, health."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from cloud_clipper import buffer_queue
from cloud_clipper.config import Config
from cloud_clipper.health import (
    check_campaigns_file,
    check_content_rewards,
    check_ig,
    summarize,
)
from cloud_clipper.ig_token import (
    days_until_expiry,
    refresh_if_needed,
    save_token_state,
    should_refresh,
)
from cloud_clipper.state import PipelineState

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)


# --- Idempotency ledger ------------------------------------------------------

def test_claim_slot_blocks_duplicate_publish(tmp_path: Path) -> None:
    state = PipelineState()
    assert state.claim_slot("2026-12-28T22:00IST:c1", campaign_id="c1") is None
    state.record_post(
        source_id="s1", campaign_id="c1", campaign_title="T",
        reel_permalink="https://www.instagram.com/reel/AAA/", submitted=True,
        slot_key="2026-12-28T22:00IST:c1",
    )
    existing = state.claim_slot("2026-12-28T22:00IST:c1", campaign_id="c1")
    assert existing is not None
    assert existing["status"] == "published"
    # A different slot for the same campaign is still allowed.
    assert state.claim_slot("2026-12-29T18:00IST:c1", campaign_id="c1") is None
    # Ledger survives save/load.
    path = tmp_path / "state.json"
    state.save(path)
    loaded = PipelineState.load(path)
    assert loaded.slot_record("2026-12-28T22:00IST:c1")["status"] == "published"


def test_failed_slot_can_be_retried_and_record_post_dedupes() -> None:
    state = PipelineState()
    state.claim_slot("k", campaign_id="c1")
    state.mark_slot("k", status="failed")
    assert state.claim_slot("k", campaign_id="c1") is None
    for _ in range(2):
        state.record_post(
            source_id="s1", campaign_id="c1", campaign_title="T",
            reel_permalink="https://www.instagram.com/reel/BBB/", submitted=False,
            slot_key="k", cr_campaign_id="123e4567-e89b-12d3-a456-426614174000",
        )
    assert len(state.posted_clips) == 1
    assert state.posts_today() == 1


def test_pending_submissions_recent_only_and_mark_submitted() -> None:
    state = PipelineState()
    state.record_post(
        source_id="s1", campaign_id="c1", campaign_title="T",
        reel_permalink="https://www.instagram.com/reel/CCC/", submitted=False,
        cr_campaign_id="123e4567-e89b-12d3-a456-426614174000",
    )
    state.posted_clips.append({
        "date": "2020-01-01", "timestamp": "2020-01-01T00:00:00+00:00",
        "source_id": "old", "campaign_id": "c1", "campaign_title": "T",
        "reel_permalink": "https://www.instagram.com/reel/OLD/", "submitted": False,
    })
    pending = state.pending_submissions()
    assert [c["reel_permalink"] for c in pending] == ["https://www.instagram.com/reel/CCC/"]
    assert state.mark_submitted("https://www.instagram.com/reel/CCC/")
    assert state.pending_submissions() == []


def test_reconcile_pending_submissions_retries_and_persists(tmp_path: Path, monkeypatch) -> None:
    import cloud_clipper.main as main

    state = PipelineState()
    state.record_post(
        source_id="s1", campaign_id="slug", campaign_title="T",
        reel_permalink="https://www.instagram.com/reel/DDD/", submitted=False,
        cr_campaign_id="123e4567-e89b-12d3-a456-426614174001",
    )
    calls = []
    monkeypatch.setattr(
        main, "_submit_with_retry",
        lambda client, cid, url, **kw: calls.append((cid, url)) or True,
    )
    config = Config(state_path=str(tmp_path / "state.json"))
    main._reconcile_pending_submissions(state, object(), config, SimpleNamespace())
    assert calls == [("123e4567-e89b-12d3-a456-426614174001", "https://www.instagram.com/reel/DDD/")]
    loaded = PipelineState.load(tmp_path / "state.json")
    assert loaded.posted_clips[0]["submitted"] is True


# --- Buffer queue ------------------------------------------------------------

def test_buffer_enqueue_peek_consume_prune(tmp_path: Path) -> None:
    path = tmp_path / "buffer.json"
    buffer_queue.enqueue(
        path, video_url="https://example.test/a.mp4", caption="cap",
        campaign_id="c1", cr_campaign_id="uuid1", now=NOW - timedelta(days=30),
    )
    buffer_queue.enqueue(
        path, video_url="https://example.test/b.mp4", caption="cap2",
        campaign_id="c2", now=NOW,
    )
    # Stale entry is not peeked; fresh one is.
    entry = buffer_queue.peek_ready(path, now=NOW)
    assert entry["video_url"] == "https://example.test/b.mp4"
    assert buffer_queue.mark_consumed(path, entry["video_url"], now=NOW)
    assert buffer_queue.peek_ready(path, now=NOW) is None
    assert buffer_queue.prune(path, now=NOW) == 2
    assert buffer_queue.load_buffer(path) == []


def test_publish_buffered_clip_posts_and_consumes(tmp_path: Path, monkeypatch) -> None:
    import cloud_clipper.main as main

    buffer_path = tmp_path / "buffer.json"
    buffer_queue.enqueue(
        buffer_path, video_url="https://example.test/b.mp4", caption="cap",
        campaign_id="c2", cr_campaign_id="uuid2", campaign_title="Camp",
        source_id="src1", hook_title="Hook",
    )
    published = {}

    class FakePublisher:
        def __init__(self, **kwargs):
            pass

        def publish_reel_with_id(self, *, video_url, caption, thumb_offset_ms=None):
            published["video_url"] = video_url
            return "https://www.instagram.com/reel/EEE/", "media-eee"

        def post_comment(self, media_id, message):
            return "comment-1"

        def pin_comment(self, comment_id):
            return True

    monkeypatch.setattr(main, "InstagramPublisher", FakePublisher)
    monkeypatch.setattr(main, "_submit_with_retry", lambda *a, **kw: True)
    config = Config(
        state_path=str(tmp_path / "state.json"),
        buffer_queue_path=str(buffer_path),
        slot_label="22:00",
    )
    state = PipelineState()
    notifier = SimpleNamespace(notify_success=lambda **kw: None, notify_error=lambda *a: None)
    assert main._publish_buffered_clip(config, state, object(), notifier, reason="test") == 0
    assert published["video_url"] == "https://example.test/b.mp4"
    assert buffer_queue.peek_ready(buffer_path) is None
    assert state.posted_clips[0]["submitted"] is True
    # Second call: buffer empty -> None (caller re-raises original failure).
    assert main._publish_buffered_clip(config, state, object(), notifier, reason="test") is None


# --- IG token ----------------------------------------------------------------

def test_should_refresh_thresholds(tmp_path: Path) -> None:
    path = tmp_path / "ig.json"
    save_token_state(path, refreshed_at=NOW, expires_at=NOW + timedelta(days=60))
    state = json.loads(path.read_text())
    assert days_until_expiry(state, NOW) == 60
    assert should_refresh(state, NOW)[0] is False
    assert should_refresh(state, NOW + timedelta(days=50))[0] is True  # 10 days left
    assert should_refresh({}, NOW)[0] is True  # unknown, never refreshed
    recent = {"refreshed_at": NOW.isoformat()}
    assert should_refresh(recent, NOW + timedelta(days=3))[0] is False
    assert should_refresh(recent, NOW + timedelta(days=8))[0] is True


def test_refresh_if_needed_updates_secret_without_logging_token(tmp_path: Path) -> None:
    path = tmp_path / "ig.json"

    def fake_get(url, params=None, timeout=None):
        assert "refresh_access_token" in url
        return SimpleNamespace(
            status_code=200,
            json=lambda: {"access_token": "NEW-SECRET-VALUE", "expires_in": 5184000},
        )

    secret_calls = []

    def fake_runner(cmd, input=None, text=None, capture_output=None, timeout=None):
        secret_calls.append((cmd, input))
        return SimpleNamespace(returncode=0, stderr="")

    code, message = refresh_if_needed(
        access_token="OLD-SECRET-VALUE", state_path=path,
        repo="owner/repo", has_secret_write_token=True,
        now=NOW, get=fake_get, runner=fake_runner,
    )
    assert code == 0
    assert "NEW-SECRET-VALUE" not in message and "OLD-SECRET-VALUE" not in message
    assert secret_calls[0][1] == "NEW-SECRET-VALUE"  # value via stdin only
    assert "NEW-SECRET-VALUE" not in path.read_text()  # state file is non-secret
    # Not due again immediately after refresh.
    code2, _ = refresh_if_needed(
        access_token="x", state_path=path, repo="owner/repo",
        has_secret_write_token=True, now=NOW, get=fake_get, runner=fake_runner,
    )
    assert code2 == 0 and len(secret_calls) == 1


def test_refresh_due_without_secret_token_alerts(tmp_path: Path) -> None:
    code, message = refresh_if_needed(
        access_token="tok", state_path=tmp_path / "ig.json",
        repo="owner/repo", has_secret_write_token=False, now=NOW,
    )
    assert code == 2
    assert "REPO_SECRETS_TOKEN" in message


# --- Health checks -----------------------------------------------------------

def test_health_ig_and_cr_and_campaigns(tmp_path: Path) -> None:
    def fake_get(url, params=None, timeout=None):
        return SimpleNamespace(status_code=200, json=lambda: {"username": "thedailybyte__"})

    results = check_ig("tok", token_state_path=tmp_path / "ig.json", now=NOW, get=fake_get)
    assert results[0].severity == "ok"
    assert results[1].severity == "warn"  # expiry unknown

    bad = check_ig("", token_state_path=tmp_path / "ig.json", now=NOW, get=fake_get)
    assert bad[0].severity == "critical"

    cr_ok = check_content_rewards(
        has_credentials=True,
        fetch_campaigns=lambda: [SimpleNamespace(status="active", remaining_budget_usd=100)],
    )
    assert cr_ok[0].severity == "ok"
    cr_bad = check_content_rewards(
        has_credentials=True,
        fetch_campaigns=lambda: (_ for _ in ()).throw(RuntimeError("expired")),
    )
    assert cr_bad[0].severity == "critical"
    assert check_content_rewards(has_credentials=False, fetch_campaigns=None)[0].severity == "critical"

    campaigns_path = tmp_path / "campaigns.json"
    campaigns_path.write_text(json.dumps({
        "generated": (NOW - timedelta(days=30)).isoformat(),
        "campaigns": [{"status": "active"}],
    }))
    stale = check_campaigns_file(campaigns_path, now=NOW)
    assert stale[-1].severity == "critical"
    exit_code, summary = summarize(results + cr_bad)
    assert exit_code == 1 and "CRITICAL" in summary


def test_prepare_buffer_mode_queues_without_posting(tmp_path: Path, monkeypatch) -> None:
    import cloud_clipper.main as main
    from cloud_clipper.downloader import ResolvedSource

    def fail_discovery(self):
        raise RuntimeError("endpoint unavailable")

    monkeypatch.setattr("cloud_clipper.main.ContentRewardsClient.fetch_active_campaigns", fail_discovery)
    monkeypatch.setattr(
        "cloud_clipper.main.resolve_source_videos",
        lambda url, **kw: [ResolvedSource("vid1", "Video 1", "https://www.youtube.com/watch?v=vid1", 600)],
    )
    monkeypatch.setattr(
        "cloud_clipper.main.download_source",
        lambda url, work_dir, **kw: SimpleNamespace(
            source_id="vid1", title="Video 1",
            video_path=tmp_path / "v.mp4", audio_path=tmp_path / "a.mp3",
        ),
    )
    monkeypatch.setattr("cloud_clipper.main.transcribe_with_groq", lambda *a, **kw: [])
    monkeypatch.setattr(
        "cloud_clipper.main.select_viral_clip",
        lambda *a, **kw: SimpleNamespace(
            hook_title="Hook", instagram_caption="caption #tag",
            start_sec=0, end_sec=30, words=[],
        ),
    )
    monkeypatch.setattr("cloud_clipper.main.render_vertical_reel", lambda *a, **kw: None)
    monkeypatch.setattr("cloud_clipper.main._overlay_background_audio", lambda path, work_dir: path)

    class FakeStorage:
        def __init__(self, **kwargs):
            pass

        def upload_mp4(self, path, tag):
            return ("https://example.test/buffer.mp4", 42, tag)

    monkeypatch.setattr("cloud_clipper.main.GitHubReleaseStorage", FakeStorage)
    # Publishing must never happen in prepare mode.
    monkeypatch.setattr(
        "cloud_clipper.main.InstagramPublisher",
        lambda **kw: (_ for _ in ()).throw(AssertionError("must not publish")),
    )
    config = Config(
        state_path=str(tmp_path / "state.json"),
        work_dir=str(tmp_path / "work"),
        buffer_queue_path=str(tmp_path / "buffer.json"),
        prepare_buffer_count=1,
        target_campaign_source_urls=["https://youtube.com/@TJRTrades"],
        fallback_campaign_tjr=True,
    )
    assert main.run_pipeline(config) == 0
    entry = buffer_queue.peek_ready(tmp_path / "buffer.json")
    assert entry is not None
    assert entry["video_url"] == "https://example.test/buffer.mp4"
    assert entry["source_id"] == "vid1"
    assert PipelineState.load(tmp_path / "state.json").has_processed_source("vid1")
