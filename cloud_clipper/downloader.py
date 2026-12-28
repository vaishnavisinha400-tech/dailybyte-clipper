"""Source video discovery and download via yt-dlp."""

from __future__ import annotations

import hashlib
import atexit
import html
import json
import logging
import os
import re
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import requests

logger = logging.getLogger(__name__)

# Circuit-breaker env overrides for fast-fail on dead sources
_DISABLE_YT_COOKIES_ON_FORMAT_FAIL = os.environ.get("DISABLE_YT_COOKIES_ON_FORMAT_FAIL", "0") == "1"
_SKIP_BROKEN_KICK_VODS = os.environ.get("SKIP_BROKEN_KICK_VODS", "0") == "1"

_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
_ATOM = "{http://www.w3.org/2005/Atom}"
_YT = "{http://www.youtube.com/xml/schemas/2015}"
_YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YOUTUBE_CHANNEL_RE = re.compile(r"^UC[A-Za-z0-9_-]{22}$")


class SourceResolutionError(RuntimeError):
    """Safe, non-sensitive explanation for a source that cannot be resolved."""


@dataclass(frozen=True)
class ResolvedSource:
    """A concrete video selected from a channel, playlist or direct URL."""

    video_id: str
    title: str
    url: str
    duration_seconds: int | None = None


@dataclass
class DownloadedSource:
    source_id: str
    url: str
    title: str
    video_path: Path
    audio_path: Path


