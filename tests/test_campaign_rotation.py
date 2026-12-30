"""Alternate-days campaign rotation: one campaign per day, switch next day."""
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


def test_both_slots_same_campaign_same_day():
    # Thu 2026-12-31: 18:00 pick must repeat at 22:00 even after posting.
    first = _pick(datetime(2026, 12, 31, 18, 0, tzinfo=IST))
    second = _pick(
        datetime(2026, 12, 31, 22, 0, tzinfo=IST), posts_today={first: 1}
    )
    assert first == second
    assert first in {"thu-fri-sat-6pm-campaign", "thu-fri-sat-10pm-campaign"}


def test_thursday_vs_friday_alternate():
    thu = _pick(datetime(2026, 12, 31, 18, 0, tzinfo=IST))
    fri = _pick(datetime(2027, 1, 1, 18, 0, tzinfo=IST))
    sat = _pick(datetime(2027, 1, 2, 18, 0, tzinfo=IST))
    assert thu != fri
    assert sat == thu
    assert {thu, fri} == {"thu-fri-sat-6pm-campaign", "thu-fri-sat-10pm-campaign"}


def test_monday_vs_tuesday_alternate():
    mon = _pick(datetime(2027, 1, 4, 18, 0, tzinfo=IST))
    tue = _pick(datetime(2027, 1, 5, 18, 0, tzinfo=IST))
    wed = _pick(datetime(2027, 1, 6, 18, 0, tzinfo=IST))
    assert mon != tue
    assert wed == mon
    assert {mon, tue} == {"mon-tue-wed-10pm-campaign", "reach-after-campaign"}


def test_single_eligible_campaign_posts_both_slots():
    camps = [
        c for c in _load_fallback_campaigns_from_json()
        if c.id == "mon-tue-wed-10pm-campaign"
    ]
    first = _pick(datetime(2027, 1, 4, 18, 0, tzinfo=IST), campaigns=camps)
    second = _pick(
        datetime(2027, 1, 4, 22, 0, tzinfo=IST),
        posts_today={first: 1},
        campaigns=camps,
    )
    assert first == second == "mon-tue-wed-10pm-campaign"


def test_sunday_falls_back_to_schedule_ordering():
    # No campaign lists Sunday; existing fallback ordering still returns one.
    pick = _pick(datetime(2027, 1, 3, 18, 0, tzinfo=IST))
    assert pick
