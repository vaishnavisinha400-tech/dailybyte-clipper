# DailyByte Clipper - Cloud Clipping Automation

## Overview
Automated pipeline that discovers Content Rewards campaigns matching @thedailybyte__'s niche (Tech/AI/Business), downloads source videos, uses AI to select viral clips, renders vertical Reels with subtitles, and publishes to Instagram.

## Architecture

### Pipeline Stages
1. **Campaign Discovery** (`content_rewards.py`) - Fetches active campaigns from Content Rewards API
2. **Source Resolution** (`downloader.py`) - Uses yt-dlp to find latest video from campaign source URLs
3. **Transcription** (`ai_analyzer.py`) - Groq Whisper API for word-level timestamps
4. **Clip Selection** (`ai_analyzer.py`) - Gemini/Groq LLM picks viral 30-60s segment
5. **Video Rendering** (`video_editor.py`) - FFmpeg with ASS subtitles, hook title, watermark
6. **Temporary Hosting** (`storage_github.py`) - Uploads MP4 to GitHub Release for Instagram fetch
7. **Instagram Publishing** (`instagram_publisher.py`) - Graph API Reel upload
8. **Campaign Submission** (`content_rewards.py`) - Submits Reel URL to Content Rewards
9. **State Tracking** (`state.py`) - JSON file tracks processed videos, daily limits

### Key Files
```
D:\clip/
├── .github/workflows/clip_and_post.yml   # GitHub Actions workflow
├── cloud_clipper/
│   ├── main.py                    # Pipeline orchestrator
│   ├── config.py                  # Configuration (env vars)
│   ├── content_rewards.py         # Content Rewards API client
│   ├── downloader.py              # yt-dlp video download
│   ├── ai_analyzer.py             # Groq/Gemini AI analysis
│   ├── video_editor.py            # FFmpeg rendering
│   ├── storage_github.py          # GitHub Release hosting
│   ├── instagram_publisher.py     # Instagram Graph API
│   ├── state.py                   # Pipeline state persistence
│   └── notifier.py                # Discord webhook notifications
├── requirements-cloud.txt          # Python dependencies
├── tests/test_pipeline.py          # Unit tests
├── data/state.json                 # Runtime state (gitignored)
└── skills/                         # Unrelated AI video editing skills
```

## Required Secrets (GitHub Actions)

| Secret | Description | Required |
|--------|-------------|----------|
| `CONTENT_REWARDS_COOKIE` | Session cookie from contentrewards.com login | Yes |
| `CONTENT_REWARDS_BEARER` | Optional Bearer token alternative | No |
| `CONTENT_REWARDS_CAMPAIGNS_ENDPOINT` | Custom API endpoint (e.g., `https://contentrewards.com/api/v2/campaigns?status=active`) | No* |
| `GROQ_API_KEY` | Groq API key for Whisper transcription | Yes |
| `GEMINI_API_KEY` | Google Gemini API key for clip selection | Yes |
| `GITHUB_TOKEN` | Auto-provided by Actions (repo must be public) | Yes |
| `IG_USER_ID` | Instagram Business Account ID (numeric) | Yes |
| `IG_ACCESS_TOKEN` | Meta Long-Lived User Token (not App token) | Yes |
| `DISCORD_WEBHOOK_URL` | Discord webhook for notifications | No |

*Required if default endpoints return 404

## Configuration (Environment Variables)

```bash
# Niche & Cadence
NICHE_KEYWORDS="tech,ai,artificial intelligence,software,coding,startup,saas,developer,llm,gpt,crypto,finance,business,podcast"
MAX_POSTS_PER_DAY=2
MIN_CLIP_SECONDS=30
MAX_CLIP_SECONDS=60
MAX_SOURCE_DURATION_SECONDS=7200

# Paths
STATE_PATH=data/state.json
WORK_DIR=/tmp/cloud_clipper

# Content Rewards
CONTENT_REWARDS_BASE_URL=https://contentrewards.com
CONTENT_REWARDS_COOKIE=<secret>
CONTENT_REWARDS_BEARER=<secret>
CONTENT_REWARDS_CAMPAIGNS_ENDPOINT=<secret>

# AI APIs
GROQ_API_KEY=<secret>
GEMINI_API_KEY=<secret>

# GitHub (auto in Actions)
GITHUB_REPOSITORY=owner/repo
GITHUB_TOKEN=<secret>

# Instagram
IG_USER_ID=<secret>
IG_ACCESS_TOKEN=<secret>
IG_GRAPH_VERSION=v21.0

# Notifications
DISCORD_WEBHOOK_URL=<secret>

# Execution
DRY_RUN=false
```

## Workflow Schedule
- **Twice daily**: 12:30 UTC (18:00 IST) and 16:30 UTC (22:00 IST) — matches `.github/workflows/clip_and_post.yml` cron `30 12,16 * * *` (corrected 2026-12-28)
- **Manual trigger**: `workflow_dispatch` with `dry_run` option

## Common Issues & Fixes

### Content Rewards API 404
The default endpoints (`/api/campaigns`, `/api/v1/campaigns`) may return 404 if Content Rewards changes their API.
**Fix**: Set `CONTENT_REWARDS_CAMPAIGNS_ENDPOINT` secret with correct URL from browser DevTools Network tab.

### Expired Cookie
Cookie expires ~30 days. Error: `SessionExpiredError` or HTML response.
**Fix**: Log into contentrewards.com, copy cookie, update `CONTENT_REWARDS_COOKIE` secret.

### Invalid Instagram Token
Must be **Long-Lived User Token** (60-day), not App token.
**Fix**: Use Meta Graph API Explorer → Generate User Token → Debug → Extend → Save as `IG_ACCESS_TOKEN`.

### Private Repository
GitHub Release hosting requires public repo for anonymous MP4 access.
**Fix**: Make repo public or use alternative hosting.

## Local Development

```bash
# Install dependencies
pip install -r requirements-cloud.txt

# Install FFmpeg (Windows: choco install ffmpeg, Mac: brew install ffmpeg)
# Ubuntu: sudo apt-get install ffmpeg fonts-dejavu-core

# Run dry-run locally
export CONTENT_REWARDS_COOKIE="your_cookie"
export GROQ_API_KEY="your_key"
export GEMINI_API_KEY="your_key"
python -m cloud_clipper.main --dry-run
```

## Testing
```bash
python -m pytest tests/test_pipeline.py -v
```

## Recent Changes (2026-12-16)
- Fixed Content Rewards API 404 handling with detailed error messages
- Added `CONTENT_REWARDS_CAMPAIGNS_ENDPOINT` for custom API paths
- Improved error diagnostics showing all attempted URLs