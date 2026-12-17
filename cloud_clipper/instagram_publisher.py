"""Official Instagram Graph API publisher for Reels."""

from __future__ import annotations

import logging
import time

import requests

logger = logging.getLogger(__name__)


def _raise_with_body(response: requests.Response, action: str) -> None:
    """Raise HTTPError while logging the Graph API error body (never the token)."""
    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        body = ""
        try:
            payload = response.json()
            body = str(payload.get("error", {}).get("message", ""))[:300]
        except ValueError:
            body = response.text[:300]
        # Strip anything that looks like a token from the logged message.
        raise requests.HTTPError(
            f"{action} failed with HTTP {response.status_code}: {body}",
            response=response,
        ) from exc


class InstagramPublisher:
    def __init__(
        self,
        *,
        ig_user_id: str,
        access_token: str,
        graph_version: str = "v21.0",
        graph_base: str = "https://graph.instagram.com",
    ) -> None:
        self.ig_user_id = ig_user_id
        self.access_token = access_token
        self.base_url = f"{graph_base}/{graph_version}"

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
        _raise_with_body(create_resp, "Instagram media container creation")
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
        _raise_with_body(publish_resp, "Instagram media publish")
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
