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
    scores: dict[str, float] | None = None
    rejected_candidates: list[dict[str, Any]] | None = None


def cap_hook_title(title: str, max_words: int = 7) -> str:
    """Cap a hook banner at ``max_words`` words, trimming dangling punctuation."""
    words = str(title or "").strip().split()
    if len(words) <= max_words:
        return " ".join(words)
    return " ".join(words[:max_words]).rstrip(" ,;:-")


def candidate_weighted_score(candidate: dict[str, Any]) -> float:
    """Weighted hook/retention/share score (0-10 inputs, missing = neutral 5)."""
    def _score(key: str) -> float:
        try:
            return max(0.0, min(10.0, float(candidate.get(key, 5))))
        except (TypeError, ValueError):
            return 5.0

    return 0.45 * _score("hook_score") + 0.35 * _score("retention_score") + 0.20 * _score("share_score")


def pick_best_candidate(data: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Pick the best of Gemini's top-3 candidates; single-candidate replies pass through."""
    raw = data.get("candidates")
    candidates = [c for c in raw if isinstance(c, dict) and "start_sec" in c and "end_sec" in c] if isinstance(raw, list) else []
    if not candidates:
        return data, []
    ranked = sorted(candidates, key=candidate_weighted_score, reverse=True)
    best, rejected = ranked[0], ranked[1:]
    for cand in rejected:
        logger.info(
            "Rejected clip candidate %.2fs-%.2fs hook=%r weighted=%.2f",
            float(cand.get("start_sec", 0)), float(cand.get("end_sec", 0)),
            str(cand.get("hook_title", ""))[:60], candidate_weighted_score(cand),
        )
    logger.info(
        "Selected clip candidate %.2fs-%.2fs weighted=%.2f of %d candidates",
        float(best.get("start_sec", 0)), float(best.get("end_sec", 0)),
        candidate_weighted_score(best), len(candidates),
    )
    return best, rejected


def _parse_whisper_words(resp: Any) -> list[WordTiming]:
    raw_words = getattr(resp, "words", None)
    if raw_words is None and isinstance(resp, dict):
        raw_words = resp.get("words")
    parsed: list[WordTiming] = []
    for item in raw_words or []:
        word = item.get("word") if isinstance(item, dict) else getattr(item, "word", None)
        start = item.get("start") if isinstance(item, dict) else getattr(item, "start", None)
        end = item.get("end") if isinstance(item, dict) else getattr(item, "end", None)
        if word and start is not None and end is not None:
            parsed.append(WordTiming(word=str(word).strip(), start=float(start), end=float(end)))
    return parsed


def _translate_words_to_english(
    words: list[WordTiming],
    groq_api_key: str = "",
    gemini_api_key: str = "",
    gemini_model: str = "gemini-3.5-flash-lite",
) -> list[WordTiming]:
    """Translate non-English word timings to English while preserving timestamps."""
    import json
    import os

    if not words:
        return words
    detected_text = " ".join(w.word for w in words if w.word).strip()
    if not detected_text:
        return words
    if sum(1 for ch in detected_text if ord(ch) > 127) == 0:
        return words

    gemini_key = gemini_api_key or os.getenv("GEMINI_API_KEY", "")
    groq_key = groq_api_key or os.getenv("GROQ_API_KEY", "")

    system_prompt = (
        "Translate each word/token in the JSON array to natural English for video captions. "
        "Return ONLY a JSON array of strings of the exact same length."
    )

    def _translate_batch(batch: list[WordTiming]) -> list[WordTiming]:
        payload = [w.word for w in batch]
        raw = ""

        if gemini_key:
            try:
                from google import genai

                client = genai.Client(api_key=gemini_key)
                for model_name in [gemini_model, *GEMINI_MODEL_FALLBACKS]:
                    try:
                        resp = client.models.generate_content(
                            model=model_name,
                            contents=f"{system_prompt}\n\n{json.dumps(payload, ensure_ascii=False)}",
                        )
                        raw = (getattr(resp, "text", None) or "").strip()
                        if raw:
                            break
                    except Exception:
                        continue
            except Exception as exc:  # noqa: BLE001
                logger.warning("Gemini word translation failed (%s)", type(exc).__name__)

        if not raw and groq_key:
            try:
                from groq import Groq

                client = Groq(api_key=groq_key)
                for model_name in ("llama-3.3-70b-versatile", "llama-3.1-8b-instant"):
                    try:
                        completion = client.chat.completions.create(
                            model=model_name,
                            messages=[
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                            ],
                            temperature=0.1,
                        )
                        raw = (completion.choices[0].message.content or "").strip()
                        if raw:
                            break
                    except Exception:
                        continue
            except Exception as exc:  # noqa: BLE001
                logger.warning("Groq word translation failed (%s)", type(exc).__name__)

        if not raw:
            return batch

        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE).strip()
        try:
            en_tokens = json.loads(raw)
            if isinstance(en_tokens, list) and len(en_tokens) == len(batch):
                return [
                    WordTiming(word=str(tok).strip() or orig.word, start=orig.start, end=orig.end)
                    for orig, tok in zip(batch, en_tokens)
                ]
        except Exception:  # noqa: BLE001
            pass
        return batch

    translated: list[WordTiming] = []
    batch_size = 80
    for i in range(0, len(words), batch_size):
        translated.extend(_translate_batch(words[i : i + batch_size]))
    return translated


