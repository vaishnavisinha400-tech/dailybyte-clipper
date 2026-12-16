"""AI transcription (Groq Whisper) and viral moment selection (Gemini / Groq)."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class WordTiming:
    word: str
    start: float
    end: float


@dataclass
class ClipPlan:
    start_sec: float
    end_sec: float
    hook_title: str
    instagram_caption: str
    words: list[WordTiming]


def transcribe_with_groq(audio_path: Path, groq_api_key: str) -> list[WordTiming]:
    """Transcribe audio using Groq's free-tier Whisper with word-level timestamps."""
    from groq import Groq

    client = Groq(api_key=groq_api_key)
    with audio_path.open("rb") as f:
        resp = client.audio.transcriptions.create(
            file=(audio_path.name, f.read()),
            model="whisper-large-v3-turbo",
            response_format="verbose_json",
            timestamp_granularities=["word"],
        )

    words: list[WordTiming] = []
    raw_words = getattr(resp, "words", None) or []
    for item in raw_words:
        w = item.get("word") if isinstance(item, dict) else getattr(item, "word", "")
        s = item.get("start") if isinstance(item, dict) else getattr(item, "start", 0.0)
        e = item.get("end") if isinstance(item, dict) else getattr(item, "end", 0.0)
        if w and str(w).strip():
            words.append(WordTiming(word=str(w).strip(), start=float(s), end=float(e)))
    return words


def format_transcript_chunks(words: list[WordTiming], chunk_sec: float = 5.0) -> str:
    """Format word timings into timestamped lines for LLM viral-moment selection."""
    if not words:
        return ""
    lines: list[str] = []
    bucket_start = words[0].start
    bucket_words: list[str] = []
    for w in words:
        if w.start - bucket_start >= chunk_sec and bucket_words:
            lines.append(f"[{bucket_start:.1f}s] {' '.join(bucket_words)}")
            bucket_start = w.start
            bucket_words = [w.word]
        else:
            bucket_words.append(w.word)
    if bucket_words:
        lines.append(f"[{bucket_start:.1f}s] {' '.join(bucket_words)}")
    return "\n".join(lines)


def _extract_json(text: str) -> dict[str, Any]:
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise ValueError(f"LLM response did not contain JSON: {text[:300]}")
    return json.loads(match.group(0))


def select_viral_clip(
    words: list[WordTiming],
    *,
    source_title: str,
    required_hashtags: list[str],
    min_sec: int,
    max_sec: int,
    gemini_api_key: str = "",
    groq_api_key: str = "",
) -> ClipPlan:
    """Pick the strongest 30-60s tech/AI hook moment and write hook + IG caption."""
    transcript_text = format_transcript_chunks(words)
    if not transcript_text:
        raise ValueError("Empty transcript; cannot select a clip.")

    hashtags_str = " ".join(
        h if h.startswith("#") else f"#{h}" for h in required_hashtags
    )
    prompt = f"""You are a viral short-form video editor for @thedailybyte__ (Tech & AI News Instagram Reels).
Source video title: {source_title}

Pick the SINGLE best contiguous segment between {min_sec} and {max_sec} seconds long that:
1. Starts with a strong curiosity/contrarian/breaking-tech hook in the first 3 seconds.
2. Tells a complete, punchy point or story.
3. Fits a Tech / AI / Startup audience.

Return ONLY valid JSON with these exact keys:
{{
  "start_sec": <float>,
  "end_sec": <float>,
  "hook_title": "<3 to 7 word punchy uppercase title for top banner>",
  "instagram_caption": "<2 short engaging lines + CTA + relevant tech hashtags>"
}}

Transcript:
{transcript_text[:28000]}
"""

    raw_text = ""
    if gemini_api_key:
        from google import genai

        client = genai.Client(api_key=gemini_api_key)
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        raw_text = response.text or ""
    elif groq_api_key:
        from groq import Groq

        client = Groq(api_key=groq_api_key)
        completion = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
        )
        raw_text = completion.choices[0].message.content or ""
    else:
        raise RuntimeError("Either GEMINI_API_KEY or GROQ_API_KEY must be set.")

    data = _extract_json(raw_text)
    start_sec = max(0.0, float(data["start_sec"]))
    end_sec = float(data["end_sec"])
    if end_sec - start_sec < min_sec:
        end_sec = start_sec + min_sec
    if end_sec - start_sec > max_sec:
        end_sec = start_sec + max_sec

    caption = str(data.get("instagram_caption", "")).strip()
    if hashtags_str and hashtags_str.lower() not in caption.lower():
        caption = f"{caption}\n\n{hashtags_str}".strip()

    clip_words = [
        WordTiming(
            word=w.word,
            start=max(0.0, w.start - start_sec),
            end=max(0.0, w.end - start_sec),
        )
        for w in words
        if w.end >= start_sec and w.start <= end_sec
    ]

    return ClipPlan(
        start_sec=start_sec,
        end_sec=end_sec,
        hook_title=str(data.get("hook_title", "TECH BREAKDOWN")).strip()[:60],
        instagram_caption=caption,
        words=clip_words,
    )
