"""Official Instagram Graph API publisher for Reels."""

from __future__ import annotations

import logging
import time

import requests

logger = logging.getLogger(__name__)


class InstagramPublisher:
    def __init__(
        self,
        *,
        ig_user_id: str,
        access_token: str,
        graph_version: str = "v21.0",
    ) -> None:
        self.ig_user_id = ig_user_id
        self.access_token = access_token
        self.base_url = f"https://graph.facebook.com/{graph_version}"

    def publish_reel(self, *, video_url: str, caption: str) -> str:
        """Create a Reels container, wait for processing, publish, and return the Reel permalink."""
        create_resp = requests.post(
            f"{self.base_url}/{self.ig_user_id}/media",
            data={
                "media_type": "REELS",
                "video_url": video_url,
                "caption": caption,
                "share_to_feed": "true",
                "access_token": self.access_token,
            },
            timeout=30,
        )
        create_resp.raise_for_status()
        creation_id = create_resp.json()["id"]
        logger.info("Created IG media container %s", creation_id)

        # Poll container status until FINISHED
        for _ in range(30):
            status_resp = requests.get(
                f"{self.base_url}/{creation_id}",
                params={
                    "fields": "status_code,status",
                    "access_token": self.access_token,
                },
                timeout=20,
            )
            status_resp.raise_for_status()
            payload = status_resp.json()
            code = payload.get("status_code")
            if code == "FINISHED":
                break
            if code in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Instagram media processing failed: {payload}")
            time.sleep(5)
        else:
            raise TimeoutError("Timed out waiting for Instagram media container to finish.")

        publish_resp = requests.post(
            f"{self.base_url}/{self.ig_user_id}/media_publish",
            data={
                "creation_id": creation_id,
                "access_token": self.access_token,
            },
            timeout=30,
        )
        publish_resp.raise_for_status()
        media_id = publish_resp.json()["id"]

        meta_resp = requests.get(
            f"{self.base_url}/{media_id}",
            params={
                "fields": "permalink",
                "access_token": self.access_token,
            },
            timeout=20,
        )
        meta_resp.raise_for_status()
        permalink = meta_resp.json().get("permalink", "")
        logger.info("Published Instagram Reel %s (%s)", media_id, permalink)
        return permalink
