"""Instagram insights collection + winner-hook extraction (Phase 3).

Uses the official Graph API with the same IG_USER_ID/IG_ACCESS_TOKEN secrets
as publishing. Metrics availability varies by account/API version, so every
metric is optional and failures degrade to partial data, never a crash.
The token is only ever sent to graph.instagram.com and never logged.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

logger = logging.getLogger(__name__)

# Reel insight metrics (Graph API). Requested in one call; if the API rejects
# the set, we retry with the core subset.
METRICS_FULL = "views,reach,likes,comments,shares,saved,total_interactions,ig_reels_avg_watch_time,ig_reels_video_view_total_time"
METRICS_CORE = "views,reach,likes,comments,shares,saved"


def load_insights(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        return {"reels": {}}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"reels": {}}
    if not isinstance(data, dict) or not isinstance(data.get("reels"), dict):
        return {"reels": {}}
    return data


def save_insights(path: str | Path, data: dict[str, Any]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(p)


def _parse_insight_payload(payload: dict[str, Any]) -> dict[str, float]:
    metrics: dict[str, float] = {}
    for item in payload.get("data", []) or []:
        name = item.get("name")
        values = item.get("values") or []
        if name and values and isinstance(values[0], dict) and "value" in values[0]:
            try:
                metrics[str(name)] = float(values[0]["value"])
            except (TypeError, ValueError):
                continue
    return metrics


class InsightsClient:
    def __init__(self, *, ig_user_id: str, access_token: str, graph_version: str = "v21.0",
                 graph_base: str = "https://graph.instagram.com") -> None:
        self.ig_user_id = ig_user_id
        self.access_token = access_token
        self.base_url = f"{graph_base}/{graph_version}"

    def list_recent_media(self, limit: int = 50) -> list[dict[str, Any]]:
        resp = requests.get(
            f"{self.base_url}/{self.ig_user_id}/media",
            params={
                "fields": "id,permalink,media_type,timestamp,caption",
                "limit": str(limit),
                "access_token": self.access_token,
            },
            timeout=30,
        )
        resp.raise_for_status()
        return list(resp.json().get("data", []) or [])

    def media_insights(self, media_id: str) -> dict[str, float]:
        for metrics in (METRICS_FULL, METRICS_CORE):
            try:
                resp = requests.get(
                    f"{self.base_url}/{media_id}/insights",
                    params={"metric": metrics, "access_token": self.access_token},
                    timeout=30,
                )
                resp.raise_for_status()
                return _parse_insight_payload(resp.json())
            except requests.RequestException as exc:
                logger.warning("Insights fetch failed for %s (%s)", media_id, type(exc).__name__)
                continue
        return {}


def collect_insights(
    client: InsightsClient,
    *,
    state_posted_clips: list[dict[str, Any]],
    existing: dict[str, Any],
    limit: int = 50,
) -> dict[str, Any]:
    """Refresh metrics for recent reels, joined with pipeline state metadata."""
    by_permalink = {c.get("reel_permalink"): c for c in state_posted_clips if c.get("reel_permalink")}
    reels: dict[str, Any] = dict(existing.get("reels", {}))
    now = datetime.now(timezone.utc).isoformat()
    for media in client.list_recent_media(limit=limit):
        media_id = str(media.get("id", ""))
        permalink = str(media.get("permalink", ""))
        if not media_id:
            continue
        metrics = client.media_insights(media_id)
        clip = by_permalink.get(permalink, {})
        entry = dict(reels.get(media_id, {}))
        entry.update(
            media_id=media_id,
            permalink=permalink,
            timestamp=media.get("timestamp", entry.get("timestamp", "")),
            campaign_id=clip.get("campaign_id", entry.get("campaign_id", "")),
            campaign_title=clip.get("campaign_title", entry.get("campaign_title", "")),
            hook_title=clip.get("hook_title", entry.get("hook_title", "")),
            clip_duration_sec=clip.get("clip_duration_sec", entry.get("clip_duration_sec", 0)),
            slot_label=clip.get("slot_label", entry.get("slot_label", "")),
            submitted=clip.get("submitted", entry.get("submitted")),
            metrics=metrics or entry.get("metrics", {}),
            collected_at=now,
        )
        reels[media_id] = entry
    return {"reels": reels, "updated_at": now}


def winner_hook_examples(insights: dict[str, Any], *, top_n: int = 5, min_views: float = 100) -> list[str]:
    """Hook titles of the best reels by shares+saves per 1k views (Phase 3.15)."""
    scored: list[tuple[float, str]] = []
    for entry in (insights.get("reels", {}) or {}).values():
        hook = str(entry.get("hook_title", "")).strip()
        metrics = entry.get("metrics", {}) or {}
        views = float(metrics.get("views", 0) or 0)
        if not hook or views < min_views:
            continue
        engagement = float(metrics.get("shares", 0) or 0) + float(metrics.get("saved", 0) or 0)
        scored.append((engagement / views * 1000.0, hook))
    scored.sort(reverse=True)
    seen: list[str] = []
    for _score, hook in scored:
        if hook not in seen:
            seen.append(hook)
        if len(seen) >= top_n:
            break
    return seen
