# Clip workspace

This workspace is prepared with two local clipping workflows:

- `skills/stream-clips/` — find moments in streams/VODs and produce vertical social clips.
- `skills/ai-video-editor/` — edit a single talking-head video, with optional graphics and captions.

## Setup status

- Python 3.12.10: available
- Node.js 24.19.0: available
- FFmpeg/ffprobe: **missing** (required by both workflows)
- AI video editor Python dependencies: Playwright and Pillow are missing
- Stream Clips: run `python "D:\clip\skills\stream-clips\scripts\setup_env.py"` after installing FFmpeg; the setup creates its private environment, installs dependencies and models.

Once FFmpeg is installed, check the video-editor dependencies with:

```powershell
python "D:\clip\skills\ai-video-editor\scripts\setup.py"
```

The setup commands install packages/download models. No system-wide installation was performed while preparing this workspace.
