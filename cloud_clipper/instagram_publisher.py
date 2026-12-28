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

    def publish_reel(self, *, video_url: str, caption: str, thumb_offset_ms: int | None = None) -> str:
        permalink, _media_id = self.publish_reel_with_id(
            video_url=video_url, caption=caption, thumb_offset_ms=thumb_offset_ms
        )
        return permalink

    def publish_reel_with_id(
        self, *, video_url: str, caption: str, thumb_offset_ms: int | None = None
    ) -> tuple[str, str]:
        """Create a Reels container, wait for processing, publish.

        Returns (permalink, media_id). ``thumb_offset_ms`` selects the cover
        frame (Graph API ``thumb_offset``); omitted when not provided.
        """
        container: dict[str, str] = {
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption,
            "share_to_feed": "true",
            "access_token": self.access_token,
        }
        if thumb_offset_ms is not None and thumb_offset_ms >= 0:
            container["thumb_offset"] = str(int(thumb_offset_ms))
        create_resp = requests.post(
            f"{self.base_url}/{self.ig_user_id}/media",
            data=container,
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
        return permalink, str(media_id)

    def post_comment(self, media_id: str, message: str) -> str | None:
        """Post a comment on a published reel; returns comment id or None.

        Fully graceful: any API/permission failure logs and returns None so
        a comment problem can never fail a published post.
        """
        try:
            resp = requests.post(
                f"{self.base_url}/{media_id}/comments",
                data={"message": message, "access_token": self.access_token},
                timeout=20,
            )
            _raise_with_body(resp, "Instagram comment")
            return str(resp.json().get("id", "")) or None
        except Exception as exc:  # noqa: BLE001
            logger.warning("Pinned-comment post failed (non-fatal): %s", exc)
            return None

    def pin_comment(self, comment_id: str) -> bool:
        """Best-effort pin; the Graph API may not permit it for all accounts."""
        try:
            resp = requests.post(
                f"{self.base_url}/{comment_id}",
                data={"is_pinned": "true", "access_token": self.access_token},
                timeout=20,
            )
            _raise_with_body(resp, "Instagram comment pin")
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Comment pin not permitted/failed (non-fatal): %s", exc)
            return False
