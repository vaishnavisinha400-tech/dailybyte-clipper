"""Campaign rotation: 18:00 and 22:00 slots must not always reuse one campaign."""
from datetime import datetime
from zoneinfo import ZoneInfo

from cloud_clipper.content_rewards import (
    _load_fallback_campaigns_from_json,
    _parse_time_slot_hours,
    select_campaigns_for_run,
)

IST = ZoneInfo("Asia/Kolkata")


def _pick(now, posts_today=None, campaigns=None):
    campaigns = campaigns if campaigns is not None else _load_fallback_campaigns_from_json()
    eligible = select_campaigns_for_run(
        campaigns, now=now, posts_today_by_campaign=posts_today or {}
    )
    assert eligible, "expected at least one eligible campaign"
    return eligible[0][0].id


def test_string_time_slots_parse_to_hours():
    assert _parse_time_slot_hours(["18:00", "22:02"]) == [18, 22]
    assert _parse_time_slot_hours([18, 22.0, "18"]) == [18, 22]
    assert _parse_time_slot_hours(["bogus", "25:00", "18:99", None]) == []


def test_fallback_campaigns_carry_parsed_slots():
    camps = {c.id: c for c in _load_fallback_campaigns_from_json()}
    assert camps["thu-fri-sat-6pm-campaign"].time_slots == [18]
    assert camps["thu-fri-sat-10pm-campaign"].time_slots == [22, 18]
    assert camps["mon-tue-wed-10pm-campaign"].time_slots == [22, 18]
    assert camps["reach-after-campaign"].time_slots == [18, 22]


def test_monday_slots_rotate_between_campaigns():
    # 2026-12-28 is a Monday: Mon/Tue/Wed 10pm + After Reach are eligible.
    first = _pick(datetime(2026, 12, 28, 18, 0, tzinfo=IST))
    second = _pick(
        datetime(2026, 12, 28, 22, 0, tzinfo=IST), posts_today={first: 1}
    )
    assert {first, second} == {"mon-tue-wed-10pm-campaign", "reach-after-campaign"}


def test_thursday_slots_rotate_between_campaigns():
    # 2026-12-31 is a Thursday: Thu/Fri/Sat 6pm + Thu/Fri/Sat 10pm eligible.
    first = _pick(datetime(2026, 12, 31, 18, 0, tzinfo=IST))
    second = _pick(
        datetime(2026, 12, 31, 22, 0, tzinfo=IST), posts_today={first: 1}
    )
    assert first == "thu-fri-sat-6pm-campaign"
    assert second == "thu-fri-sat-10pm-campaign"


def test_single_eligible_campaign_can_post_twice():
    camps = [
        c for c in _load_fallback_campaigns_from_json()
        if c.id == "mon-tue-wed-10pm-campaign"
    ]
    first = _pick(datetime(2026, 12, 28, 18, 0, tzinfo=IST), campaigns=camps)
    second = _pick(
        datetime(2026, 12, 28, 22, 0, tzinfo=IST),
        posts_today={first: 1},
        campaigns=camps,
    )
    assert first == second == "mon-tue-wed-10pm-campaign"


def test_off_day_campaign_never_steals_slot():
    # Monday 22:00, both Monday campaigns already posted once: an unposted
    # Thursday campaign must not outrank them.
    pick = _pick(
        datetime(2026, 12, 28, 22, 0, tzinfo=IST),
        posts_today={"mon-tue-wed-10pm-campaign": 1, "reach-after-campaign": 1},
    )
    assert pick in {"mon-tue-wed-10pm-campaign", "reach-after-campaign"}