def _stable_id(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def _is_youtube(url: str) -> bool:
    host = _host(url)
    return host == "youtu.be" or host.endswith("youtube.com")


def source_adapter(url: str) -> str:
    """Name the extraction path used for a source URL (logged for diagnosis)."""
    if _is_youtube(url):
        return "direct"
    if _is_kick(url):
        return "kick"
    return "yt-dlp"


def _is_kick(url: str) -> bool:
    host = _host(url)
    return host == "kick.com" or host.endswith(".kick.com")


@lru_cache(maxsize=128)
def _fetch_text(url: str, timeout: float = 20.0) -> str:
    """GET a public page as a browser would; cached to avoid duplicate requests."""
    headers = {
        "User-Agent": _BROWSER_UA,
        "Accept-Language": "en-US,en;q=0.9",
    }
    for attempt in range(2):
        response = requests.get(url, headers=headers, timeout=timeout)
        if response.status_code in (429, 500, 502, 503, 504) and attempt == 0:
            time.sleep(1.5)
            continue
        response.raise_for_status()
        return response.text
    raise RuntimeError("unreachable")


def _youtube_video_id(url: str) -> str | None:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host == "youtu.be":
        candidate = parts.path.strip("/").split("/")[0]
        return candidate if _YOUTUBE_ID_RE.fullmatch(candidate) else None

    query_id = parse_qs(parts.query).get("v", [""])[0]
    if _YOUTUBE_ID_RE.fullmatch(query_id):
        return query_id

    match = re.match(r"^/(?:shorts|live|embed|v)/([A-Za-z0-9_-]{11})(?:/|$)", parts.path)
    return match.group(1) if match else None


def _youtube_channel_id(url: str) -> str:
    path_match = re.search(r"/channel/(UC[A-Za-z0-9_-]{22})", urlsplit(url).path)
    if path_match:
        return path_match.group(1)

    query_id = parse_qs(urlsplit(url).query).get("channel_id", [""])[0]
    if _YOUTUBE_CHANNEL_RE.fullmatch(query_id):
        return query_id

    try:
        page = _fetch_text(url)
    except Exception as exc:  # noqa: BLE001 - converted to a safe domain error
        raise SourceResolutionError(
            f"YouTube channel page unavailable ({type(exc).__name__})"
        ) from exc

    match = re.search(r'"externalId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"', page)
    if not match:
        match = re.search(r'"channelId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"', page)
    if match:
        logger.info("Resolved YouTube channel id %s for %s", match.group(1), _host(url))
        return match.group(1)

    # Last resort: ask yt-dlp to identify the channel (it may be blocked on CI IPs).
    try:
        proc = subprocess.run(
            [
                "yt-dlp",
                "--no-warnings",
                *_cookie_args(url),
                "--flat-playlist",
                "--playlist-end",
                "1",
                "--print",
                "%(channel_id)s",
                url,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        raise SourceResolutionError(
            "YouTube channel id not found in page or yt-dlp output"
        ) from exc

    channel_id = proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else ""
    if not _YOUTUBE_CHANNEL_RE.fullmatch(channel_id):
        raise SourceResolutionError("YouTube channel id not found")
    return channel_id


@lru_cache(maxsize=64)
def _youtube_feed_entries(channel_id: str, limit: int = 20) -> tuple[tuple[str, str], ...]:
    """Return the newest (video_id, title) pairs from a public YouTube RSS feed."""
    feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    try:
        payload = _fetch_text(feed_url, timeout=20.0)
    except Exception as exc:  # noqa: BLE001 - converted to a safe domain error
        status = getattr(getattr(exc, "response", None), "status_code", None)
        detail = f"HTTP {status}" if status else type(exc).__name__
        raise SourceResolutionError(f"YouTube RSS feed unavailable ({detail})") from exc

    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise SourceResolutionError("YouTube RSS feed was not valid XML") from exc

    entries: list[tuple[str, str]] = []
    for entry in root.findall(f"{_ATOM}entry")[:limit]:
        video_el = entry.find(f"{_YT}videoId")
        title_el = entry.find(f"{_ATOM}title")
        video_id = (video_el.text or "").strip() if video_el is not None else ""
        title = (title_el.text or "").strip() if title_el is not None else "Source Video"
        if _YOUTUBE_ID_RE.fullmatch(video_id):
            entries.append((video_id, title or "Source Video"))
    return tuple(entries)


@lru_cache(maxsize=64)
def _youtube_page_metadata(video_id: str) -> tuple[int | None, bool, str]:
    """Read duration, live flag and title from the public watch page."""
    try:
        page = _fetch_text(f"https://www.youtube.com/watch?v={video_id}", timeout=20.0)
    except Exception as exc:  # noqa: BLE001 - converted to a safe domain error
        raise SourceResolutionError(
            f"YouTube watch page unavailable ({type(exc).__name__})"
        ) from exc

    duration_match = re.search(r'"lengthSeconds"\s*:\s*"(\d+)"', page)
    duration = int(duration_match.group(1)) if duration_match else None
    is_live = bool(re.search(r'"isLiveContent"\s*:\s*true', page))

    title = "Source Video"
    title_match = re.search(r"<title>(.*?)</title>", page, re.DOTALL)
    if title_match:
        cleaned = html.unescape(title_match.group(1)).strip()
        cleaned = re.sub(r"\s+-\s+YouTube$", "", cleaned).strip()
        if cleaned and cleaned not in {"YouTube", "- YouTube"}:
            title = cleaned
    return duration, is_live, title


def _youtube_videos_url(source_url: str) -> str | None:
    parts = urlsplit(source_url)
    path = parts.path.rstrip("/")
    if path.endswith("/videos") or path.endswith("/streams"):
        return f"https://www.youtube.com{path}"
    if re.fullmatch(r"/(?:@[^/]+|channel/UC[A-Za-z0-9_-]{22})", path):
        return f"https://www.youtube.com{path}/videos"
    return None


def _parse_clock_duration(text: object) -> int | None:
    if not isinstance(text, str):
        return None
    value = text.strip()
    if not re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", value):
        return None
    parts = [int(part) for part in value.split(":")]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def _iter_dicts(node: object):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _iter_dicts(value)
    elif isinstance(node, list):
        for value in node:
            yield from _iter_dicts(value)


def _youtube_channel_videos(source_url: str) -> list[ResolvedSource]:
    """Parse recent long-form videos from the public channel /videos page.

    The page is reachable from CI hosts where feeds/videos.xml is frequently
    rate-limited (HTTP 503). It includes titles and duration badges, so no
    per-video watch-page request is needed.
    """
    videos_url = _youtube_videos_url(source_url)
    if not videos_url:
        return []

    try:
        page = _fetch_text(videos_url)
    except Exception as exc:  # noqa: BLE001 - converted to a safe domain error
        status = getattr(getattr(exc, "response", None), "status_code", None)
        detail = f"HTTP {status}" if status else type(exc).__name__
        raise SourceResolutionError(f"YouTube channel videos page unavailable ({detail})") from exc

    marker = "var ytInitialData = "
    start = page.find(marker)
    if start == -1:
        raise SourceResolutionError("YouTube channel page layout was not recognized")
    try:
        data, _ = json.JSONDecoder().raw_decode(page[start + len(marker) :])
    except json.JSONDecodeError as exc:
        raise SourceResolutionError("YouTube channel page data was not valid JSON") from exc

    resolved: list[ResolvedSource] = []
    seen: set[str] = set()

    for node in _iter_dicts(data):
        if "lockupViewModel" in node:
            item = node["lockupViewModel"]
            video_id = str(item.get("contentId") or "")
            if not _YOUTUBE_ID_RE.fullmatch(video_id) or video_id in seen:
                continue
            content_type = str(item.get("contentType") or "")
            if "SHORTS" in content_type or "LIVE" in content_type:
                continue
            title = (
                item.get("metadata", {})
                .get("lockupMetadataViewModel", {})
                .get("title", {})
                .get("content", "Source Video")
            )
            duration = None
            for badge in _iter_dicts(item.get("contentImage", {})):
                badge_model = badge.get("thumbnailBadgeViewModel")
                if isinstance(badge_model, dict):
                    duration = _parse_clock_duration(badge_model.get("text"))
                    if duration is not None:
                        break
            seen.add(video_id)
            resolved.append(
                ResolvedSource(
                    video_id=video_id,
                    title=str(title or "Source Video"),
                    url=f"https://www.youtube.com/watch?v={video_id}",
                    duration_seconds=duration,
                )
            )
        elif "videoRenderer" in node:
            item = node["videoRenderer"]
            video_id = str(item.get("videoId") or "")
            if not _YOUTUBE_ID_RE.fullmatch(video_id) or video_id in seen:
                continue
            if item.get("isLiveNow"):
                continue
            title_runs = item.get("title", {}).get("runs") or []
            title = "".join(str(run.get("text", "")) for run in title_runs) or item.get(
                "title", {}
            ).get("simpleText", "Source Video")
            duration = _parse_clock_duration(item.get("lengthText", {}).get("simpleText"))
            seen.add(video_id)
            resolved.append(
                ResolvedSource(
                    video_id=video_id,
                    title=str(title or "Source Video"),
                    url=f"https://www.youtube.com/watch?v={video_id}",
                    duration_seconds=duration,
                )
            )

    return resolved


def _resolve_youtube(
    source_url: str,
    *,
    min_duration_seconds: int,
    max_duration_seconds: int | None,
    limit: int,
) -> list[ResolvedSource]:
    direct_id = _youtube_video_id(source_url)
    if direct_id:
        duration, is_live, title = _youtube_page_metadata(direct_id)
        if is_live:
            raise SourceResolutionError("YouTube source is a live stream")
        if duration is not None and duration < min_duration_seconds:
            raise SourceResolutionError(
                f"YouTube source is shorter than the {min_duration_seconds}s minimum"
            )
        if max_duration_seconds is not None and duration is not None and duration > max_duration_seconds:
            raise SourceResolutionError(
                f"YouTube source is longer than the {max_duration_seconds}s maximum"
            )
        return [
            ResolvedSource(
                video_id=direct_id,
                title=title,
                url=f"https://www.youtube.com/watch?v={direct_id}",
                duration_seconds=duration,
            )
        ]

    page_entries: list[ResolvedSource] = []
    try:
        page_entries = _youtube_channel_videos(source_url)
    except SourceResolutionError as exc:
        logger.info("YouTube channel videos page unavailable (%s); trying RSS feed", exc)

    entries = page_entries
    source_label = "channel videos page"
    if not entries:
        channel_id = _youtube_channel_id(source_url)
        feed_entries = _youtube_feed_entries(channel_id, limit=max(limit * 3, 15))
        for video_id, title in feed_entries:
            try:
                duration, is_live, page_title = _youtube_page_metadata(video_id)
            except SourceResolutionError:
                duration, is_live, page_title = None, False, title
            if is_live:
                logger.info("Skipping live YouTube source %s while it is still streaming", video_id)
                continue
            entries.append(
                ResolvedSource(
                    video_id=video_id,
                    title=page_title if page_title != "Source Video" else title,
                    url=f"https://www.youtube.com/watch?v={video_id}",
                    duration_seconds=duration,
                )
            )
        source_label = "public RSS feed"

    if not entries:
        raise SourceResolutionError("YouTube channel returned no videos")

    resolved: list[ResolvedSource] = []
    for candidate in entries:
        duration = candidate.duration_seconds
        if duration is not None and duration < min_duration_seconds:
            logger.info(
                "Skipping short YouTube source %s (%ss < %ss minimum)",
                candidate.video_id,
                duration,
                min_duration_seconds,
            )
            continue
        if max_duration_seconds is not None and duration is not None and duration > max_duration_seconds:
            logger.info(
                "Skipping long YouTube source %s (%ss > %ss maximum)",
                candidate.video_id,
                duration,
                max_duration_seconds,
            )
            continue

        resolved.append(candidate)
        if len(resolved) >= limit:
            break

    if not resolved:
        raise SourceResolutionError(
            "YouTube channel has no recent video within the configured duration range"
        )
    logger.info(
        "Resolved %d YouTube source candidate(s) from the public %s",
        len(resolved),
        source_label,
    )
    return resolved


def _resolve_kick(
    source_url: str,
    *,
    min_duration_seconds: int = 0,
    max_duration_seconds: int | None = None,
) -> list[ResolvedSource]:
    """List recent Kick VODs from the public channel videos API.

    VOD URLs use the yt-dlp-supported ``kick.com/<slug>/videos/<uuid>`` form.
    """
    slug = urlsplit(source_url).path.strip("/").split("/")[0]
    if not slug:
        raise SourceResolutionError("Kick channel slug missing from source URL")
    try:
        response = requests.get(
            f"https://kick.com/api/v2/channels/{slug}/videos",
            headers={"User-Agent": _BROWSER_UA, "Accept": "application/json"},
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
    except Exception as exc:  # noqa: BLE001 - converted to a safe domain error
        raise SourceResolutionError(
            f"Kick channel metadata unavailable ({type(exc).__name__})"
        ) from exc

    items = payload if isinstance(payload, list) else payload.get("data") or []
    resolved: list[ResolvedSource] = []
    for item in items:
        if not isinstance(item, dict) or item.get("is_live"):
            continue
        video = item.get("video") or {}
        video_uuid = str(video.get("uuid") or "").strip()
        if not video_uuid:
            continue
        duration_ms = item.get("duration") or 0
        try:
            duration = int(round(int(duration_ms) / 1000))
        except (TypeError, ValueError):
            duration = None
        if duration is not None and duration < min_duration_seconds:
            continue
        if max_duration_seconds is not None and duration is not None and duration > max_duration_seconds:
            continue
        title = str(item.get("session_title") or "Kick stream")
        resolved.append(
            ResolvedSource(
                video_id=video_uuid,
                title=title,
                url=f"https://kick.com/{slug}/videos/{video_uuid}",
                duration_seconds=duration,
            )
        )
        if len(resolved) >= 10:
            break
    if not resolved:
        raise SourceResolutionError("Kick channel has no recent VOD available")
    logger.info("Resolved %d Kick VOD candidate(s) for %s", len(resolved), slug)
    return resolved


def _is_dropbox(url: str) -> bool:
    host = _host(url)
    return host == "dropbox.com" or host.endswith(".dropbox.com")


def _normalize_dropbox_url(url: str) -> str:
    """Ensure Dropbox share URLs use dl=1 so direct downloads fetch media bytes."""
    if not _is_dropbox(url):
        return url
    if "dl=0" in url:
        return re.sub(r"([?&])dl=0\b", r"\1dl=1", url)
    if "dl=" not in url:
        sep = "&" if "?" in url else "?"
        return f"{url}{sep}dl=1"
    return url


def _resolve_with_ytdlp(source_url: str, *, limit: int) -> list[ResolvedSource]:
    cmd = [
        "yt-dlp",
        "--no-warnings",
        "--playlist-end",
        str(limit),
        "--print",
        "%(id)s\t%(title)s\t%(webpage_url)s",
        source_url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    resolved: list[ResolvedSource] = []
    for line in proc.stdout.strip().splitlines():
        parts = line.split("\t", 2)
        video_id = parts[0].strip() if parts and parts[0].strip() else _stable_id(source_url)
        title = parts[1].strip() if len(parts) > 1 and parts[1].strip() else "Source Video"
        url = parts[2].strip() if len(parts) > 2 and parts[2].startswith("http") else source_url
        resolved.append(ResolvedSource(video_id=video_id, title=title, url=url))
    if not resolved:
        raise SourceResolutionError("yt-dlp returned no video entries")
    return resolved


def resolve_source_videos(
    source_url: str,
    *,
    min_duration_seconds: int = 0,
    max_duration_seconds: int | None = None,
    limit: int = 10,
) -> list[ResolvedSource]:
    """Resolve a channel/playlist/direct URL into concrete, downloadable videos.

    YouTube channels use the public RSS feed plus the watch page for duration, so
    source discovery does not depend on yt-dlp channel extraction (which is often
    blocked on datacenter IPs). Other sources fall back to yt-dlp.
    """
    if _is_youtube(source_url):
        return _resolve_youtube(
            source_url,
            min_duration_seconds=min_duration_seconds,
            max_duration_seconds=max_duration_seconds,
            limit=limit,
        )
    if _is_kick(source_url):
        return _resolve_kick(
            source_url,
            min_duration_seconds=min_duration_seconds,
            max_duration_seconds=max_duration_seconds,
        )
    if _is_dropbox(source_url):
        direct_url = _normalize_dropbox_url(source_url)
        filename = Path(urlsplit(direct_url).path).name or "Dropbox Video"
        return [
            ResolvedSource(
                video_id=_stable_id(direct_url),
                title=filename,
                url=direct_url,
                duration_seconds=None,
            )
        ]
    return _resolve_with_ytdlp(source_url, limit=limit)


def resolve_latest_video_url(source_url: str) -> tuple[str, str]:
    """Compatibility wrapper returning the newest (video_id, title) pair."""
    resolved = resolve_source_videos(source_url, limit=1)[0]
    return resolved.video_id, resolved.title


_DOWNLOAD_FORMATS = (
    "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best"
)

_cookie_file_path: str | None = None

_YT_HOST_RE = re.compile(r"(?:^|\.)(?:youtube\.com|youtu\.be)$", re.IGNORECASE)


def _cleanup_cookie_file() -> None:
    """Remove the temporary cookie file; safe to call more than once."""
    global _cookie_file_path
    if _cookie_file_path:
        try:
            os.remove(_cookie_file_path)
            logger.info("Removed temporary YouTube cookie file")
        except OSError:
            pass
    _cookie_file_path = ""


def _cookie_file() -> str | None:
    """Materialize the optional YT_COOKIES secret as a Netscape cookies file.

    YouTube applies a bot check to datacenter IPs (e.g. GitHub Actions runners),
    so downloads succeed only when a logged-in cookie export is supplied.
    The file lives only in the runner's temp directory and is never logged.
    """
    global _cookie_file_path
    if _cookie_file_path is not None:
        return _cookie_file_path or None
    cookies = os.environ.get("YT_COOKIES", "").strip()
    if not cookies:
        _cookie_file_path = ""
        return None
    handle = tempfile.NamedTemporaryFile(
        "w",
        prefix="yt_cookies_",
        suffix=".txt",
        delete=False,
        encoding="utf-8",
        dir=tempfile.gettempdir(),
    )
    try:
        handle.write(cookies if cookies.startswith("#") or "\t" in cookies else "# Netscape HTTP Cookie File\n" + cookies)
    finally:
        handle.close()
    _cookie_file_path = handle.name
    atexit.register(_cleanup_cookie_file)
    logger.info("YouTube cookies configured for yt-dlp (bot-check bypass)")
    return _cookie_file_path


def _cookie_args(url: str = "") -> list[str]:
    """Cookie arguments for yt-dlp, restricted to YouTube hosts only."""
    if url:
        host = urlsplit(url).hostname or ""
        if not _YT_HOST_RE.search(host):
            return []
    path = _cookie_file()
    return ["--cookies", path] if path else []


# Format selectors that yt-dlp resolves for muxed mp4, best quality first.
_MP4_OFFSETS = ("399", "136")
# Strict ordered fallback list for format selection when a specific offset fails.
_DOWNLOAD_FALLBACK_FORMATS = (
    "bv*+ba/b",                    # first retry: muxed video+audio
    "best[ext=mp4]/best",          # second retry: best MP4 only
    "worst[ext=mp4]/worst",        # last-resort: worst MP4 only
)
_BLOCKED_FORMAT_RE = re.compile(
    r"requested format is not available"
    r"|no video formats found"
    r"|sign in to confirm"
    r"|requires?(?: a)? po token"
)


def _pick_download_offset(fmt: str) -> str | None:
    """Choose a <=1080p mp4 (video, or muxed video+audio) selector from yt-dlp's format line."""
    if "mp4" not in fmt.lower():
        return None
    qualities = []  # (height, discovery order, selector)
    for position, token in enumerate(part.strip() for part in fmt.split(",")):
        if not token or "mp4" not in token.lower():
            continue
        heights = [int(value) for value in re.findall(r"(\d{3,4})p", token)]
        if not heights or max(heights) > 1080:
            continue
        qualities.append((max(heights), -position, token.split(" ")[0]))
    if not qualities:
        return None
    return max(qualities)[2]


def _probe_streams(url: str) -> str | None:
    """Return a usable format selector for a video, or None when no stream is downloadable."""
    try:
        proc = subprocess.run(
            [
                "yt-dlp",
                "--no-warnings",
                *_cookie_args(url),
                "--no-playlist",
                "--simulate",
                "--remote-components",
                "ejs:github",
                "--print",
                "%(format_id)s",
                url,
            ],
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as exc:
        raise SourceResolutionError("yt-dlp could not inspect source stream") from exc
    if proc.returncode != 0:
        stderr = proc.stderr or ""
        detail = stderr.strip().splitlines()
        reason = detail[-1] if detail else "exit {}".format(proc.returncode)
        if _BLOCKED_FORMAT_RE.search(stderr.lower()):
            logger.info("No downloadable stream for source %s (%s)", _host(url), reason[:160])
            # Fast-fail: if DISABLE_YT_COOKIES_ON_FORMAT_FAIL and we got a format-not-available
            # error without cookies, skip further probing and return None early
            if _DISABLE_YT_COOKIES_ON_FORMAT_FAIL and "requested format is not available" in stderr.lower() and not os.environ.get("YT_COOKIES", "").strip():
                logger.info(
                    "Source %s format unavailable without cookies and DISABLE_YT_COOKIES_ON_FORMAT_FAIL=1; "
                    "fast-failing probe",
                    _host(url),
                )
                return None
            # Try each fallback format in order when probe fails
            for fmt in _DOWNLOAD_FALLBACK_FORMATS:
                logger.info(
                    "Retrying source %s with fallback format %s (attempt %d)",
                    _host(url),
                    fmt,
                    _DOWNLOAD_FALLBACK_FORMATS.index(fmt) + 1,
                )
                # Quick simulate check for this format
                try:
                    check_proc = subprocess.run(
                        [
                            "yt-dlp",
                            "--no-warnings",
                            *_cookie_args(url),
                            "--no-playlist",
                            "--simulate",
                            "--remote-components",
                            "ejs:github",
                            "--format", fmt,
                            "--print",
                            "%(format_id)s",
                            url,
                        ],
                        capture_output=True,
                        text=True,
                    )
                    if check_proc.returncode == 0 and check_proc.stdout.strip():
                        logger.info(
                            "Source %s fallback format %s is available, using it",
                            _host(url),
                            fmt,
                        )
                        return fmt
                except Exception:
                    continue
            # No fallback worked; return None so caller handles it
            logger.info("Source %s no downloadable stream after all fallbacks", _host(url))
            return None
        # Kick VOD NOT_FOUND with circuit-breaker: skip gracefully when enabled
        if _is_kick(url) and _SKIP_BROKEN_KICK_VODS and "not_found" in stderr.lower():
            logger.info(
                "Source %s Kick VOD NOT_FOUND with circuit-breaker enabled; skipping",
                _host(url),
            )
            return None
        raise SourceResolutionError(
            "yt-dlp could not inspect source stream ({})".format(reason[:120])
        )
    reported = next(
        (line.strip() for line in proc.stdout.splitlines() if line.strip()), "default"
    )
    logger.info("Source %s default mp4 selector: %s", _host(url), reported[:80])
    # Try the default MP4 offset first
    for fmt in [_MP4_OFFSETS[0]] + list(_DOWNLOAD_FALLBACK_FORMATS):
        try:
            check_proc = subprocess.run(
                [
                    "yt-dlp",
                    "--no-warnings",
                    *_cookie_args(url),
                    "--no-playlist",
                    "--simulate",
                    "--remote-components",
                    "ejs:github",
                    "--format", fmt,
                    "--print",
                    "%(format_id)s",
                    url,
                ],
                capture_output=True,
                text=True,
            )
            if check_proc.returncode == 0 and check_proc.stdout.strip():
                logger.info(
                    "Source %s format %s is available, using it",
                    _host(url),
                    fmt,
                )
                return fmt
        except Exception:
            continue
    # Fall back to the first MP4 offset as default
    logger.info("Source %s will retry with the %s mp4 selector", _host(url), _MP4_OFFSETS[0])
    return _MP4_OFFSETS[0]


def _run_download(
    url: str,
    output_template: str,
    *,
    max_duration_seconds: int,
    max_height: int = 1080,
    offset: str | None = None,
) -> None:
    cmd = [
        "yt-dlp",
        "--no-warnings",
        *_cookie_args(url),
        "--no-playlist",
        "--match-filter",
        "duration <= {}".format(max_duration_seconds),
    ]
    # If JS runtime / EJS is missing on the runner, include --remote-components ejs:github
    cmd += ["--remote-components", "ejs:github"]
    if offset:
        cmd += ["--format-sort", "res:{}".format(max_height), "--format", offset]
    else:
        cmd += ["-f", _DOWNLOAD_FORMATS, "--merge-output-format", "mp4"]
    cmd += ["-o", output_template, url]
    # Capture output so callers can inspect the failure reason safely.
    # Guard against yt-dlp exit code 128 (command ran but produced no output),
    # which some CI runners trigger on empty/missing video streams.
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        if exc.returncode == 128:
            logger.warning(
                "yt-dlp exited with code 128 for source %s; attempting download without duration filter",
                _host(url),
            )
            # Retry without the duration filter; the stream may have been transiently unavailable
            cmd2 = [
                "yt-dlp",
                "--no-warnings",
                *_cookie_args(url),
                "--no-playlist",
                "--match-filter",
                "True",  # noqa: G Chertoff - literal true string for yt-dlp filter
                "-o", output_template, url,
            ]
            try:
                subprocess.run(cmd2, capture_output=True, text=True)
            finally:
                # Always clean up cookie temp file
                _cleanup_cookie_file()
        elif exc.returncode == 1 and _is_kick(url):
            # yt-dlp exit code 1 with Kick URLs often means platform login/anti-bot challenge
            # (e.g. "Sign in to confirm you're not a bot"). Retry without duration filter
            # and with cookie bypass, trying increasingly permissive format selectors.
            logger.warning(
                "yt-dlp exit 1 for Kick source %s; retrying without duration filter and with cookies",
                _host(url),
            )
            # Track the last error so callers can inspect the failure reason
            last_error = exc
            # Try 1: without duration filter, with remote-components, default format
            cmd2 = [
                "yt-dlp",
                "--no-warnings",
                *_cookie_args(url),
                "--no-playlist",
                "--match-filter",
                "True",
                "--remote-components",
                "ejs:github",
                "-o", output_template, url,
            ]
            try:
                subprocess.run(cmd2, capture_output=True, text=True)
            finally:
                _cleanup_cookie_file()
            # If file still not produced, try 2: with format fallbacks
            # Check if video file exists after first retry
            vid_id = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
            video_template = str(Path(tempfile.gettempdir()) / "{}.%(ext)s".format(vid_id))
            # Try with best progressive format
            cmd3 = [
                "yt-dlp",
                "--no-warnings",
                *_cookie_args(url),
                "--no-playlist",
                "--match-filter",
                "True",
                "--remote-components",
                "ejs:github",
                "-f", "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best",
                "--merge-output-format", "mp4",
                "-o", video_template, url,
            ]
            try:
                subprocess.run(cmd3, capture_output=True, text=True, check=True)
            except subprocess.CalledProcessError:
                pass
            # Try with worst as last resort
            cmd4 = [
                "yt-dlp",
                "--no-warnings",
                *_cookie_args(url),
                "--no-playlist",
                "--match-filter",
                "True",
                "--remote-components",
                "ejs:github",
                "-f", "worst[ext=mp4]/worst",
                "--merge-output-format", "mp4",
                "-o", video_template, url,
            ]
            try:
                subprocess.run(cmd4, capture_output=True, text=True, check=True)
            except subprocess.CalledProcessError:
                pass
            # Final fallback: download without format specification, letting yt-dlp pick best available
            # This handles cases where format selectors are blocked by anti-bot challenges
            # but the default format may still work
            cmd5 = [
                "yt-dlp",
                "--no-warnings",
                *_cookie_args(url),
                "--no-playlist",
                "--match-filter",
                "True",
                "--remote-components",
                "ejs:github",
                "-o", video_template, url,
            ]
            try:
                subprocess.run(cmd5, capture_output=True, text=True, check=True)
            except subprocess.CalledProcessError:
                pass
            # All retries failed for Kick VOD; re-raise the last error so caller can handle it
            raise last_error
        else:
            raise


def download_source(
    source_url: str,
    work_dir: Path,
    *,
    max_duration_seconds: int = 7200,
    resolved: ResolvedSource | None = None,
) -> DownloadedSource:
    """Download video (<=1080p mp4) and extract 16kHz mono mp3 audio for transcription.

    Some hosts restrict a video's stream URLs while still serving its metadata, so a
    successful metadata probe that yields no stream falls back to downloading a
    progressive (muxed) mp4 at up to 1080p.
    """
    if resolved is None:
        resolved = resolve_source_videos(source_url, limit=1)[0]

    work_dir.mkdir(parents=True, exist_ok=True)
    vid_id = resolved.video_id
    title = resolved.title

    video_template = str(work_dir / "{}.%(ext)s".format(vid_id))
    logger.info("Downloading source %s (%s) from %s", vid_id, title, _host(resolved.url))

    # --- Probe and resolve format offset ---
    offset = _probe_streams(resolved.url)

    # --- Download with retry + strict ordered fallback ---
    max_retries = 2
    retry_count = 0
    last_error: Exception | None = None

    while retry_count <= max_retries:
        try:
            _run_download(
                resolved.url,
                video_template,
                max_duration_seconds=max_duration_seconds,
                offset=offset,
            )
            break
        except subprocess.CalledProcessError as exc:
            last_error = exc
            stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else str(exc.stderr or "")
            retry_count += 1
            if retry_count > max_retries:
                break
            # Circuit-breaker: consecutive Kick VOD NOT_FOUND errors
            if _is_kick(resolved.url) and "kick:vod" in str(resolved.url).lower():
                stderr_lower = stderr.lower()
                if "not_found" in stderr_lower:
                    if _SKIP_BROKEN_KICK_VODS:
                        raise SourceResolutionError(
                            "Kick VOD not found (source unavailable), circuit-breaker aborting pipeline"
                        )
                    else:
                        logger.warning(
                            "Kick VOD NOT_FOUND (attempt %d/%d); continuing to next candidate",
                            retry_count,
                            max_retries,
                        )
                        # Reset offset and continue to next candidate
                        offset = None
                        continue
            # Retry logic: if we had a format offset and got "not available", try next fallback
            if offset and "requested format is not available" in stderr.lower():
                logger.info(
                    "Host %s rejected the %s mp4 selector (attempt %d); cycling to next fallback",
                    _host(resolved.url),
                    offset,
                    retry_count,
                )
                # Pick the next fallback format in the strict ordered list
                current_idx = next((i for i, f in enumerate(_DOWNLOAD_FALLBACK_FORMATS) if f == offset), -1)
                if current_idx >= 0 and current_idx + 1 < len(_DOWNLOAD_FALLBACK_FORMATS):
                    offset = _DOWNLOAD_FALLBACK_FORMATS[current_idx + 1]
                    continue
                else:
                    offset = None
                    continue
            # If no offset was available or all fallbacks exhausted, try without offset next iteration
            offset = None
            continue

    if retry_count > max_retries:
        logger.warning(
            "Host %s failed download after %d retries; attempting format fallbacks exhausted",
            _host(resolved.url),
            max_retries,
        )
        # Final fallback: download without any format offset, relying on _DOWNLOAD_FORMATS
        _run_download(
            resolved.url,
            video_template,
            max_duration_seconds=max_duration_seconds,
            offset=None,
        )

    # --- Post-retry Kick VOD NOT_FOUND handling ---
    # Check for Kick VOD NOT_FOUND before checking video file existence,
    # so the circuit-breaker can gracefully skip the source even when
    # yt-dlp exits with code 1 (anti-bot challenge) and produces no output file.
    if _is_kick(resolved.url) and last_error and last_error.stderr:
        stderr_last = last_error.stderr.decode(errors="replace") if isinstance(last_error.stderr, bytes) else str(last_error.stderr or "")
        if "NOT_FOUND" in stderr_last.upper():
            if _SKIP_BROKEN_KICK_VODS:
                logger.info(
                    "Kick VOD NOT_FOUND after all retries on %s; circuit-breaker skipping source",
                    _host(resolved.url),
                )
                # Skip to next candidate by raising SourceResolutionError
                # which the caller (main.py) will catch and move to next source
                raise SourceResolutionError(
                    "Kick VOD not found (source unavailable), circuit-breaker skipping"
                )
            else:
                logger.warning(
                    "Kick VOD returned NOT_FOUND after all retries on %s; continuing to next candidate",
                    _host(resolved.url),
                )

    candidates = [work_dir / "{}.mp4".format(vid_id)] + sorted(work_dir.glob("{}.mp4".format(vid_id)))
    video_path = next((path for path in candidates if path.exists()), None)
    if video_path is None:
        matches = list(work_dir.glob("{}.*".format(vid_id)))
        if not matches:
            raise FileNotFoundError("yt-dlp did not produce a video file for source {}".format(vid_id))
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
        url=resolved.url,
        title=title,
        video_path=video_path,
        audio_path=audio_path,
    )
