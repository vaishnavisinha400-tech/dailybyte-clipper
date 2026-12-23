from __future__ import annotations

import json
import logging
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

from cloud_clipper.downloader import DownloadedSource

logger = logging.getLogger(__name__)

_SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
_FOLDER_MIME = "application/vnd.google-apps.folder"
_SHORTCUT_MIME = "application/vnd.google-apps.shortcut"
_VIDEO_EXTS = (".mp4", ".mov", ".m4v", ".webm")


@dataclass(frozen=True)
class DriveVideoItem:
    file_id: str
    name: str
    mime_type: str
    path_trail: str
    size_bytes: int | None = None


def build_drive_service(service_account_env: str = "GDRIVE_SERVICE_ACCOUNT_JSON"):
    raw = os.environ.get(service_account_env, "").strip()
    if not raw:
        raise RuntimeError(f"Missing {service_account_env} environment variable")

    if raw.startswith("{"):
        info = json.loads(raw)
        creds = service_account.Credentials.from_service_account_info(info, scopes=_SCOPES)
    else:
        creds = service_account.Credentials.from_service_account_file(raw, scopes=_SCOPES)

    return build("drive", "v3", credentials=creds, cache_discovery=False)


def list_drive_videos_recursive(
    service: Any,
    root_folder_id: str,
    *,
    max_depth: int = 6,
) -> list[DriveVideoItem]:
    """Recursively list video files under root_folder_id, following Drive shortcuts."""
    results: list[DriveVideoItem] = []
    visited_folders: set[str] = set()

    def _walk(folder_id: str, trail: str, depth: int) -> None:
        if depth > max_depth or folder_id in visited_folders:
            return
        visited_folders.add(folder_id)

        page_token: str | None = None
        query = f"'{folder_id}' in parents and trashed = false"
        fields = (
            "nextPageToken, "
            "files(id, name, mimeType, size, shortcutDetails(targetId, targetMimeType))"
        )

        while True:
            resp = (
                service.files()
                .list(
                    q=query,
                    spaces="drive",
                    fields=fields,
                    pageSize=200,
                    pageToken=page_token,
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
                .execute()
            )

            for item in resp.get("files", []):
                name = item.get("name", "untitled")
                mime = item.get("mimeType", "")
                item_id = item.get("id", "")
                next_trail = f"{trail}/{name}" if trail else name

                if mime == _SHORTCUT_MIME:
                    details = item.get("shortcutDetails") or {}
                    target_id = details.get("targetId")
                    target_mime = details.get("targetMimeType") or ""
                    if not target_id:
                        continue
                    if target_mime == _FOLDER_MIME:
                        _walk(target_id, next_trail, depth + 1)
                    elif target_mime.startswith("video/") or name.lower().endswith(_VIDEO_EXTS):
                        results.append(
                            DriveVideoItem(
                                file_id=target_id,
                                name=name,
                                mime_type=target_mime or "video/mp4",
                                path_trail=next_trail,
                            )
                        )
                    continue

                if mime == _FOLDER_MIME:
                    _walk(item_id, next_trail, depth + 1)
                    continue

                size_raw = item.get("size")
                size_bytes = int(size_raw) if size_raw is not None else None
                if mime.startswith("video/") or name.lower().endswith(_VIDEO_EXTS):
                    results.append(
                        DriveVideoItem(
                            file_id=item_id,
                            name=name,
                            mime_type=mime,
                            path_trail=next_trail,
                            size_bytes=size_bytes,
                        )
                    )

            page_token = resp.get("nextPageToken")
            if not page_token:
                break

    _walk(root_folder_id, "", 0)
    return results


def download_drive_video(
    service: Any,
    item: DriveVideoItem,
    work_dir: Path,
) -> DownloadedSource:
    """Download a Drive video file and extract 16kHz mono MP3 audio."""
    work_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(item.name).suffix.lower()
    if ext not in _VIDEO_EXTS:
        ext = ".mp4"
    video_path = work_dir / f"{item.file_id}{ext}"

    request = service.files().get_media(fileId=item.file_id, supportsAllDrives=True)
    with video_path.open("wb") as fh:
        downloader = MediaIoBaseDownload(fh, request, chunksize=8 * 1024 * 1024)
        done = False
        while not done:
            _, done = downloader.next_chunk()

    audio_path = work_dir / f"{item.file_id}_16k.mp3"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-b:a",
            "48k",
            str(audio_path),
        ],
        capture_output=True,
        check=True,
    )

    return DownloadedSource(
        source_id=item.file_id,
        url=f"https://drive.google.com/file/d/{item.file_id}/view",
        title=item.path_trail or item.name,
        video_path=video_path,
        audio_path=audio_path,
    )
