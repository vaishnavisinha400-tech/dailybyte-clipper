"""FFmpeg + OpenCV 9:16 smart speaker crop, animated ASS captions, and watermark overlay."""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

import requests

from cloud_clipper.ai_analyzer import ClipPlan, WordTiming, cap_hook_title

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
Style: Caption,DejaVu Sans,76,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,60,60,400,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    hook_title = cap_hook_title(hook_title)
    if hook_title.strip():
        hook_end = min(clip_duration, 3.0)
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
    default_x = max(0, (frame_width - crop_width) // 2)
    try:
        import cv2
    except ImportError:
        logger.warning("OpenCV unavailable; using centered crop")
        return default_x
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


def compute_keep_segments(
    words: list[WordTiming],
    duration: float,
    *,
    max_gap: float = 0.4,
    pad: float = 0.12,
) -> list[tuple[float, float]]:
    """Clip-relative segments to keep after cutting word gaps > ``max_gap``.

    Also trims leading/trailing dead air (loop-friendly ending: the last word
    ends ~0.3s before the clip does). Returns [] when nothing should change
    (no words, or a single segment covering ~the whole clip).
    """
    if not words or duration <= 0:
        return []
    ordered = sorted(words, key=lambda w: w.start)
    segments: list[tuple[float, float]] = []
    seg_start = max(0.0, ordered[0].start - pad)
    prev_end = ordered[0].end
    for word in ordered[1:]:
        if word.start - prev_end > max_gap:
            segments.append((seg_start, min(duration, prev_end + pad)))
            seg_start = max(0.0, word.start - pad)
        prev_end = max(prev_end, word.end)
    segments.append((seg_start, min(duration, prev_end + 0.3)))
    segments = [(s, e) for s, e in segments if e - s > 0.05]
    if not segments:
        return []
    total = sum(e - s for s, e in segments)
    if len(segments) == 1 and total >= duration - 0.25:
        return []
    if total < duration * 0.5:
        # Cutting more than half the clip means timings are untrustworthy.
        logger.warning("Dead-air cut would remove >50%% of clip; keeping original")
        return []
    return segments


def remap_words(words: list[WordTiming], segments: list[tuple[float, float]]) -> list[WordTiming]:
    """Shift word timings onto the concatenated keep-segments timeline."""
    if not segments:
        return list(words)
    offsets: list[tuple[float, float, float]] = []  # (seg_start, seg_end, new_start)
    cursor = 0.0
    for start, end in segments:
        offsets.append((start, end, cursor))
        cursor += end - start
    remapped: list[WordTiming] = []
    for word in words:
        for seg_start, seg_end, new_start in offsets:
            if seg_start - 0.001 <= word.start <= seg_end + 0.001:
                shift = new_start - seg_start
                remapped.append(
                    WordTiming(word=word.word, start=max(0.0, word.start + shift),
                               end=max(0.0, word.end + shift))
                )
                break
    return remapped


def select_cover_offset_ms(video_path: Path, duration: float) -> int:
    """Pick a cover-frame timestamp (ms) via sharpness+motion sampling.

    Uses OpenCV when available; any failure falls back to 1s (or mid-clip).
    """
    fallback = int(min(1000, max(0.0, duration * 500)))
    try:
        import cv2
        import numpy as np

        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return fallback
        best_t, best_score, prev_gray = fallback / 1000.0, -1.0, None
        samples = 12
        for i in range(samples):
            t = duration * (i + 0.5) / samples
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            motion = 0.0
            if prev_gray is not None and prev_gray.shape == gray.shape:
                motion = float(np.mean(cv2.absdiff(gray, prev_gray)))
            prev_gray = gray
            score = sharpness + motion * 50.0
            if score > best_score:
                best_score, best_t = score, t
        cap.release()
        return int(best_t * 1000)
    except Exception as exc:  # noqa: BLE001 - cover is best-effort
        logger.warning("Cover frame selection failed (%s); using fallback offset", type(exc).__name__)
        return fallback


def render_vertical_reel(
    source_video: Path,
    plan: ClipPlan,
    output_path: Path,
    *,
    watermark_url: str | None = None,
) -> Path:
    """Cut, 9:16 smart-crop, burn animated ASS subtitles, and optionally add watermark.

    Phase 2: dead-air gaps >0.4s are cut (DEAD_AIR_CUT, default on) with
    captions remapped; a zoom punch-in lands at ~3s (ZOOM_PUNCH, default on).
    Any failure in the enhanced path retries once with the plain render.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    duration = max(1.0, plan.end_sec - plan.start_sec)

    segments: list[tuple[float, float]] = []
    if os.environ.get("DEAD_AIR_CUT", "1").strip().lower() not in ("0", "false", "no"):
        try:
            segments = compute_keep_segments(plan.words, duration)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Dead-air analysis failed (%s); rendering uncut", type(exc).__name__)
            segments = []
    words = remap_words(plan.words, segments)
    effective_duration = sum(e - s for s, e in segments) if segments else duration
    if segments:
        logger.info(
            "Dead-air cut: %d segments, %.1fs -> %.1fs",
            len(segments), duration, effective_duration,
        )

    ass_path = output_path.with_suffix(".ass")
    build_ass_subtitles(
        words,
        hook_title=plan.hook_title,
        clip_duration=effective_duration,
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
    zoom = ""
    if os.environ.get("ZOOM_PUNCH", "1").strip().lower() not in ("0", "false", "no"):
        zoom = (
            ",zoompan=z='if(between(in/30,3,6),1.08,1)'"
            ":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30"
        )
    base_vf = f"crop={crop_w}:{src_h}:{crop_x}:0,scale=1080:1920{zoom},ass='{ass_escaped}'"

    def build_cmd(use_segments: bool, use_zoom: bool) -> list[str]:
        vf = base_vf if use_zoom else base_vf.replace(zoom, "") if zoom else base_vf
        cmd = ["ffmpeg", "-y", "-ss", f"{plan.start_sec:.3f}", "-t", f"{duration:.3f}",
               "-i", str(source_video)]
        wm_index = None
        if watermark_path and watermark_path.exists():
            cmd.extend(["-i", str(watermark_path)])
            wm_index = 1
        parts: list[str] = []
        if use_segments and segments:
            labels = []
            for i, (seg_start, seg_end) in enumerate(segments):
                parts.append(
                    f"[0:v]trim=start={seg_start:.3f}:end={seg_end:.3f},setpts=PTS-STARTPTS[v{i}]"
                )
                parts.append(
                    f"[0:a]atrim=start={seg_start:.3f}:end={seg_end:.3f},asetpts=PTS-STARTPTS[a{i}]"
                )
                labels.append(f"[v{i}][a{i}]")
            parts.append(
                "".join(labels) + f"concat=n={len(segments)}:v=1:a=1[vcat][acat]"
            )
            parts.append(f"[vcat]{vf}[v0]")
            audio_label = "[acat]"
        else:
            parts.append(f"[0:v]{vf}[v0]")
            audio_label = "0:a?"
        if wm_index is not None:
            parts.append(f"[{wm_index}:v]scale=180:-1[wm]")
            parts.append("[v0][wm]overlay=W-w-40:40[vout]")
            video_label = "[vout]"
        else:
            video_label = "[v0]"
        if audio_label == "[acat]":
            parts.append("[acat]aresample=async=1:first_pts=0,loudnorm=I=-14:TP=-1.5:LRA=11[aout]")
            audio_map = "[aout]"
        else:
            audio_map = audio_label
        cmd.extend(["-filter_complex", ";".join(parts), "-map", video_label, "-map", audio_map])
        if audio_map == "0:a?":
            cmd.extend(["-af", "loudnorm=I=-14:TP=-1.5:LRA=11"])
        cmd.extend([
            "-threads", "2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-ac", "2", "-movflags", "+faststart", str(output_path),
        ])
        return cmd

    logger.info("Rendering Reel to %s", output_path)
    try:
        subprocess.run(build_cmd(use_segments=True, use_zoom=True), check=True)
    except subprocess.CalledProcessError:
        logger.warning("Enhanced render failed; retrying plain render")
        # Rebuild captions on the uncut timeline for the fallback.
        build_ass_subtitles(
            plan.words, hook_title=plan.hook_title,
            clip_duration=duration, output_path=ass_path,
        )
        subprocess.run(build_cmd(use_segments=False, use_zoom=False), check=True)
    return output_path
