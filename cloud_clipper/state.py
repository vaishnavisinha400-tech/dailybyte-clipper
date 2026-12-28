"""Persistent JSON state for deduplicating videos, clips, and daily post counts."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


@dataclass
class PipelineState:
    processed_sources: list[str] = field(default_factory=list)
    posted_clips: list[dict[str, Any]] = field(default_factory=list)
    daily_post_counts: dict[str, int] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path) -> "PipelineState":
        p = Path(path)
        if not p.exists():
            return cls()
        data = json.loads(p.read_text(encoding="utf-8"))
        return cls(
            processed_sources=list(data.get("processed_sources", [])),
            posted_clips=list(data.get("posted_clips", [])),
            daily_post_counts=dict(data.get("daily_post_counts", {})),
        )

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "processed_sources": self.processed_sources[-500:],
            "posted_clips": self.posted_clips[-500:],
            "daily_post_counts": self.daily_post_counts,
        }
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(p)

    def posts_today(self, day: str | None = None) -> int:
        key = day or utc_today()
        return self.daily_post_counts.get(key, 0)

    def posts_today_by_campaign(self, day: str | None = None) -> dict[str, int]:
        key = day or utc_today()
        counts: dict[str, int] = {}
        for clip in self.posted_clips:
            if clip.get("date") == key and clip.get("campaign_id"):
                counts[clip["campaign_id"]] = counts.get(clip["campaign_id"], 0) + 1
        return counts

    def has_processed_source(self, source_id: str) -> bool:
        return source_id in self.processed_sources

    def record_post(
        self,
        *,
        source_id: str,
        campaign_id: str,
        campaign_title: str,
        reel_permalink: str,
        submitted: bool,
        day: str | None = None,
    ) -> None:
        key = day or utc_today()
        if source_id not in self.processed_sources:
            self.processed_sources.append(source_id)
        self.daily_post_counts[key] = self.daily_post_counts.get(key, 0) + 1
        self.posted_clips.append(
            {
                "date": key,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "source_id": source_id,
                "campaign_id": campaign_id,
                "campaign_title": campaign_title,
                "reel_permalink": reel_permalink,
                "submitted": submitted,
            }
        )