def _groq_transcribe_file(client: Any, path: Path) -> list[WordTiming]:
    with path.open("rb") as f:
        payload = f.read()
    try:
        resp = client.audio.translations.create(
            file=(path.name, payload),
            model="whisper-large-v3-turbo",
            response_format="verbose_json",
        )
        words = _parse_whisper_words(resp)
        if words:
            return words
    except Exception as exc:  # noqa: BLE001
        logger.warning("Groq audio translation unavailable (%s); falling back to transcription", type(exc).__name__)

    resp = client.audio.transcriptions.create(
        file=(path.name, payload),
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


def _audio_duration_seconds(path: Path) -> float | None:
    """Probe audio duration with ffprobe; None when probing is unavailable."""
    import subprocess

    try:
        proc = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
    except Exception:  # noqa: BLE001 - probing is best-effort
        return None
    try:
        return float(proc.stdout.strip())
    except ValueError:
        return None


# Groq rejects oversized audio uploads (HTTP 413); chunk long VOD audio so every
# request stays well under the API limit.
_MAX_TRANSCRIBE_SECONDS = 1500.0


def transcribe_with_groq(audio_path: Path, groq_api_key: str) -> list[WordTiming]:
    """Transcribe audio using Groq's free-tier Whisper with word-level timestamps.

    Long recordings are split into timed chunks with ffmpeg and transcribed
    separately, with chunk offsets added back so timestamps stay global.
    """
    import subprocess
    import tempfile
    from groq import Groq

    logger.info("Transcribing audio file %s", audio_path.name)
    client = Groq(api_key=groq_api_key)

    duration = _audio_duration_seconds(audio_path)
    if duration is None or duration <= _MAX_TRANSCRIBE_SECONDS:
        words = _groq_transcribe_file(client, audio_path)
        logger.info("Transcription complete: %d timed words", len(words))
        return words

    chunk_count = int(duration // _MAX_TRANSCRIBE_SECONDS) + 1
    logger.info(
        "Audio is %.0fs long; splitting into %d chunk(s) of at most %.0fs",
        duration,
        chunk_count,
        _MAX_TRANSCRIBE_SECONDS,
    )
    words: list[WordTiming] = []
    with tempfile.TemporaryDirectory(prefix="clip-audio-") as chunk_dir:
        for index in range(chunk_count):
            start = index * _MAX_TRANSCRIBE_SECONDS
            chunk_path = Path(chunk_dir) / f"chunk_{index:03d}.mp3"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-ss",
                    f"{start:.3f}",
                    "-t",
                    f"{_MAX_TRANSCRIBE_SECONDS:.3f}",
                    "-i",
                    str(audio_path),
                    "-vn",
                    "-c",
                    "copy",
                    str(chunk_path),
                ],
                check=True,
                capture_output=True,
            )
            chunk_words = _groq_transcribe_file(client, chunk_path)
            for word in chunk_words:
                words.append(
                    WordTiming(
                        word=word.word,
                        start=word.start + start,
                        end=word.end + start,
                    )
                )
            logger.info(
                "Chunk %d/%d transcribed: %d words (offset %.0fs)",
                index + 1,
                chunk_count,
                len(chunk_words),
                start,
            )
    logger.info("Transcription complete: %d timed words", len(words))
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


# Newest-first fallbacks; GEMINI_MODEL can override the primary candidate.
GEMINI_MODEL_FALLBACKS = (
    "gemini-2.5-flash",
    "gemini-2.0-flash",
    "gemini-flash-latest",
)


