"""Ready-clip buffer queue.

Pre-rendered reels hosted on GitHub Releases, queued so a slot run can still
post when the fresh download/render path fails. Entries are plain JSON dicts;
no secrets are ever stored here (video_url is a public release asset URL).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DEFAULT_MAX_AGE_DAYS = 7


def _now() -> datetime:
    return datetime.now(timezone.utc)


def load_buffer(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    return list(data) if isinstance(data, list) else []


def save_buffer(path: str | Path, entries: list[dict[str, Any]]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(entries[-50:], indent=2), encoding="utf-8")
    tmp.replace(p)


def enqueue(
    path: str | Path,
    *,
    video_url: str,
    caption: str,
    campaign_id: str,
    cr_campaign_id: str = "",
    campaign_title: str = "",
    source_id: str = "",
    hook_title: str = "",
    release_id: int | None = None,
    release_tag: str = "",
    clip_duration_sec: float = 0.0,
    phash_value: int | None = None,
    thumb_offset_ms: int | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    entries = load_buffer(path)
    entry = {
        "video_url": video_url,
        "caption": caption,
        "campaign_id": campaign_id,
        "cr_campaign_id": cr_campaign_id,
        "campaign_title": campaign_title,
        "source_id": source_id,
        "hook_title": hook_title,
        "release_id": release_id,
        "release_tag": release_tag,
        "clip_duration_sec": round(float(clip_duration_sec or 0), 2),
        "phash": phash_value,
        "thumb_offset_ms": thumb_offset_ms,
        "status": "ready",
        "created_at": (now or _now()).isoformat(),
    }
    entries.append(entry)
    save_buffer(path, entries)
    return entry


def _is_fresh(entry: dict[str, Any], now: datetime, max_age_days: int) -> bool:
    try:
        created = datetime.fromisoformat(str(entry.get("created_at", "")))
    except ValueError:
        return False
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return now - created <= timedelta(days=max_age_days)


def peek_ready(
    path: str | Path,
    *,
    campaign_id: str | None = None,
    max_age_days: int = DEFAULT_MAX_AGE_DAYS,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """Oldest fresh ready entry, preferring one for the given campaign."""
    now = now or _now()
    ready = [
        e
        for e in load_buffer(path)
        if e.get("status") == "ready" and _is_fresh(e, now, max_age_days)
    ]
    if not ready:
        return None
    if campaign_id:
        for entry in ready:
            if entry.get("campaign_id") == campaign_id:
                return entry
    return ready[0]


def mark_consumed(path: str | Path, video_url: str, *, now: datetime | None = None) -> bool:
    entries = load_buffer(path)
    changed = False
    for entry in entries:
        if entry.get("video_url") == video_url and entry.get("status") == "ready":
            entry["status"] = "consumed"
            entry["consumed_at"] = (now or _now()).isoformat()
            changed = True
    if changed:
        save_buffer(path, entries)
    return changed


def prune(path: str | Path, *, max_age_days: int = DEFAULT_MAX_AGE_DAYS, now: datetime | None = None) -> int:
    """Drop stale ready entries and old consumed ones; returns count removed."""
    now = now or _now()
    entries = load_buffer(path)
    kept = [
        e
        for e in entries
        if e.get("status") == "ready" and _is_fresh(e, now, max_age_days)
    ]
    removed = len(entries) - len(kept)
    if removed:
        save_buffer(path, kept)
    return removed
