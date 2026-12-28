"""Weekly performance + campaign ROI report (Phase 3.13/3.14, Phase 4.17).

Pure functions over insights.json + state.json + campaigns data so they are
fully unit-testable with fixtures. Medians are used throughout (one viral
outlier must not steer the pipeline).
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from typing import Any


def _median(values: list[float]) -> float | None:
    clean = [v for v in values if v is not None]
    return round(statistics.median(clean), 2) if clean else None


def _reel_rows(insights: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for entry in (insights.get("reels", {}) or {}).values():
        metrics = entry.get("metrics", {}) or {}
        views = float(metrics.get("views", 0) or 0)
        duration = float(entry.get("clip_duration_sec", 0) or 0)
        avg_watch_ms = float(metrics.get("ig_reels_avg_watch_time", 0) or 0)
        rows.append({
            "campaign": entry.get("campaign_title") or entry.get("campaign_id") or "unknown",
            "campaign_id": entry.get("campaign_id", ""),
            "hook": entry.get("hook_title", ""),
            "hook_words": len(str(entry.get("hook_title", "")).split()),
            "duration": duration,
            "slot": entry.get("slot_label", "") or "unknown",
            "views": views,
            "shares_per_1k": (float(metrics.get("shares", 0) or 0) / views * 1000) if views else None,
            "saves_per_1k": (float(metrics.get("saved", 0) or 0) / views * 1000) if views else None,
            "watch_pct": (avg_watch_ms / 1000.0 / duration * 100) if avg_watch_ms and duration else None,
            "submitted": entry.get("submitted"),
        })
    return rows


def _group_table(rows: list[dict[str, Any]], key: str, title: str) -> list[str]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[str(row.get(key) or "unknown")].append(row)
    lines = [f"### {title}", "", "| Group | Reels | Median views | Median watch % | Shares/1k | Saves/1k |",
             "|---|---:|---:|---:|---:|---:|"]
    for name in sorted(groups):
        grp = groups[name]
        lines.append(
            f"| {name} | {len(grp)} | {_median([r['views'] for r in grp])} | "
            f"{_median([r['watch_pct'] for r in grp])} | {_median([r['shares_per_1k'] for r in grp])} | "
            f"{_median([r['saves_per_1k'] for r in grp])} |"
        )
    lines.append("")
    return lines


def campaign_roi(
    insights: dict[str, Any],
    posted_clips: list[dict[str, Any]],
    campaign_rates: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Per-campaign submissions, views and estimated credit (views/1000 * RPM)."""
    rates = campaign_rates or {}
    rows = _reel_rows(insights)
    by_campaign: dict[str, dict[str, Any]] = {}
    for clip in posted_clips:
        cid = clip.get("campaign_id", "") or "unknown"
        entry = by_campaign.setdefault(cid, {
            "campaign_id": cid,
            "campaign_title": clip.get("campaign_title", "") or cid,
            "posted": 0, "submitted": 0, "pending": 0, "views": 0.0,
        })
        entry["posted"] += 1
        if clip.get("submitted"):
            entry["submitted"] += 1
        else:
            entry["pending"] += 1
    for row in rows:
        cid = row["campaign_id"] or "unknown"
        entry = by_campaign.setdefault(cid, {
            "campaign_id": cid, "campaign_title": row["campaign"],
            "posted": 0, "submitted": 0, "pending": 0, "views": 0.0,
        })
        entry["views"] += row["views"]
    result = []
    for entry in by_campaign.values():
        rpm = float(rates.get(entry["campaign_id"], 0) or 0)
        entry["rpm_usd"] = rpm
        entry["est_credit_usd"] = round(entry["views"] / 1000.0 * rpm, 2) if rpm else None
        entry["views"] = int(entry["views"])
        result.append(entry)
    return sorted(result, key=lambda e: e["views"], reverse=True)


def build_weekly_report(
    insights: dict[str, Any],
    posted_clips: list[dict[str, Any]],
    campaign_rates: dict[str, float] | None = None,
    *,
    generated_on: str = "",
) -> str:
    rows = _reel_rows(insights)
    lines = [f"# DailyByte weekly report {generated_on}".strip(), ""]
    if not rows:
        lines += [
            "No insights collected yet. The daily insights collector populates",
            "`data/insights.json`; this report fills in once reels have metrics.",
            "",
        ]
    else:
        lines += [
            f"Reels with metrics: **{len(rows)}** · Median views: **{_median([r['views'] for r in rows])}** · "
            f"Median watch %: **{_median([r['watch_pct'] for r in rows])}**",
            "",
        ]
        lines += _group_table(rows, "campaign", "By campaign")
        lines += _group_table(
            [{**r, "hook_len": f"{r['hook_words']} words" if r["hook_words"] else "unknown"} for r in rows],
            "hook_len", "By hook length",
        )
        lines += _group_table(
            [{**r, "len_bucket": ("<=30s" if r["duration"] and r["duration"] <= 30
                                   else "31-45s" if r["duration"] and r["duration"] <= 45
                                   else ">45s" if r["duration"] else "unknown")} for r in rows],
            "len_bucket", "By clip length",
        )
        lines += _group_table(rows, "slot", "By slot (schedule-spacing experiment)")
        lines += [
            "Slot experiment: keep 18:00/22:00 IST for a 7-day baseline block, then",
            "test one change (e.g. second campaign clip 20:00 or horror 21:00) for",
            "7 days; compare median watch % and shares/1k above with >=6 posts per",
            "variant before deciding. No schedule change is made automatically.",
            "",
        ]
    roi = campaign_roi(insights, posted_clips, campaign_rates)
    lines += ["### Campaign ROI", "",
              "| Campaign | Posted | Submitted | Pending | Views | RPM $ | Est. credit $ |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for entry in roi:
        lines.append(
            f"| {entry['campaign_title']} | {entry['posted']} | {entry['submitted']} | "
            f"{entry['pending']} | {entry['views']} | {entry['rpm_usd'] or '-'} | "
            f"{entry['est_credit_usd'] if entry['est_credit_usd'] is not None else '-'} |"
        )
    lines.append("")
    return "\n".join(lines)
