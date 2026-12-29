"""Pending-submission fix: ordering, classification, response kinds, alerts."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from cloud_clipper.content_rewards import (
    ContentRewardsClient,
    EndpointNotFoundError,
    ManualCheckRequiredError,
    SessionExpiredError,
    SubmissionRejectedError,
    classify_html_response,
)
from cloud_clipper.cr_auth import ContentRewardsAuthManager
from cloud_clipper.health import check_content_rewards, check_state_file
from cloud_clipper.main import _reconcile_pending_submissions
from cloud_clipper.state import PipelineState, submission_counts, submission_status

NOW = datetime(2026, 12, 29, 18, 0, tzinfo=timezone.utc)
UUID = "a2730f07-3202-4e24-8b92-9d7a34e29383"


def clip(*, days_ago=0, cr_id=UUID, attempts=1, submitted=False, reel="https://instagram.com/reel/x"):
    return {
        "timestamp": (NOW - timedelta(days=days_ago)).isoformat(),
        "campaign_id": cr_id,
        "cr_campaign_id": cr_id if "-" in cr_id and len(cr_id) == 36 else "",
        "reel_permalink": reel,
        "submitted": submitted,
        "submit_attempts": attempts,
    }


def test_classification_actionable_manual_expired_submitted():
    assert submission_status(clip(days_ago=1), now=NOW) == "actionable"
    assert submission_status(clip(days_ago=1, cr_id="thu-6pm-slug"), now=NOW) == "manual"
    assert submission_status(clip(days_ago=1, attempts=5), now=NOW) == "manual"
    assert submission_status(clip(days_ago=8), now=NOW) == "expired"
    assert submission_status(clip(days_ago=30, submitted=True), now=NOW) == "submitted"
    counts = submission_counts(
        [clip(days_ago=1), clip(days_ago=1, cr_id="slug"), clip(days_ago=9), clip(submitted=True)],
        now=NOW,
    )
    assert counts == {"submitted": 1, "actionable": 1, "manual": 1, "expired": 1}


def test_pending_submissions_newest_first():
    state = PipelineState(posted_clips=[
        clip(days_ago=6, reel="https://instagram.com/reel/old"),
        clip(days_ago=0, reel="https://instagram.com/reel/new"),
        clip(days_ago=2, reel="https://instagram.com/reel/mid"),
        clip(days_ago=0, cr_id="slug-only", reel="https://instagram.com/reel/manual"),
    ])
    pending = state.pending_submissions(now=NOW)
    assert [c["reel_permalink"].rsplit("/", 1)[-1] for c in pending] == ["new", "mid", "old"]


class FakeResp:
    def __init__(self, status=200, ctype="application/json", text='{"ok": true}', url="https://contentrewards.com/api/x", payload=None):
        self.status_code = status
        self.headers = {"content-type": ctype}
        self.text = text
        self.url = url
        self._payload = payload if payload is not None else {"ok": True}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


def client_returning(resp):
    c = ContentRewardsClient("https://contentrewards.com", cookie="session=x")
    c.session.post = lambda *a, **k: resp
    return c


def test_login_html_is_unauthenticated():
    assert classify_html_response(200, "https://contentrewards.com/login", "<html>Sign in</html>") == "unauthenticated"
    c = client_returning(FakeResp(ctype="text/html", text="<html>Log in to Content Rewards</html>",
                                  url="https://contentrewards.com/login"))
    with pytest.raises(SessionExpiredError):
        c.submit_clip(UUID, "https://instagram.com/reel/x")


def test_html_404_is_endpoint_not_found_not_session_expired():
    assert classify_html_response(404, "https://contentrewards.com/api/campaigns/x/submissions",
                                  "<html>Not Found</html>") == "not_found"
    c = client_returning(FakeResp(status=404, ctype="text/html", text="<html>404</html>",
                                  url=f"https://contentrewards.com/api/campaigns/{UUID}/submissions"))
    with pytest.raises(EndpointNotFoundError):
        c.submit_clip(UUID, "https://instagram.com/reel/x")


def test_challenge_and_json_error_and_204():
    c = client_returning(FakeResp(ctype="text/html", text="<html>captcha verify you are human</html>"))
    with pytest.raises(ManualCheckRequiredError):
        c.submit_clip(UUID, "https://instagram.com/reel/x")
    c = client_returning(FakeResp(payload={"success": False, "error": "duplicate"}))
    with pytest.raises(SubmissionRejectedError):
        c.submit_clip(UUID, "https://instagram.com/reel/x")
    c = client_returning(FakeResp(status=204, text="", payload={}))
    assert c.submit_clip(UUID, "https://instagram.com/reel/x") is True


def test_health_fallback_is_warn_not_session_valid():
    campaign = SimpleNamespace(status="active", remaining_budget_usd=100)
    results = check_content_rewards(
        has_credentials=True,
        fetch_campaigns=lambda: [campaign],
        campaigns_source=lambda: "fallback_404",
    )
    assert results[0].severity == "warn"
    assert "UNPROVEN" in results[0].message
    live = check_content_rewards(
        has_credentials=True, fetch_campaigns=lambda: [campaign], campaigns_source="live"
    )
    assert live[0].severity == "ok"


def test_health_state_file_split_counts(tmp_path):
    path = tmp_path / "state.json"
    path.write_text(json.dumps({"posted_clips": [
        clip(days_ago=0), clip(days_ago=1, cr_id="slug"), clip(days_ago=10), clip(submitted=True),
    ]}))
    [result] = check_state_file(path, now=NOW)
    assert result.severity == "warn"
    assert "1 actionable, 1 manual, 1 expired, 1 submitted" in result.message


class FakeNotifier:
    def __init__(self):
        self.errors = []

    def notify_error(self, title, body):
        self.errors.append((title, body))


def test_reconcile_newest_first_alerts_same_day_once_and_breaks_on_endpoint(tmp_path):
    clips = [
        clip(days_ago=6, reel="https://instagram.com/reel/old"),
        clip(days_ago=0, reel="https://instagram.com/reel/new"),
        clip(days_ago=1, reel="https://instagram.com/reel/mid"),
    ]
    state = PipelineState(posted_clips=[dict(c) for c in clips])
    calls = []

    class Client:
        def submit_clip(self, cr_id, reel):
            calls.append(reel)
            raise EndpointNotFoundError("endpoint not found (HTTP 404)")

    config = SimpleNamespace(
        dry_run=False, prepare_buffer_count=0, state_path=str(tmp_path / "state.json")
    )
    notifier = FakeNotifier()
    _reconcile_pending_submissions(state, Client(), config, notifier, now=NOW)
    # Newest first; systemic endpoint failure stops batch, budgets preserved.
    assert calls == ["https://instagram.com/reel/new"]
    by_reel = {c["reel_permalink"]: c for c in state.posted_clips}
    assert by_reel["https://instagram.com/reel/mid"]["submit_attempts"] == 1
    assert "EndpointNotFoundError" in by_reel["https://instagram.com/reel/new"]["last_submit_error"]
    # Same-day failure alerted immediately, once.
    assert len(notifier.errors) == 1
    assert "Today" in notifier.errors[0][0]
    _reconcile_pending_submissions(state, Client(), config, notifier, now=NOW + timedelta(minutes=20))
    assert len(notifier.errors) == 1  # deduped same IST day


def test_cookie_header_filters_domain_expiry_and_dupes():
    mgr = ContentRewardsAuthManager(cookie_secret="")
    headers = mgr._build_headers_from_cookies([
        {"name": "session", "value": "stale", "domain": ".contentrewards.com", "expires": 1},
        {"name": "session", "value": "live", "domain": ".contentrewards.com", "expires": 4102444800},
        {"name": "other", "value": "x", "domain": ".example.com", "expires": 4102444800},
        {"name": "csrf", "value": "y", "domain": "contentrewards.com", "expires": -1},
    ])
    assert headers == {"Cookie": "session=live; csrf=y"}