NICHOES = {
    "creator_streamer": "Creator, Streamer & Growing YouTuber",
    "movie_paid": "Paid Movie Clip & Caption",
    "brand_promo": "Brand Promotions",
    "gaming_streaming": "Streaming Platforms, Gamers & Gaming",
}

_CATEGORY_KEYWORDS = {
    "creator_streamer": {
        "ishowspeed", "ishow speed", "i show speed", "tjr", "streamer", "streamers", "clipping", "clip", "clips",
        "creator", "creators", "youtuber", "youtubers", "vlog", "vlogs", "irl",
        "podcast", "podcasts", "highlight", "highlights",
    },
    "movie_paid": {
        "movie", "movies", "film", "films", "cinema", "trailer", "trailers",
        "caption", "captions", "captioning", "subtitle", "subtitles", "edit", "edits",
        "show", "shows", "series", "anime", "entertainment",
    },
    "brand_promo": {
        "brand", "brands", "brand promotion", "brand promotions", "sponsored", "sponsor",
        "sponsorship", "sponsorships", "promo", "promos", "promotion", "promotions",
        "campaign", "campaigns", "product", "products", "launch", "launches", "review",
        "reviews", "ad", "ads",
    },
    "gaming_streaming": {
        "gaming", "gamer", "gamers", "game", "games", "gameplay", "esports", "twitch",
        "youtube gaming", "kick", "streaming", "live", "livestream", "live streaming",
        "console", "pc gaming",
    },
}


def _normalize_category_text(value: str) -> str:
    """Normalize hashtags and punctuation while retaining phrase boundaries."""
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", value)
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _determine_niche_category(
    required_hashtags: list[str], campaign_niche_tags: list[str] | None = None
) -> str:
    """Determine a clip prompt category from campaign tags, hashtags, and title text."""
    text = _normalize_category_text(" ".join(
        str(value)
        for value in [*(required_hashtags or []), *(campaign_niche_tags or [])]
        if value
    ))
    padded_text = f" {text} "
    # Resolve specific campaign types before generic creator/clip terminology.
    category_order = ("movie_paid", "brand_promo", "gaming_streaming", "creator_streamer")
    for category in category_order:
        for keyword in _CATEGORY_KEYWORDS[category]:
            normalized_keyword = _normalize_category_text(keyword)
            if f" {normalized_keyword} " in padded_text:
                return category
    return "tech_ai"


def _build_prompt_niche_instruction(
    category: str, source_title: str, min_sec: int, max_sec: int
) -> str:
    """Build the niche-specific selection instruction segment."""
    instructions = {
        "creator_streamer": """Creator/Streamer Clipping Instagram Reels. Select a funny, dramatic, or highlight-worthy creator moment with a strong personality or reaction hook in the first 3 seconds. Favor punchiness and shareability, with clear speech suitable for captions.""",
        "movie_paid": """Movie/Entertainment Instagram Reels. Select a memorable quote, cliffhanger, or iconic scene that starts strongly, is emotionally resonant or discussion-worthy, and has clear dialogue suitable for captions.""",
        "brand_promo": """Brand Promotion Instagram Reels. Select a clear product feature, benefit, or brand message near the start. Highlight the compelling value proposition and call to action, and ensure the product or brand is referenced.""",
        "gaming_streaming": """Gaming/Streaming Instagram Reels. Select an exciting gameplay moment, clutch play, bug, or funny gamer reaction with a strong opening. Include recognizable game-specific context.""",
        "tech_ai": """Tech & AI News Instagram Reels. Select a strong curiosity, contrarian, or breaking-tech hook in the first 3 seconds and a complete, punchy point or story for a Tech / AI / Startup audience.""",
    }
    category_instruction = instructions.get(category, instructions["tech_ai"])
    title = source_title.replace("\n", " ").strip()
    return f"""You are a viral short-form video editor for @thedailybyte__. Focus: {category_instruction}
Source video title: {title}

Pick the TOP 3 contiguous candidate segments, each between {min_sec} and {max_sec} seconds long.
Score each candidate 0-10 for hook strength (first 2 seconds), retention (would a viewer
watch to the end), and shareability (would a viewer send it to a friend). Be honest and
differentiate the scores; do not give every candidate the same score.
Return ONLY valid JSON with this exact shape:
{{
  "candidates": [
    {{
      "start_sec": <float>,
      "end_sec": <float>,
      "hook_title": "<3 to 7 word punchy title for top banner>",
      "instagram_caption": "<2 short engaging lines + CTA + relevant hashtags>",
      "hook_score": <0-10>,
      "retention_score": <0-10>,
      "share_score": <0-10>
    }}
  ]
}}
"""


