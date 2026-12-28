"""P0 regression tests (2026-12-28): submission auth, Drive dedupe, atomic state."""
from cloud_clipper.content_rewards import ContentRewardsClient
from cloud_clipper.state import PipelineState


def test_client_uses_configured_cookie_and_bearer():
    c = ContentRewardsClient("https://example.test", cookie="session=abc", bearer="tok")
    assert c.session.headers["Cookie"] == "session=abc"
    assert c.session.headers["Authorization"] == "Bearer tok"


def test_submit_clip_posts_to_campaign_endpoint(monkeypatch):
    c = ContentRewardsClient("https://example.test", cookie="session=abc")
    seen = {}

    class Resp:
        status_code = 200
        headers = {"content-type": "application/json"}
        def raise_for_status(self): pass
        def json(self): return {"ok": True}

    def fake_post(url, json=None, timeout=None):
        seen.update(url=url, json=json)
        return Resp()

    monkeypatch.setattr(c.session, "post", fake_post)
    assert c.submit_clip("camp1", "https://instagram.com/reel/x") is True
    assert seen["url"].endswith("/api/campaigns/camp1/submissions")
    assert seen["json"] == {"platform": "instagram", "url": "https://instagram.com/reel/x"}


def test_drive_pool_dedupe_filter():
    state = PipelineState(processed_sources=["drive1"])
    pool = [("u1", type("R", (), {"video_id": "drive1"})()),
            ("u2", type("R", (), {"video_id": "drive2"})())]
    filtered = [(u, r) for (u, r) in pool if not state.has_processed_source(r.video_id)]
    assert [r.video_id for _, r in filtered] == ["drive2"]


def test_state_save_is_atomic_and_roundtrips(tmp_path):
    p = tmp_path / "state.json"
    s = PipelineState()
    s.record_post(source_id="s1", campaign_id="c1", campaign_title="T",
                  reel_permalink="https://instagram.com/reel/x", submitted=True)
    s.save(p)
    assert not (tmp_path / "state.json.tmp").exists()
    loaded = PipelineState.load(p)
    assert loaded.has_processed_source("s1")
    assert loaded.posted_clips[0]["submitted"] is True
