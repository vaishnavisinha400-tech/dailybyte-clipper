---
name: campaign-dashboard
description: Drag-and-drop PDF/DOCX campaign metadata parser and kill-switch for the @thedailybyte__ clip pipeline
---

# Campaign Dashboard

Turns campaign briefs (PDF or DOCX) into campaign config JSON/YAML and enforces a lifecycle kill-switch so dead/capped campaigns stop generating clips immediately.

## 0. Setup (first time only)

No system-wide installs required. This skill runs entirely within the Python environment.

```
python -m campaign_dashboard --help
```

## 1. Drag-and-drop PDF/DOCX Parser

Accepts a single file path argument. Extracts the following metadata and writes `campaign-config.json` (or `.yaml` if PyYAML available):

| Field | Source |
|---|---|
| `name` | Campaign title / name |
| `id` | Campaign UUID or identifier |
| `rpm` | Rate per 1,000 views (USD) |
| `rules` | Campaign rules / constraints (hashtags, dos/don'ts) |
| `source_urls` | Source video URLs or channel references |
| `required_hashtags` | Mandatory hashtags |
| `status` | One of: `active`, `paused`, `removed` |

### CLI Usage

```
python -m campaign_dashboard "path/to/campaign.pdf"
python -m campaign_dashboard "path/to/campaign.docx"
```

### Output: `campaign-config.json`

```json
{
  "name": "TJR $100,000 Clipping Campaign",
  "id": "a2730f07-3202-4e24-8b92-9d7a34e29383",
  "rpm_usd": 0.50,
  "required_hashtags": ["#TJR", "#TJRClips"],
  "source_urls": ["https://www.youtube.com/@TJRTrades"],
  "status": "active",
  "watermark_url": null,
  "platforms": ["Instagram Reels"]
}
```

## 2. Kill-Switch Logic

The `status` field controls pipeline behavior:

| Status | Pipeline Action |
|---|---|
| `active` | Process normally — discover sources, transcribe, render, publish, submit |
| `paused` | Skip campaign discovery entirely; log "Campaign paused by user" and return 0 |
| `removed` | Delete any saved state entries for this campaign; log "Campaign removed; clearing state" and return 1 (exit early, no post) |

The kill-switch is enforced in `run_pipeline()` after campaign discovery but before source resolution.

## 3. YAML Output

If PyYAML is installed, `--format yaml` produces `campaign-config.yaml` instead of JSON.

## 4. Configuration

Campaign config files are placed alongside the pipeline's existing `config.py` settings. The pipeline reads `CONFIG_CAMPAIGN_CONFIG` env var (path to JSON/YAML) to override the pinned target campaign.

## 5. Development

Run the module's self-check:

```
python -m campaign_dashboard --check