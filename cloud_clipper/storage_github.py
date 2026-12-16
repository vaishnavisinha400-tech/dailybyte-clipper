"""Temporary public MP4 hosting via GitHub Releases (zero-cost, no card required)."""

from __future__ import annotations

import logging
from pathlib import Path

import requests

logger = logging.getLogger(__name__)


class GitHubReleaseStorage:
    """Uploads an MP4 as a GitHub Release asset so Instagram Graph API can fetch it.

    Requires the repository to be public (which also provides unlimited free
    GitHub Actions minutes). Deletes the release and tag immediately after
    Instagram finishes ingesting the Reel.
    """

    def __init__(self, *, repo: str, token: str) -> None:
        if not repo or not token:
            raise RuntimeError(
                "GITHUB_REPOSITORY and GITHUB_TOKEN must be set for GitHub Release storage."
            )
        self.repo = repo
        self.api_base = f"https://api.github.com/repos/{repo}"
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def upload_mp4(self, local_path: Path, tag_name: str) -> tuple[str, int, str]:
        """Create a release, upload the MP4, and return (public_url, release_id, tag_name)."""
        create_resp = requests.post(
            f"{self.api_base}/releases",
            headers=self.headers,
            json={
                "tag_name": tag_name,
                "name": f"Temp Reel {tag_name}",
                "body": "Temporary Reel hosting for Instagram Graph API ingest.",
                "draft": False,
                "prerelease": True,
            },
            timeout=30,
        )
        create_resp.raise_for_status()
        release = create_resp.json()
        release_id = int(release["id"])
        upload_url = release["upload_url"].split("{", 1)[0]

        logger.info("Uploading %s to GitHub Release %s", local_path.name, tag_name)
        with local_path.open("rb") as f:
            upload_resp = requests.post(
                upload_url,
                headers={
                    **self.headers,
                    "Content-Type": "video/mp4",
                },
                params={"name": local_path.name},
                data=f,
                timeout=120,
            )
        upload_resp.raise_for_status()
        download_url = upload_resp.json()["browser_download_url"]
        return download_url, release_id, tag_name

    def delete_release(self, release_id: int, tag_name: str) -> None:
        resp = requests.delete(
            f"{self.api_base}/releases/{release_id}",
            headers=self.headers,
            timeout=20,
        )
        if resp.status_code not in (200, 204, 404):
            resp.raise_for_status()

        tag_resp = requests.delete(
            f"{self.api_base}/git/refs/tags/{tag_name}",
            headers=self.headers,
            timeout=20,
        )
        if tag_resp.status_code not in (200, 204, 404, 422):
            tag_resp.raise_for_status()
