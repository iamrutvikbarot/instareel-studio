from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import yt_dlp.version
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from downloader import (
    ReelExtractionError,
    ReelValidationError,
    create_zip_bundle,
    delete_all_downloaded_files,
    download_reel,
    extract_reel_info,
    is_ffmpeg_available,
    list_downloaded_files,
    resolve_safe_file,
    validate_thumbnail_url,
)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="InstaReel Studio", version="1.0.0")


class ReelRequest(BaseModel):
    url: str = Field(..., min_length=5, max_length=2048)
    cookies_text: str | None = Field(default=None, max_length=200_000)
    proxy_url: str | None = Field(default=None, max_length=512)


class DownloadRequest(ReelRequest):
    quality_id: str = Field(default="best", max_length=32)


class BundleRequest(BaseModel):
    filenames: list[str] | None = Field(default=None, max_length=100)


@app.get("/api/health")
async def health() -> dict[str, object]:
    """Return runtime capability status for yt-dlp and ffmpeg."""
    return {
        "status": "ok",
        "yt_dlp_version": yt_dlp.version.__version__,
        "ffmpeg_available": is_ffmpeg_available(),
    }


@app.post("/api/debug-audio")
async def debug_audio(payload: ReelRequest) -> dict[str, object]:
    """Temporary diagnostic to inspect raw Instagram audio streams."""
    import json
    import subprocess
    import yt_dlp

    def _inspect() -> dict[str, object]:
        out: dict[str, object] = {}
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True}) as ydl:
            info = ydl.extract_info(payload.url, download=False)
            formats = info.get("formats") or []
            out["formats"] = [
                {"id": f.get("format_id"), "vcodec": f.get("vcodec"), "acodec": f.get("acodec"), "url_host": (f.get("url") or "").split("/")[2] if f.get("url") else None}
                for f in formats
            ]
            # Probe format '0' (video_versions[0]) with ffprobe directly
            f0 = next((f for f in formats if f.get("format_id") == "0"), None)
            if f0 and f0.get("url"):
                try:
                    probe = subprocess.check_output(
                        ["ffprobe", "-v", "error", "-show_entries", "stream=index,codec_type,codec_name", "-of", "json", f0["url"]],
                        text=True,
                        timeout=15,
                    )
                    out["f0_ffprobe"] = json.loads(probe)
                except Exception as exc:
                    out["f0_ffprobe_err"] = str(exc)

            # Check Instagram GraphQL shortcode query & ?__a=1&__d=dis via yt-dlp's InstagramIE session
            ie = ydl.get_info_extractor("Instagram")
            shortcode = info.get("id")
            if shortcode:
                try:
                    a1 = ie._download_json(
                        f"https://www.instagram.com/reel/{shortcode}/?__a=1&__d=dis",
                        shortcode, fatal=False, impersonate=True, headers=ie._api_headers
                    )
                    out["a1_keys"] = list(a1.keys()) if isinstance(a1, dict) else str(type(a1))
                    if isinstance(a1, dict):
                        items = a1.get("items") or []
                        if items and isinstance(items[0], dict):
                            out["a1_has_audio"] = items[0].get("has_audio")
                            out["a1_clips"] = items[0].get("clips_metadata")
                except Exception as exc:
                    out["a1_err"] = str(exc)
        return out

    return await asyncio.to_thread(_inspect)


@app.post("/api/info")
async def get_reel_info(payload: ReelRequest) -> dict[str, object]:
    """Extract metadata and available quality options for an Instagram Reel."""
    try:
        return await asyncio.to_thread(
            extract_reel_info, payload.url, payload.cookies_text, payload.proxy_url
        )
    except ReelValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ReelExtractionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.post("/api/download")
async def download_reel_endpoint(payload: DownloadRequest) -> dict[str, object]:
    """Download the requested Instagram Reel and return saved file details."""
    try:
        return await asyncio.to_thread(
            download_reel,
            payload.url,
            payload.quality_id,
            payload.cookies_text,
            payload.proxy_url,
        )
    except ReelValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ReelExtractionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.get("/api/thumbnail")
async def proxy_thumbnail(url: str = Query(..., min_length=10, max_length=2048)) -> Response:
    """Safely proxy Instagram CDN thumbnails so Cross-Origin-Resource-Policy does not block previews."""
    try:
        safe_url = validate_thumbnail_url(url)
    except ReelValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
            resp = await client.get(safe_url)
            if resp.status_code != 200:
                raise HTTPException(status_code=502, detail="Failed to load thumbnail.")
            content_type = resp.headers.get("content-type", "image/jpeg")
            if not content_type.startswith("image/"):
                raise HTTPException(status_code=400, detail="Remote URL did not return an image.")
            return Response(
                content=resp.content,
                media_type=content_type,
                headers={"Cache-Control": "public, max-age=3600"},
            )
    except HTTPException:
        raise
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Could not fetch thumbnail.") from exc


@app.get("/api/files")
async def list_files() -> dict[str, object]:
    """List downloaded reels stored in the local downloads folder."""
    return {"files": await asyncio.to_thread(list_downloaded_files)}


@app.get("/api/files/{filename}")
async def get_file(filename: str, inline: bool = Query(default=False)) -> FileResponse:
    """Serve a downloaded reel either inline for preview or as a download attachment."""
    try:
        target = resolve_safe_file(filename)
    except ReelValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    disposition = "inline" if inline else "attachment"
    return FileResponse(
        path=target,
        filename=target.name,
        content_disposition_type=disposition,
    )


@app.delete("/api/files")
async def delete_all_files() -> dict[str, int]:
    """Delete all downloaded reels from the local downloads folder."""
    deleted_count = await asyncio.to_thread(delete_all_downloaded_files)
    return {"deleted_count": deleted_count}


@app.get("/api/bundle-zip")
async def bundle_all_zip() -> FileResponse:
    """Download all files currently in downloads/ as a single ZIP archive."""
    try:
        zip_path = await asyncio.to_thread(create_zip_bundle, None)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return FileResponse(
        path=zip_path,
        filename="instareels_bundle.zip",
        media_type="application/zip",
        content_disposition_type="attachment",
        background=BackgroundTask(zip_path.unlink, missing_ok=True),
    )


@app.post("/api/bundle-zip")
async def bundle_selected_zip(payload: BundleRequest) -> FileResponse:
    """Download selected (or all) files in downloads/ as a single ZIP archive."""
    try:
        zip_path = await asyncio.to_thread(create_zip_bundle, payload.filenames)
    except ReelValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return FileResponse(
        path=zip_path,
        filename="instareels_bundle.zip",
        media_type="application/zip",
        content_disposition_type="attachment",
        background=BackgroundTask(zip_path.unlink, missing_ok=True),
    )


@app.delete("/api/files/{filename}")
async def delete_file(filename: str) -> dict[str, str]:
    """Delete a downloaded reel from the local downloads folder."""
    try:
        target = resolve_safe_file(filename)
    except ReelValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    target.unlink(missing_ok=True)
    return {"deleted": target.name}


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/manifest.webmanifest")
async def manifest() -> FileResponse:
    """Serve the PWA web app manifest."""
    return FileResponse(
        STATIC_DIR / "manifest.webmanifest",
        media_type="application/manifest+json",
    )


@app.get("/sw.js")
async def service_worker() -> FileResponse:
    """Serve the PWA service worker at root scope."""
    return FileResponse(
        STATIC_DIR / "sw.js",
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/"},
    )


@app.get("/")
async def index() -> FileResponse:
    """Serve the web application entry page."""
    return FileResponse(STATIC_DIR / "index.html")
