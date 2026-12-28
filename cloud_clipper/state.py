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
    # Idempotency ledger: slot_key -> {status, campaign_id, reel_permalink, submitted, updated_at}
    slot_ledger: dict[str, dict[str, Any]] = field(default_factory=dict)
    clip_hashes: list[int] = field(default_factory=list)  # perceptual hashes of posted reels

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
            slot_ledger=dict(data.get("slot_ledger", {})),
            clip_hashes=[int(h) for h in data.get("clip_hashes", []) if str(h).lstrip("-").isdigit()],
        )

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "processed_sources": self.processed_sources[-500:],
            "posted_clips": self.posted_clips[-500:],
            "daily_post_counts": self.daily_post_counts,
            "slot_ledger": self.slot_ledger,
            "clip_hashes": self.clip_hashes[-500:],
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

    # --- Idempotency ledger -------------------------------------------------
    def slot_record(self, slot_key: str) -> dict[str, Any] | None:
        return self.slot_ledger.get(slot_key)

    def claim_slot(self, slot_key: str, *, campaign_id: str) -> dict[str, Any] | None:
        """Record intent to publish for a slot BEFORE publishing.

        Returns the existing record if this slot already published (caller
        must skip re-posting), otherwise records a "publishing" claim and
        returns None. A previous "failed" claim may be retried.
        """
        existing = self.slot_ledger.get(slot_key)
        if existing and existing.get("status") == "published":
            return existing
        self.slot_ledger[slot_key] = {
            "status": "publishing",
            "campaign_id": campaign_id,
            "reel_permalink": "",
            "submitted": False,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        return None

    def mark_slot(self, slot_key: str, *, status: str, reel_permalink: str = "", submitted: bool = False) -> None:
        record = self.slot_ledger.setdefault(slot_key, {})
        record.update(
            status=status,
            reel_permalink=reel_permalink or record.get("reel_permalink", ""),
            submitted=submitted,
            updated_at=datetime.now(timezone.utc).isoformat(),
        )

    def pending_submissions(self, *, max_age_days: int = 7, max_attempts: int = 5) -> list[dict[str, Any]]:
        """Posted clips still awaiting Content Rewards submission (recent only)."""
        from datetime import timedelta

        cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
        uuid_re = __import__("re").compile(
            r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
        )
        pending = []
        for clip in self.posted_clips:
            if clip.get("submitted") or not clip.get("reel_permalink"):
                continue
            # Only auto-retry when we know the real CR campaign UUID; legacy
            # slug-only records need manual submission (slug submits fail).
            cr_id = clip.get("cr_campaign_id") or clip.get("campaign_id", "")
            if not uuid_re.match(str(cr_id)):
                continue
            if int(clip.get("submit_attempts", 0)) >= max_attempts:
                continue
            try:
                ts = datetime.fromisoformat(str(clip.get("timestamp", "")))
            except ValueError:
                continue
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            if ts >= cutoff:
                pending.append(clip)
        return pending

    def mark_submitted(self, reel_permalink: str) -> bool:
        changed = False
        for clip in self.posted_clips:
            if clip.get("reel_permalink") == reel_permalink and not clip.get("submitted"):
                clip["submitted"] = True
                changed = True
        for record in self.slot_ledger.values():
            if record.get("reel_permalink") == reel_permalink:
                record["submitted"] = True
        return changed

    def record_post(
        self,
        *,
        source_id: str,
        campaign_id: str,
        campaign_title: str,
        reel_permalink: str,
        submitted: bool,
        day: str | None = None,
        slot_key: str = "",
        cr_campaign_id: str = "",
        hook_title: str = "",
        clip_duration_sec: float = 0.0,
        slot_label: str = "",
        media_id: str = "",
        phash_value: int | None = None,
        youtube_video_id: str = "",
    ) -> None:
        # Idempotent: the same slot/permalink is never counted twice.
        if reel_permalink and any(
            c.get("reel_permalink") == reel_permalink for c in self.posted_clips
        ):
            if submitted:
                self.mark_submitted(reel_permalink)
            return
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
                "slot_key": slot_key,
                "cr_campaign_id": cr_campaign_id,
                "submit_attempts": 0 if submitted else 1,
                "hook_title": hook_title,
                "clip_duration_sec": round(float(clip_duration_sec or 0), 2),
                "slot_label": slot_label,
                "media_id": media_id,
                "phash": phash_value,
                "youtube_video_id": youtube_video_id,
            }
        )
        if phash_value is not None and phash_value not in self.clip_hashes:
            self.clip_hashes.append(int(phash_value))
        if slot_key:
            self.mark_slot(
                slot_key, status="published", reel_permalink=reel_permalink, submitted=submitted
            )
