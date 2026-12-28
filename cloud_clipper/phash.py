"""Perceptual-hash (dHash) dedupe for rendered reels.

Catches the same moment re-uploaded under a different source URL, which
source-id dedupe cannot see. Hash = 64-bit difference hash of a mid-clip
frame extracted with FFmpeg (no extra dependencies). Everything here is
best-effort: any failure returns None/False and the pipeline proceeds.
"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)

# Hamming distance (of 64 bits) at or below which two frames are the same moment.
DUPLICATE_THRESHOLD = 5


def dhash_from_gray(pixels: list[list[int]]) -> int:
    """64-bit dHash from a 9x8 (w x h) grayscale matrix."""
    value = 0
    for row in pixels[:8]:
        for x in range(8):
            value = (value << 1) | (1 if row[x] > row[x + 1] else 0)
    return value


def frame_phash(video_path: Path, at_sec: float = 2.0) -> int | None:
    """dHash of one frame via FFmpeg raw grayscale pipe; None on any failure."""
    try:
        cmd = [
            "ffmpeg", "-v", "error", "-ss", f"{max(0.0, at_sec):.2f}",
            "-i", str(video_path), "-frames:v", "1",
            "-vf", "scale=9:8", "-f", "rawvideo", "-pix_fmt", "gray", "-",
        ]
        raw = subprocess.check_output(cmd, timeout=60)
        if len(raw) < 72:
            return None
        pixels = [list(raw[r * 9:(r + 1) * 9]) for r in range(8)]
        return dhash_from_gray(pixels)
    except Exception as exc:  # noqa: BLE001 - dedupe is best-effort
        logger.warning("Frame phash failed (%s); skipping dedupe check", type(exc).__name__)
        return None


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def find_near_duplicate(
    phash_value: int | None,
    known_hashes: list[int],
    *,
    threshold: int = DUPLICATE_THRESHOLD,
) -> int | None:
    """Return the closest known hash within threshold, else None."""
    if phash_value is None:
        return None
    for known in known_hashes:
        try:
            if hamming(phash_value, int(known)) <= threshold:
                return int(known)
        except (TypeError, ValueError):
            continue
    return None
