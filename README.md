# InstaReel Studio

A local web application built with **FastAPI**, **yt-dlp**, and **FFmpeg** to inspect and download Instagram Reels (MP4 video or MP3 audio) by URL.

## Features

- Validate and normalize Instagram `/reel/`, `/reels/`, `/p/`, and `/tv/` URLs
- Inspect Reel metadata (thumbnail, creator, caption, duration, resolution, available formats)
- Download in Best MP4 quality, resolution-capped MP4, or Audio-Only MP3
- Optional Netscape `cookies.txt` input for private or login-gated Reels
- Local library in `downloads/` with inline video/audio preview, device download, and delete controls

## Quick Start (Windows PowerShell)

```powershell
.\run.ps1
```

Then open http://127.0.0.1:8000 in your browser.

Or start manually:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
