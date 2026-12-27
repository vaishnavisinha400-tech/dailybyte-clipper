"""FFmpeg + OpenCV 9:16 smart speaker crop, animated ASS captions, and watermark overlay."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

import requests

from cloud_clipper.ai_analyzer import ClipPlan, WordTiming

logger = logging.getLogger(__name__)


def _fmt_ass_time(seconds: float) -> str:
    cs = max(0, int(round(seconds * 100)))
    h = cs // 360000
    cs %= 360000
    m = cs // 6000
    cs %= 6000
    s = cs // 100
    cs %= 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape_ass(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").replace("\n", "\\N")


def build_ass_subtitles(
    words: list[WordTiming],
    *,
    hook_title: str,
    clip_duration: float,
    output_path: Path,
) -> Path:
    """Create an ASS subtitle file with a top hook banner and word-highlighted captions."""
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Hook,DejaVu Sans,64,&H00FFFFFF,&H000000FF,&H00000000,&HAA000000,-1,0,0,0,100,100,0,0,3,14,0,8,60,60,150,1
Style: Caption,DejaVu Sans,76,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,60,60,280,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    if hook_title.strip():
        hook_end = min(clip_duration, 6.0)
        events.append(
            f"Dialogue: 1,0:00:00.00,{_fmt_ass_time(hook_end)},Hook,,0,0,0,,{_escape_ass(hook_title.upper())}"
        )

    # Group words into 3-word chunks, highlighting one active word at a time
    chunk_size = 3
    for i in range(0, len(words), chunk_size):
        chunk = words[i : i + chunk_size]
        for active_idx, active_word in enumerate(chunk):
            start_t = active_word.start
            end_t = (
                chunk[active_idx + 1].start
                if active_idx + 1 < len(chunk)
                else max(active_word.end, active_word.start + 0.25)
            )
            if end_t <= start_t:
                end_t = start_t + 0.15

            parts: list[str] = []
            for j, w in enumerate(chunk):
                escaped = _escape_ass(w.word.upper())
                if j == active_idx:
                    parts.append(r"{\c&H00FFFF&}" + escaped + r"{\c&HFFFFFF&}")
                else:
                    parts.append(escaped)

            line_text = " ".join(parts)
            events.append(
                f"Dialogue: 0,{_fmt_ass_time(start_t)},{_fmt_ass_time(end_t)},Caption,,0,0,0,,{line_text}"
            )

    output_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return output_path


def detect_speaker_crop_x(
    video_path: Path,
    *,
    start_sec: float,
    end_sec: float,
    frame_width: int,
    crop_width: int,
) -> int:
    """Sample frames in [start_sec, end_sec] to center 9:16 crop on the speaker's face."""
    import cv2

    default_x = max(0, (frame_width - crop_width) // 2)
    if not hasattr(cv2, "CascadeClassifier"):
        # OpenCV 5+ removed the Haar cascade API; a centered crop is the safe fallback.
        logger.warning("OpenCV face cascades unavailable; using centered crop")
        return default_x
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return default_x

    cascade_path = str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml")
    face_cascade = cv2.CascadeClassifier(cascade_path)
    centers: list[float] = []

    try:
        t = start_sec
        step = max(0.5, (end_sec - start_sec) / 16.0)
        while t <= end_sec:
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            ok, frame = cap.read()
            if ok and frame is not None:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                faces = face_cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5, minSize=(40, 40))
                if len(faces) > 0:
                    # Pick largest face
                    x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
                    centers.append(x + w / 2.0)
            t += step
    finally:
        cap.release()

    if not centers:
        return default_x

    centers.sort()
    median_cx = centers[len(centers) // 2]
    crop_x = int(round(median_cx - crop_width / 2.0))
    return max(0, min(frame_width - crop_width, crop_x))


def _probe_dimensions(video_path: Path) -> tuple[int, int]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height",
        "-of",
        "csv=s=x:p=0",
        str(video_path),
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    w_str, h_str = out.split("x", 1)
    return int(w_str), int(h_str)


def render_vertical_reel(
    source_video: Path,
    plan: ClipPlan,
    output_path: Path,
    *,
    watermark_url: str | None = None,
) -> Path:
    """Cut, 9:16 smart-crop, burn animated ASS subtitles, and optionally add watermark."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    duration = max(1.0, plan.end_sec - plan.start_sec)

    ass_path = output_path.with_suffix(".ass")
    build_ass_subtitles(
        plan.words,
        hook_title=plan.hook_title,
        clip_duration=duration,
        output_path=ass_path,
    )

    src_w, src_h = _probe_dimensions(source_video)
    crop_w = min(src_w, int(round(src_h * 9 / 16)))
    if crop_w % 2 == 1:
        crop_w -= 1
    crop_x = detect_speaker_crop_x(
        source_video,
        start_sec=plan.start_sec,
        end_sec=plan.end_sec,
        frame_width=src_w,
        crop_width=crop_w,
    )

    watermark_path: Path | None = None
    if watermark_url:
        try:
            resp = requests.get(watermark_url, timeout=15)
            resp.raise_for_status()
            watermark_path = output_path.with_suffix(".watermark.png")
            watermark_path.write_bytes(resp.content)
        except requests.RequestException as exc:
            logger.warning("Could not download watermark (%s): %s", watermark_url, exc)
            watermark_path = None

    ass_escaped = str(ass_path).replace("\\", "/").replace(":", "\\:")
    base_vf = f"crop={crop_w}:{src_h}:{crop_x}:0,scale=1080:1920,ass='{ass_escaped}'"

    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{plan.start_sec:.3f}",
        "-t",
        f"{duration:.3f}",
        "-i",
        str(source_video),
    ]

    if watermark_path and watermark_path.exists():
        cmd.extend(["-i", str(watermark_path)])
        cmd.extend(
            [
                "-filter_complex",
                f"[0:v]{base_vf}[v0];[1:v]scale=180:-1[wm];[v0][wm]overlay=W-w-40:40[vout]",
                "-map",
                "[vout]",
                "-map",
                "0:a?",
            ]
        )
    else:
        cmd.extend(["-vf", base_vf])

    cmd.extend(
        [
            "-threads",
            "2",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "21",
            "-pix_fmt",
            "yuv420p",
            "-af",
            "loudnorm=I=-14:TP=-1.5:LRA=11",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    )

    logger.info("Rendering Reel to %s", output_path)
    subprocess.run(cmd, check=True)
    return output_path
