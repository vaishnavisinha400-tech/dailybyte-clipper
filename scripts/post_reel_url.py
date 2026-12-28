"""Publish one already-hosted Reel via the official Instagram Graph API.

Reads IG_USER_ID / IG_ACCESS_TOKEN from the environment (GitHub Actions
secrets). The token is never printed. VIDEO_URL must be a public HTTPS URL
Instagram can fetch; CAPTION is the full post caption.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cloud_clipper.instagram_publisher import InstagramPublisher


def main() -> int:
    ig_user_id = os.getenv("IG_USER_ID", "").strip()
    access_token = os.getenv("IG_ACCESS_TOKEN", "").strip()
    video_url = os.getenv("VIDEO_URL", "").strip()
    caption = os.getenv("CAPTION", "").strip()

    missing = [
        name
        for name, value in (
            ("IG_USER_ID", ig_user_id),
            ("IG_ACCESS_TOKEN", access_token),
            ("VIDEO_URL", video_url),
        )
        if not value
    ]
    if missing:
        print(f"Missing required environment: {', '.join(missing)}", file=sys.stderr)
        return 2
    if not video_url.startswith("https://"):
        print("VIDEO_URL must be a public https:// URL", file=sys.stderr)
        return 2

    publisher = InstagramPublisher(
        ig_user_id=ig_user_id,
        access_token=access_token,
        graph_version=os.getenv("IG_GRAPH_VERSION", "v21.0"),
    )
    permalink = publisher.publish_reel(video_url=video_url, caption=caption)
    print(f"PERMALINK={permalink}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
