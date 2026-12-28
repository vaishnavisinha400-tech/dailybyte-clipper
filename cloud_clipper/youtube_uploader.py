"""YouTube Shorts cross-posting via the free YouTube Data API v3 (Phase 4.16).

Strictly gated: without YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN
secrets this module skips silently. Vishu creates those himself — see
docs/YOUTUBE_SETUP.md. Uploads use the resumable protocol; quota is guarded
by a per-day cap in state (default 2, YT_MAX_UPLOADS_PER_DAY).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import requests

logger = logging.getLogger(__name__)

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_INIT_URL = (
    "https://www.googleapis.com/upload/youtube/v3/videos"
    "?uploadType=resumable&part=snippet,status"
)


def youtube_configured(env: dict[str, str] | None = None) -> bool:
    env = env if env is not None else os.environ
    return all(env.get(k, "").strip() for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))


def _access_token(env: dict[str, str]) -> str:
    resp = requests.post(
        TOKEN_URL,
        data={
            "client_id": env["YT_CLIENT_ID"],
            "client_secret": env["YT_CLIENT_SECRET"],
            "refresh_token": env["YT_REFRESH_TOKEN"],
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    resp.raise_for_status()
    return str(resp.json()["access_token"])


def upload_short(
    video_path: Path,
    *,
    title: str,
    description: str,
    env: dict[str, str] | None = None,
    session: Any = None,
) -> str | None:
    """Upload a vertical clip as a Short; returns video id or None when gated/failed.

    Never raises: cross-posting must not break the Instagram pipeline.
    """
    env = dict(env) if env is not None else dict(os.environ)
    if not youtube_configured(env):
        logger.info("YouTube cross-post skipped: YT_* secrets not configured")
        return None
    http = session or requests
    try:
        token = _access_token(env) if session is None else env.get("_access_token", "test-token")
        short_title = (title.strip() or "DailyByte clip")[:95]
        if "#shorts" not in short_title.lower():
            short_title = f"{short_title} #Shorts"[:100]
        init = http.post(
            UPLOAD_INIT_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "X-Upload-Content-Type": "video/mp4",
            },
            json={
                "snippet": {
                    "title": short_title,
                    "description": description[:4900],
                    "categoryId": "24",
                },
                "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
            },
            timeout=30,
        )
        init.raise_for_status()
        upload_url = init.headers.get("Location", "")
        if not upload_url:
            logger.warning("YouTube resumable init returned no upload URL")
            return None
        with open(video_path, "rb") as fh:
            put = http.put(
                upload_url,
                headers={"Content-Type": "video/mp4"},
                data=fh,
                timeout=600,
            )
        put.raise_for_status()
        video_id = str(put.json().get("id", "")) or None
        if video_id:
            logger.info("Cross-posted to YouTube Shorts: https://youtube.com/shorts/%s", video_id)
        return video_id
    except Exception as exc:  # noqa: BLE001 - never break IG pipeline
        logger.warning("YouTube cross-post failed (non-fatal): %s", type(exc).__name__)
        return None
