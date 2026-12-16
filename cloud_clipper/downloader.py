"""Source video discovery and download via yt-dlp."""

from __future__ import annotations

import hashlib
import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class DownloadedSource:
    source_id: str
    url: str
    title: str
    video_path: Path
    audio_path: Path


def _stable_id(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def resolve_latest_video_url(source_url: str) -> tuple[str, str]:
    """Resolve a channel/playlist/single URL into (video_id, video_title) without downloading."""
    cmd = [
        "yt-dlp",
        "--no-warnings",
        "--playlist-end",
        "1",
        "--print",
        "%(id)s\t%(title)s\t%(webpage_url)s",
        source_url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    line = proc.stdout.strip().splitlines()[0]
    parts = line.split("\t", 2)
    vid_id = parts[0] if len(parts) > 0 and parts[0] else _stable_id(source_url)
    title = parts[1] if len(parts) > 1 else "Source Video"
    return vid_id, title


def download_source(
    source_url: str,
    work_dir: Path,
    *,
    max_duration_seconds: int = 7200,
) -> DownloadedSource:
    """Download video (<=1080p mp4) and extract 16kHz mono mp3 audio for transcription."""
    work_dir.mkdir(parents=True, exist_ok=True)
    vid_id, title = resolve_latest_video_url(source_url)

    video_template = str(work_dir / f"{vid_id}.%(ext)s")
    cmd = [
        "yt-dlp",
        "--no-warnings",
        "--playlist-end",
        "1",
        "--match-filter",
        f"duration <= {max_duration_seconds}",
        "-f",
        "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best",
        "--merge-output-format",
        "mp4",
        "-o",
        video_template,
        source_url,
    ]
    logger.info("Downloading source %s (%s)", vid_id, title)
    subprocess.run(cmd, check=True)

    video_path = work_dir / f"{vid_id}.mp4"
    if not video_path.exists():
        matches = list(work_dir.glob(f"{vid_id}.*"))
        if not matches:
            raise FileNotFoundError(f"yt-dlp did not produce a video file for {source_url}")
        video_path = matches[0]

    audio_path = work_dir / f"{vid_id}_16k.mp3"
    ffmpeg_cmd = [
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
    ]
    subprocess.run(ffmpeg_cmd, capture_output=True, check=True)

    return DownloadedSource(
        source_id=vid_id,
        url=source_url,
        title=title,
        video_path=video_path,
        audio_path=audio_path,
    )
