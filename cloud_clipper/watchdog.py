"""Watchdog decision logic for missed GitHub scheduled runs.

GitHub cron fired ~10h late on 2026-12-28/29, so the watchdog itself must
NOT live on GitHub cron. A Muse-side scheduled check runs
scripts/watchdog_check.py, which feeds this pure logic the output of
``gh run list --json ...`` plus data/state.json and gets back a dispatch
decision. Double-post safety comes from the pipeline's slot idempotency
ledger + daily cap, both re-checked here before recommending a dispatch.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30))
LATE_AFTER = timedelta(minutes=45)
# Only act on slots this recent; older misses are history, not dispatchable
# (a next-morning dispatch for yesterday's 18:00 slot would post off-schedule).
ACT_WINDOW = timedelta(hours=5)
# A run created slightly before the slot (manual dispatch) still covers it.
EARLY_GRACE = timedelta(minutes=20)
DAILY_CAP = 2


@dataclass(frozen=True)
class Slot:
    name: str  # buffer | health | clip-18 | clip-22
    hour: int
    minute: int
    workflow_name_contains: str
    dispatch_workflow: str | None  # None = alert only, never dispatch


SLOTS = (
    # Buffer top-up shares clip_and_post.yml; a manual dispatch would POST
    # instead of buffering (buffer mode keys off the schedule event), so a
    # missed buffer slot is alert-only.
    Slot("buffer", 12, 0, "Cloud Clip & Post", None),
    Slot("health", 16, 30, "health check", "health_check.yml"),
    Slot("clip-18", 18, 0, "Cloud Clip & Post", "clip_and_post.yml"),
    Slot("clip-22", 22, 0, "Cloud Clip & Post", "clip_and_post.yml"),
)


@dataclass
class SlotDecision:
    slot: str
    slot_time_ist: str
    status: str  # ok | not_due | missing_dispatch | missing_alert | blocked
    reason: str
    dispatch_workflow: str | None = None


@dataclass
class WatchdogReport:
    decisions: list[SlotDecision] = field(default_factory=list)

    @property
    def dispatches(self) -> list[SlotDecision]:
        return [d for d in self.decisions if d.status == "missing_dispatch"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "dispatch": [
                {"slot": d.slot, "workflow": d.dispatch_workflow, "reason": d.reason}
                for d in self.dispatches
            ],
            "decisions": [
                {
                    "slot": d.slot,
                    "slot_time_ist": d.slot_time_ist,
                    "status": d.status,
                    "reason": d.reason,
                    "dispatch_workflow": d.dispatch_workflow,
                }
                for d in self.decisions
            ],
        }


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _run_covers_slot(run: dict[str, Any], slot: Slot, slot_dt: datetime, now: datetime) -> bool:
    name = str(run.get("workflowName") or run.get("name") or "")
    if slot.workflow_name_contains.lower() not in name.lower():
        return False
    created = _parse_time(run.get("createdAt") or run.get("created_at"))
    if created is None:
        return False
    return slot_dt - EARLY_GRACE <= created <= now


def _workflow_in_progress(runs: list[dict[str, Any]], slot: Slot) -> bool:
    for run in runs:
        name = str(run.get("workflowName") or run.get("name") or "")
        if slot.workflow_name_contains.lower() not in name.lower():
            continue
        if str(run.get("status") or "").lower() in ("in_progress", "queued", "waiting", "pending"):
            return True
    return False


def _posts_on(state: dict[str, Any], slot_dt: datetime) -> int:
    """Daily post count for the slot's day (state keys counts by UTC date)."""
    counts = state.get("daily_post_counts") or {}
    ist_day = slot_dt.astimezone(IST).strftime("%Y-%m-%d")
    utc_day = slot_dt.astimezone(timezone.utc).strftime("%Y-%m-%d")
    return max(int(counts.get(ist_day, 0) or 0), int(counts.get(utc_day, 0) or 0))


def _slot_published(state: dict[str, Any], slot_dt: datetime) -> bool:
    day = slot_dt.astimezone(IST).strftime("%Y-%m-%d")
    label = slot_dt.astimezone(IST).strftime("%H:%M")
    prefix = f"{day}T{label}IST:"
    ledger = state.get("slot_ledger") or {}
    return any(
        key.startswith(prefix) and isinstance(rec, dict) and rec.get("status") == "published"
        for key, rec in ledger.items()
    )


def evaluate_watchdog(
    runs: list[dict[str, Any]],
    state: dict[str, Any] | None = None,
    *,
    now: datetime | None = None,
    daily_cap: int = DAILY_CAP,
) -> WatchdogReport:
    """Decide, per expected IST slot, whether a run is missing and dispatchable."""
    state = state or {}
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    report = WatchdogReport()
    today_ist = now.astimezone(IST).date()

    for day_offset in (1, 0):  # yesterday's late slots first (e.g. 22:00 at 00:50)
        day = today_ist - timedelta(days=day_offset)
        for slot in SLOTS:
            slot_dt = datetime(day.year, day.month, day.day, slot.hour, slot.minute, tzinfo=IST)
            slot_label = slot_dt.strftime("%Y-%m-%d %H:%M IST")
            if now < slot_dt + LATE_AFTER:
                if day_offset == 0:
                    report.decisions.append(
                        SlotDecision(slot.name, slot_label, "not_due", "slot not yet 45 min past")
                    )
                continue
            if now > slot_dt + ACT_WINDOW:
                continue  # stale miss; history, do not dispatch off-schedule
            if any(_run_covers_slot(r, slot, slot_dt, now) for r in runs):
                report.decisions.append(
                    SlotDecision(slot.name, slot_label, "ok", "run found for slot")
                )
                continue
            # Missing run, >45 min late.
            if slot.dispatch_workflow is None:
                report.decisions.append(
                    SlotDecision(
                        slot.name, slot_label, "missing_alert",
                        "run missing >45 min; alert only (manual dispatch would post, not buffer)",
                    )
                )
                continue
            if _workflow_in_progress(runs, slot):
                report.decisions.append(
                    SlotDecision(
                        slot.name, slot_label, "blocked",
                        "run missing for slot but workflow already in progress/queued; wait",
                    )
                )
                continue
            if slot.name.startswith("clip"):
                if _slot_published(state, slot_dt):
                    report.decisions.append(
                        SlotDecision(
                            slot.name, slot_label, "blocked",
                            "slot ledger already published for this slot; no dispatch",
                        )
                    )
                    continue
                if _posts_on(state, slot_dt) >= daily_cap:
                    report.decisions.append(
                        SlotDecision(
                            slot.name, slot_label, "blocked",
                            f"daily cap reached ({daily_cap}); no dispatch",
                        )
                    )
                    continue
            report.decisions.append(
                SlotDecision(
                    slot.name, slot_label, "missing_dispatch",
                    "no run >45 min after slot; cap/ledger/in-progress checks pass",
                    dispatch_workflow=slot.dispatch_workflow,
                )
            )
    return report
