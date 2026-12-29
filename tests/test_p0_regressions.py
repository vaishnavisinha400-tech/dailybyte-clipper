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
        url = "https://example.test/api/campaigns/camp1/submissions"
        text = '{"ok": true}'
        headers = {"content-type": "application/json"}
        def raise_for_status(self): pass
        def json(self): return {"ok": True}

    def fake_post(url, json=None, timeout=None, headers=None):
        seen.update(url=url, json=json, headers=headers)
        return Resp()

    monkeypatch.setattr(c.session, "post", fake_post)
    assert c.submit_clip("camp1", "https://instagram.com/reel/x") is True
    assert seen["url"].endswith("/api/campaigns/camp1/submissions")
    assert seen["json"] == {"platform": "instagram", "url": "https://instagram.com/reel/x"}
    assert seen["headers"]["Origin"] == "https://example.test"
    assert seen["headers"]["Referer"] == "https://example.test/c/campaigns/camp1"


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


def test_gta_campaign_permanently_excluded():
    from cloud_clipper.content_rewards import Campaign, is_excluded_campaign, select_campaigns_for_run
    gta = Campaign(id="gta1", title="GTA VI Clipping", description="Grand Theft Auto clips",
                   niche_tags=[], rpm_usd=1.0, source_urls=["https://example.test"], remaining_budget_usd=100, platforms=["Instagram"])
    ok = Campaign(id="ok1", title="Tech Clipping", description="AI clips",
                  niche_tags=[], rpm_usd=1.0, source_urls=["https://example.test"], remaining_budget_usd=100, platforms=["Instagram"])
    assert is_excluded_campaign(gta) is True
    assert is_excluded_campaign(ok) is False
    assert [c.id for c, _ in select_campaigns_for_run([gta, ok])] == ["ok1"]


def test_posts_today_by_campaign():
    from cloud_clipper.state import PipelineState
    s = PipelineState(posted_clips=[
        {"date": "2026-12-28", "campaign_id": "a"},
        {"date": "2026-12-28", "campaign_id": "a"},
        {"date": "2026-12-27", "campaign_id": "b"},
    ])
    assert s.posts_today_by_campaign("2026-12-28") == {"a": 2}


def test_fallback_campaign_extracts_cr_uuid():
    from cloud_clipper.content_rewards import _load_fallback_campaigns_from_json
    camps = {c.id: c for c in _load_fallback_campaigns_from_json()}
    assert camps["mon-tue-wed-10pm-campaign"].cr_id == "d71362ee-26cf-40a1-9a83-ab526625d197"
    assert camps["thu-fri-sat-6pm-campaign"].cr_id == "f85b41dd-a240-403a-847f-e50d83133d31"
