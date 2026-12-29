"""Watchdog decisions, cross-campaign download fallback, CR probe endpoint."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from cloud_clipper.config import Config
from cloud_clipper.content_rewards import Campaign
from cloud_clipper.cr_session import probe_and_rotate
from cloud_clipper.downloader import ResolvedSource
from cloud_clipper.main import run_pipeline
from cloud_clipper.watchdog import IST, evaluate_watchdog

DAY = datetime(2026, 12, 29, tzinfo=IST)


def at(hour, minute=0):
    return DAY.replace(hour=hour, minute=minute)


def run(name, created, status="completed"):
    return {"workflowName": name, "createdAt": created.astimezone(timezone.utc).isoformat(),
            "status": status, "event": "schedule"}


# --- watchdog ---------------------------------------------------------------

def test_missing_clip_slot_dispatches_after_45_min():
    report = evaluate_watchdog([], {}, now=at(18, 50))
    disp = {(d.slot, d.dispatch_workflow) for d in report.dispatches}
    assert ("clip-18", "clip_and_post.yml") in disp
    assert ("health", "health_check.yml") in disp  # 16:30 also missing


def test_not_due_before_45_min():
    report = evaluate_watchdog([], {}, now=at(18, 30))
    assert not [d for d in report.dispatches if d.slot == "clip-18"]


def test_existing_run_covers_slot():
    runs = [run("Cloud Clip & Post (@thedailybyte__)", at(18, 2)),
            run("DailyByte health check + IG token refresh", at(16, 31))]
    report = evaluate_watchdog(runs, {}, now=at(18, 50))
    assert report.dispatches == []
    assert {d.slot: d.status for d in report.decisions}["clip-18"] == "ok"


def test_in_progress_blocks_dispatch():
    runs = [run("Cloud Clip & Post (@thedailybyte__)", at(17, 0), status="in_progress")]
    report = evaluate_watchdog(runs, {}, now=at(18, 50))
    clip = [d for d in report.decisions if d.slot == "clip-18"][0]
    assert clip.status == "blocked"


def test_daily_cap_blocks_dispatch():
    state = {"daily_post_counts": {"2026-12-29": 2}}
    report = evaluate_watchdog([], state, now=at(18, 50))
    clip = [d for d in report.decisions if d.slot == "clip-18"][0]
    assert clip.status == "blocked" and "cap" in clip.reason


def test_published_ledger_blocks_dispatch():
    state = {"slot_ledger": {"2026-12-29T18:00IST:c1": {"status": "published"}}}
    report = evaluate_watchdog([], state, now=at(18, 50))
    clip = [d for d in report.decisions if d.slot == "clip-18"][0]
    assert clip.status == "blocked"


def test_buffer_miss_is_alert_only():
    report = evaluate_watchdog([], {}, now=at(12, 50))
    buf = [d for d in report.decisions if d.slot == "buffer"][0]
    assert buf.status == "missing_alert" and buf.dispatch_workflow is None


def test_stale_miss_not_dispatched_next_morning():
    report = evaluate_watchdog([], {}, now=at(9, 0) + timedelta(days=1))
    assert report.dispatches == []


def test_late_22_slot_caught_after_midnight():
    report = evaluate_watchdog([], {}, now=at(0, 50) + timedelta(days=1))
    assert ("clip-22", "clip_and_post.yml") in {
        (d.slot, d.dispatch_workflow) for d in report.dispatches
    }


# --- CR probe endpoint --------------------------------------------------------

def test_probe_defaults_to_campaigns_endpoint():
    seen = {}

    def fake_get(url, *, headers, timeout=15):
        seen["url"] = url
        return SimpleNamespace(status_code=200, headers={"content-type": "application/json"})

    result = probe_and_rotate(cookie_header="sess=abc", get=fake_get)
    assert result.severity == "ok"
    assert seen["url"].endswith("/api/campaigns?status=active")


def test_probe_uses_configured_endpoint_url():
    seen = {}

    def fake_get(url, *, headers, timeout=15):
        seen["url"] = url
        return SimpleNamespace(status_code=200, headers={"content-type": "application/json"})

    probe_and_rotate(
        cookie_header="sess=abc",
        probe_url="https://contentrewards.com/api/custom-campaigns",
        get=fake_get,
    )
    assert seen["url"] == "https://contentrewards.com/api/custom-campaigns"


# --- cross-campaign download fallback -----------------------------------------

def _campaign(cid, title, url):
    return Campaign(
        id=cid, title=title, description="", niche_tags=[], rpm_usd=1.0,
        remaining_budget_usd=100.0, source_urls=[url], platforms=["instagram"],
    )


def test_download_failure_falls_through_to_next_campaign(tmp_path: Path, monkeypatch, caplog):
    caplog.set_level("INFO")
    campaigns = [
        _campaign("c-dropbox", "Dropbox Campaign", "https://dropbox.example/v1"),
        _campaign("c-good", "Good Campaign", "https://youtube.com/watch?v=good"),
    ]
    monkeypatch.setattr(
        "cloud_clipper.main.ContentRewardsClient.fetch_active_campaigns",
        lambda self: campaigns,
    )
    monkeypatch.setattr(
        "cloud_clipper.main.resolve_source_videos",
        lambda url, **kw: [ResolvedSource(url.rsplit("/", 1)[-1], "T", url, 600)],
    )
    attempts = []

    def fake_download(source_url, work_dir, *, max_duration_seconds, resolved):
        attempts.append(source_url)
        if "dropbox" in source_url:
            raise RuntimeError("dropbox download crashed")
        return SimpleNamespace(
            source_id=resolved.video_id, title="T", source_url=source_url,
            video_path=tmp_path / "v.mp4", audio_path=tmp_path / "a.mp3",
        )

    monkeypatch.setattr("cloud_clipper.main.download_source", fake_download)
    monkeypatch.setattr(
        "cloud_clipper.main.transcribe_with_groq",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("stop after download")),
    )
    config = Config(state_path=str(tmp_path / "state.json"), work_dir=str(tmp_path / "work"))
    with pytest.raises(RuntimeError, match="stop after download"):
        run_pipeline(config)
    assert attempts == ["https://dropbox.example/v1", "https://youtube.com/watch?v=good"]
    assert "falling through to next eligible campaign" in caplog.text


def test_all_campaigns_download_fail_then_buffer_or_raise(tmp_path: Path, monkeypatch):
    campaigns = [
        _campaign("c1", "One", "https://dropbox.example/v1"),
        _campaign("c2", "Two", "https://dropbox.example/v2"),
    ]
    monkeypatch.setattr(
        "cloud_clipper.main.ContentRewardsClient.fetch_active_campaigns",
        lambda self: campaigns,
    )
    monkeypatch.setattr(
        "cloud_clipper.main.resolve_source_videos",
        lambda url, **kw: [ResolvedSource(url.rsplit("/", 1)[-1], "T", url, 600)],
    )
    attempts = []

    def fake_download(source_url, work_dir, *, max_duration_seconds, resolved):
        attempts.append(source_url)
        raise RuntimeError("host down")

    monkeypatch.setattr("cloud_clipper.main.download_source", fake_download)
    config = Config(state_path=str(tmp_path / "state.json"), work_dir=str(tmp_path / "work"))
    with pytest.raises(RuntimeError, match="host down"):
        run_pipeline(config)
    assert len(attempts) == 2  # both campaigns tried, bounded, no loop