def select_viral_clip(
    words: list[WordTiming],
    *,
    source_title: str,
    required_hashtags: list[str],
    min_sec: int,
    max_sec: int,
    gemini_api_key: str = "",
    groq_api_key: str = "",
    niche_category: str = "tech_ai",
    gemini_model: str = "gemini-3.5-flash-lite",
    winner_examples: list[str] | None = None,
) -> ClipPlan:
    """Select a niche-appropriate clip and prepare its caption and timed words."""
    transcript_text = format_transcript_chunks(words)
    if not transcript_text:
        raise ValueError("Empty transcript; cannot select a clip.")

    hashtags_str = " ".join(
        tag if tag.startswith("#") else f"#{tag.lstrip('#')}"
        for tag in required_hashtags
        if tag and tag.strip()
    )
    prompt = _build_prompt_niche_instruction(
        niche_category, source_title, min_sec, max_sec
    )
    examples = [str(e).strip() for e in (winner_examples or []) if str(e).strip()][:5]
    if examples:
        prompt += (
            "\nHooks from our best-performing past reels (match this energy and "
            "specificity; do not copy them verbatim):\n"
            + "\n".join(f"- {example}" for example in examples)
            + "\n"
        )
    prompt += f"\nTranscript:\n{transcript_text[:28000]}\n"

    logger.info(
        "Selecting %d-%d second clip for category '%s' from %d transcript words",
        min_sec,
        max_sec,
        niche_category,
        len(words),
    )
    raw_text = ""
    if gemini_api_key:
        from google import genai

        client = genai.Client(api_key=gemini_api_key)
        # Gemini retires model versions over time; try candidates in order so a
        # 404 on one model does not fail the pipeline.
        candidates = [gemini_model, *GEMINI_MODEL_FALLBACKS]
        seen: set[str] = set()
        last_error: Exception | None = None
        for model in candidates:
            if model in seen:
                continue
            seen.add(model)
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=prompt,
                )
                raw_text = response.text or ""
                last_error = None
                break
            except Exception as exc:  # noqa: BLE001 - retry with the next model
                message = str(exc)
                if "404" in message or "NOT_FOUND" in message:
                    logger.warning("Gemini model %s is unavailable; trying the next candidate", model)
                    last_error = exc
                    continue
                raise
        if last_error is not None and not raw_text:
            raise last_error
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

    data, rejected = pick_best_candidate(_extract_json(raw_text))
    start_sec = max(0.0, float(data["start_sec"]))
    end_sec = float(data["end_sec"])
    if end_sec - start_sec < min_sec:
        end_sec = start_sec + min_sec
    if end_sec - start_sec > max_sec:
        end_sec = start_sec + max_sec
    if end_sec <= start_sec:
        raise ValueError("Model returned an invalid clip interval.")

    caption = str(data.get("instagram_caption", "")).strip()
    if hashtags_str and hashtags_str.lower() not in caption.lower():
        caption = f"{caption}\n\n{hashtags_str}".strip()

    clip_words = [
        WordTiming(
            word=word.word,
            start=max(0.0, word.start - start_sec),
            end=max(0.0, word.end - start_sec),
        )
        for word in words
        if word.end >= start_sec and word.start <= end_sec
    ]
    hook_title = cap_hook_title(str(data.get("hook_title", "DAILYBYTE HIGHLIGHT")).strip()[:60])
    logger.info(
        "Clip selected: %.2fs-%.2fs (%d words), hook=%r",
        start_sec,
        end_sec,
        len(clip_words),
        hook_title,
    )
    clip_words = _translate_words_to_english(
        clip_words,
        groq_api_key=groq_api_key,
        gemini_api_key=gemini_api_key,
        gemini_model=gemini_model,
    )
    scores = {
        key: float(data[key])
        for key in ("hook_score", "retention_score", "share_score")
        if isinstance(data.get(key), (int, float))
    } or None
    return ClipPlan(
        start_sec=start_sec,
        end_sec=end_sec,
        hook_title=hook_title,
        instagram_caption=caption,
        words=clip_words,
        scores=scores,
        rejected_candidates=rejected or None,
    )
