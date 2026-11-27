from __future__ import annotations

import ipaddress
import os
import re
import shutil
import socket
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import truststore
import yt_dlp
from yt_dlp.utils import DownloadError

# Use Windows/OS native certificate store instead of only bundled certifi
truststore.inject_into_ssl()

BASE_DIR = Path(__file__).resolve().parent
DOWNLOADS_DIR = BASE_DIR / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_INSTAGRAM_HOSTS = {
    "instagram.com",
    "www.instagram.com",
    "m.instagram.com",
    "instagr.am",
    "www.instagr.am",
}
ALLOWED_PROXY_SCHEMES = {"http", "https", "socks4", "socks5", "socks5h"}

MEDIA_PATH_RE = re.compile(
    r"^/(?:[A-Za-z0-9._-]+/)?(?P<kind>reel|reels|p|tv)/(?P<shortcode>[A-Za-z0-9_-]+)/?",
    re.IGNORECASE,
)

SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9._+-]+$")
ALLOWED_MEDIA_EXTS = {".mp4", ".webm", ".mkv", ".mov", ".mp3", ".m4a"}
ALLOWED_THUMBNAIL_SUFFIXES = (".cdninstagram.com", ".fbcdn.net", ".instagram.com")


class ReelValidationError(ValueError):
    """Raised when the supplied Instagram URL or filename is invalid."""


class ReelExtractionError(RuntimeError):
    """Raised when yt-dlp fails to inspect or download the reel."""

    def __init__(self, message: str, status_code: int = 502, detail: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.detail = detail or message


def validate_instagram_url(raw_url: str) -> str:
    """Validate and normalize an Instagram Reel/Post/TV URL."""
    if not raw_url or not isinstance(raw_url, str):
        raise ReelValidationError("Please provide an Instagram Reel URL.")

    candidate = raw_url.strip()
    if not candidate.startswith(("http://", "https://")):
        candidate = f"https://{candidate}"

    parsed = urlparse(candidate)
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_INSTAGRAM_HOSTS:
        raise ReelValidationError(
            "Only Instagram URLs (instagram.com or instagr.am) are supported."
        )

    match = MEDIA_PATH_RE.match(parsed.path or "")
    if not match:
        raise ReelValidationError(
            "URL must point to an Instagram Reel or post (e.g. https://www.instagram.com/reel/<id>/)."
        )

    kind = match.group("kind").lower()
    if kind == "reels":
        kind = "reel"
    shortcode = match.group("shortcode")
    canonical_host = "www.instagram.com" if "instagram.com" in host else host
    return f"https://{canonical_host}/{kind}/{shortcode}/"


def validate_thumbnail_url(raw_url: str) -> str:
    """Validate a remote thumbnail URL to prevent SSRF on the image proxy."""
    parsed = urlparse((raw_url or "").strip())
    if parsed.scheme != "https":
        raise ReelValidationError("Thumbnail URL must use HTTPS.")
    host = (parsed.hostname or "").lower()
    if not host or not any(
        host == suffix.lstrip(".") or host.endswith(suffix)
        for suffix in ALLOWED_THUMBNAIL_SUFFIXES
    ):
        raise ReelValidationError("Thumbnail host is not an allowed Instagram CDN domain.")

    # Ensure resolved IPs are public (defense against DNS rebinding / internal targets)
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                raise ReelValidationError("Thumbnail host resolved to a non-public IP.")
    except socket.gaierror as exc:
        raise ReelValidationError("Could not resolve thumbnail host.") from exc

    return parsed.geturl()


def resolve_safe_file(filename: str) -> Path:
    """Resolve a downloaded file path inside DOWNLOADS_DIR safely."""
    if (
        not filename
        or filename in {".", ".."}
        or ".." in filename
        or not SAFE_FILENAME_RE.match(filename)
    ):
        raise ReelValidationError("Invalid filename.")
    target = (DOWNLOADS_DIR / filename).resolve()
    downloads_root = DOWNLOADS_DIR.resolve()
    if target.parent != downloads_root or not target.is_file():
        raise FileNotFoundError(f"File '{filename}' not found.")
    return target


def is_ffmpeg_available() -> bool:
    """Check whether ffmpeg is available on PATH."""
    return shutil.which("ffmpeg") is not None


def _classify_error(exc: Exception) -> ReelExtractionError:
    raw = str(exc)
    lower = raw.lower()

    if "certificate" in lower or "ssl" in lower:
        return ReelExtractionError(
            "SSL/TLS certificate verification failed when connecting to Instagram. "
            "Your network or firewall may be intercepting HTTPS traffic.",
            status_code=502,
            detail=raw,
        )
    if "403" in lower or "forbidden" in lower:
        return ReelExtractionError(
            "Instagram request was blocked (HTTP 403 Forbidden). This can happen if your "
            "network firewall blocks Instagram or if Instagram requires cookies/login.",
            status_code=403,
            detail=raw,
        )
    if "login" in lower or "cookies" in lower or "checkpoint" in lower or "private" in lower:
        return ReelExtractionError(
            "Instagram requires authentication for this Reel (private, age-restricted, or rate-limited). "
            "Try providing a Netscape-format cookies.txt in Advanced Options.",
            status_code=401,
            detail=raw,
        )
    if "404" in lower or "not found" in lower or "unavailable" in lower:
        return ReelExtractionError(
            "This Reel is unavailable, deleted, or the URL is incorrect.",
            status_code=404,
            detail=raw,
        )
    return ReelExtractionError(
        "Failed to fetch Reel from Instagram.",
        status_code=502,
        detail=raw,
    )


def _write_temp_cookies(cookies_text: str | None) -> Path | None:
    if not cookies_text or not cookies_text.strip():
        return None
    fd, temp_path = tempfile.mkstemp(prefix="ig_cookies_", suffix=".txt")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(cookies_text.strip() + "\n")
    return Path(temp_path)


def validate_proxy_url(raw_proxy: str | None) -> str | None:
    """Validate an optional user-supplied proxy URL."""
    if not raw_proxy or not raw_proxy.strip():
        return None
    parsed = urlparse(raw_proxy.strip())
    if parsed.scheme.lower() not in ALLOWED_PROXY_SCHEMES or not parsed.hostname:
        raise ReelValidationError(
            "Proxy URL must use http://, https://, socks4://, or socks5:// with a valid host."
        )
    return parsed.geturl()


def _build_base_opts(
    cookies_path: Path | None = None,
    proxy_url: str | None = None,
) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "restrictfilenames": True,
        "windowsfilenames": True,
        "socket_timeout": 20,
    }
    if cookies_path is not None:
        opts["cookiefile"] = str(cookies_path)
    if proxy_url:
        opts["proxy"] = proxy_url
    return opts


def _extract_clips_audio_from_product(product_media: dict[str, Any]) -> dict[str, Any] | None:
    """Extract separate licensed-music or original-sound URL from Instagram clips_metadata."""
    clips = product_media.get("clips_metadata") or {}
    if not isinstance(clips, dict):
        return None

    music_info = clips.get("music_info") or {}
    asset = music_info.get("music_asset_info") or {}
    consumption = music_info.get("music_consumption_info") or {}
    audio_url = (
        asset.get("progressive_download_url")
        or asset.get("fast_start_progressive_download_url")
    )
    if audio_url:
        return {
            "url": audio_url,
            "start_ms": int(consumption.get("audio_asset_start_time_in_ms") or 0),
            "duration_ms": int(consumption.get("overlap_duration_in_ms") or 0),
            "title": asset.get("title"),
            "artist": asset.get("display_artist"),
            "source": "music_info",
        }

    orig = clips.get("original_sound_info") or {}
    orig_url = orig.get("progressive_download_url")
    if orig_url:
        consumption = orig.get("consumption_info") or {}
        return {
            "url": orig_url,
            "start_ms": int(consumption.get("audio_asset_start_time_in_ms") or 0),
            "duration_ms": int(consumption.get("overlap_duration_in_ms") or 0),
            "title": orig.get("original_audio_title"),
            "artist": None,
            "source": "original_sound_info",
        }

    return None


def _attach_instagram_audio_hook(ydl: yt_dlp.YoutubeDL) -> dict[str, Any]:
    """Wrap yt-dlp InstagramIE._extract_product_media to capture clips_metadata audio."""
    captured: dict[str, Any] = {}
    try:
        ie = ydl.get_info_extractor("Instagram")
    except Exception:
        return captured

    orig_extract = getattr(ie, "_extract_product_media", None)
    if not callable(orig_extract):
        return captured

    def wrapped(product_media: dict[str, Any]) -> dict[str, Any]:
        result = orig_extract(product_media)
        if isinstance(product_media, dict):
            captured["has_audio"] = product_media.get("has_audio")
            captured["clips_metadata"] = product_media.get("clips_metadata")
            captured["clips_audio"] = _extract_clips_audio_from_product(product_media)
            dash = product_media.get("video_dash_manifest") or ""
            captured["dash_adaptations"] = re.findall(r"<AdaptationSet[^>]+>", dash)
            shortcode = product_media.get("code") or result.get("id")
            if product_media.get("has_audio") is False and shortcode:
                try:
                    embed_html = ie._download_webpage(
                        f"https://www.instagram.com/p/{shortcode}/embed/captioned/",
                        shortcode,
                        note="Checking embed page",
                        fatal=False,
                        impersonate=True,
                    ) or ""
                    captured["embed_len"] = len(embed_html)
                    captured["embed_has_audio_true"] = '"has_audio":true' in embed_html or '\\"has_audio\\":true' in embed_html
                    captured["embed_audio_dash"] = 'contentType="audio"' in embed_html or 'contentType=\\"audio\\"' in embed_html
                    captured["embed_prog_audio"] = re.findall(r'progressive_download_url[^"\']+["\']([^"\']+)', embed_html)[:3]
                except Exception as exc:
                    captured["embed_err"] = str(exc)
                try:
                    page_html = ie._download_webpage(
                        f"https://www.instagram.com/reel/{shortcode}/",
                        shortcode,
                        note="Checking reel webpage",
                        fatal=False,
                        impersonate=True,
                    ) or ""
                    captured["page_len"] = len(page_html)
                    captured["page_has_audio_true"] = '"has_audio":true' in page_html
                    captured["page_audio_dash"] = 'contentType="audio"' in page_html or 'contentType=\\"audio\\"' in page_html
                    captured["page_prog_audio"] = re.findall(r'progressive_download_url":"([^"]+)"', page_html)[:3]
                except Exception as exc:
                    captured["page_err"] = str(exc)
        return result

    ie._extract_product_media = wrapped  # type: ignore[method-assign]
    return captured


def _summarize_formats(info: dict[str, Any]) -> list[dict[str, Any]]:
    """Build clean user-selectable quality options from yt-dlp format metadata."""
    options: list[dict[str, Any]] = [
        {
            "id": "best",
            "label": "Best Quality (MP4)",
            "description": "Highest available video + audio merged to MP4",
            "mode": "video",
        }
    ]

    seen_heights: set[int] = set()
    for fmt in info.get("formats") or []:
        vcodec = fmt.get("vcodec") or "none"
        height = fmt.get("height")
        if vcodec == "none" or not isinstance(height, int) or height <= 0:
            continue
        if height in seen_heights:
            continue
        seen_heights.add(height)

    for height in sorted(seen_heights, reverse=True):
        options.append(
            {
                "id": f"max_{height}",
                "label": f"{height}p (MP4)",
                "description": f"Best video up to {height}p merged with audio",
                "mode": "video",
                "height": height,
            }
        )

    options.append(
        {
            "id": "audio_mp3",
            "label": "Audio Only (MP3)",
            "description": "Extract soundtrack as MP3 via FFmpeg",
            "mode": "audio",
        }
    )
    return options


def extract_reel_info(
    raw_url: str,
    cookies_text: str | None = None,
    proxy_url: str | None = None,
) -> dict[str, Any]:
    """Fetch metadata and available formats for an Instagram Reel without downloading."""
    canonical_url = validate_instagram_url(raw_url)
    validated_proxy = validate_proxy_url(proxy_url)
    cookies_path = _write_temp_cookies(cookies_text)
    try:
        opts = _build_base_opts(cookies_path, validated_proxy)
        with yt_dlp.YoutubeDL(opts) as ydl:
            captured = _attach_instagram_audio_hook(ydl)
            info = ydl.extract_info(canonical_url, download=False)
            if not info:
                raise ReelExtractionError("No media metadata returned for this URL.", status_code=404)
            # Handle carousel/playlist entries by picking the first playable item if needed
            if "entries" in info and info["entries"]:
                info = next((e for e in info["entries"] if e), info)

        return {
            "id": info.get("id"),
            "title": info.get("title") or f"Instagram Reel {info.get('id', '')}".strip(),
            "description": info.get("description") or "",
            "uploader": info.get("uploader") or info.get("channel") or "Instagram Creator",
            "uploader_id": info.get("uploader_id") or "",
            "duration": info.get("duration"),
            "width": info.get("width"),
            "height": info.get("height"),
            "thumbnail": info.get("thumbnail"),
            "webpage_url": info.get("webpage_url") or canonical_url,
            "view_count": info.get("view_count"),
            "like_count": info.get("like_count"),
            "formats": _summarize_formats(info),
            "raw_formats": [
                {
                    "format_id": f.get("format_id"),
                    "ext": f.get("ext"),
                    "vcodec": f.get("vcodec"),
                    "acodec": f.get("acodec"),
                    "width": f.get("width"),
                    "height": f.get("height"),
                }
                for f in (info.get("formats") or [])
            ],
            "clips_debug": captured,
        }
    except ReelValidationError:
        raise
    except DownloadError as exc:
        raise _classify_error(exc) from exc
    except Exception as exc:
        raise _classify_error(exc) from exc
    finally:
        if cookies_path and cookies_path.exists():
            cookies_path.unlink(missing_ok=True)


def _select_format_string(quality_id: str, has_ffmpeg: bool) -> tuple[str, dict[str, Any]]:
    """Map a UI quality option to a yt-dlp format selector and postprocessor config."""
    if quality_id == "audio_mp3":
        if not has_ffmpeg:
            raise ReelExtractionError(
                "FFmpeg is required for MP3 audio extraction, but was not found on PATH.",
                status_code=500,
            )
        return "bestaudio/best", {
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ]
        }

    if quality_id.startswith("max_"):
        try:
            height = int(quality_id.split("_", 1)[1])
            if has_ffmpeg:
                fmt = (
                    f"bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]/"
                    f"bestvideo[height<={height}]+bestaudio/"
                    f"best[height<={height}][acodec!=none][vcodec!=none][ext=mp4]/"
                    f"best[height<={height}][acodec!=none][vcodec!=none]/"
                    f"best[acodec!=none][vcodec!=none]/"
                    f"best[height<={height}]/best"
                )
                return fmt, {"merge_output_format": "mp4"}
            return (
                f"best[height<={height}][acodec!=none][ext=mp4]/"
                f"best[height<={height}][acodec!=none]/"
                f"best[acodec!=none]/best[height<={height}]/best",
                {},
            )
        except ValueError:
            pass

    if has_ffmpeg:
        return (
            "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
            "bestvideo+bestaudio/"
            "best[acodec!=none][vcodec!=none][ext=mp4]/"
            "best[acodec!=none][vcodec!=none]/"
            "best[acodec!=none]/"
            "best[ext=mp4]/best",
            {"merge_output_format": "mp4"},
        )
    return "best[acodec!=none][ext=mp4]/best[acodec!=none]/best[ext=mp4]/best", {}


def download_reel(
    raw_url: str,
    quality_id: str = "best",
    cookies_text: str | None = None,
    proxy_url: str | None = None,
) -> dict[str, Any]:
    """Download an Instagram Reel into DOWNLOADS_DIR and return file details."""
    canonical_url = validate_instagram_url(raw_url)
    validated_proxy = validate_proxy_url(proxy_url)
    has_ffmpeg = is_ffmpeg_available()
    fmt_selector, extra_opts = _select_format_string(quality_id, has_ffmpeg)
    cookies_path = _write_temp_cookies(cookies_text)

    try:
        opts = _build_base_opts(cookies_path, validated_proxy)
        opts.update(
            {
                "format": fmt_selector,
                "outtmpl": str(DOWNLOADS_DIR / "%(uploader_id|instagram)s_%(id)s.%(ext)s"),
                "overwrites": True,
            }
        )
        opts.update(extra_opts)

        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(canonical_url, download=True)
            if not info:
                raise ReelExtractionError("Download failed: no media returned.", status_code=404)
            if "entries" in info and info["entries"]:
                info = next((e for e in info["entries"] if e), info)

            prepared = Path(ydl.prepare_filename(info))
            if quality_id == "audio_mp3":
                final_path = prepared.with_suffix(".mp3")
            elif extra_opts.get("merge_output_format") == "mp4":
                final_path = prepared.with_suffix(".mp4")
            else:
                final_path = prepared

            if not final_path.is_file():
                # Fallback: locate the file matching the shortcode if yt-dlp adjusted extension
                shortcode = info.get("id") or ""
                candidates = [
                    p
                    for p in DOWNLOADS_DIR.iterdir()
                    if p.is_file() and shortcode and shortcode in p.name and p.suffix.lower() in ALLOWED_MEDIA_EXTS
                ]
                if not candidates:
                    raise ReelExtractionError("Downloaded file could not be located on disk.", status_code=500)
                final_path = max(candidates, key=lambda p: p.stat().st_mtime)

        stat = final_path.stat()
        return {
            "filename": final_path.name,
            "size_bytes": stat.st_size,
            "title": info.get("title") or final_path.stem,
            "uploader": info.get("uploader") or info.get("uploader_id") or "Instagram Creator",
            "duration": info.get("duration"),
            "media_type": "audio" if final_path.suffix.lower() in {".mp3", ".m4a"} else "video",
            "download_url": f"/api/files/{final_path.name}",
            "preview_url": f"/api/files/{final_path.name}?inline=1",
        }
    except (ReelValidationError, ReelExtractionError):
        raise
    except DownloadError as exc:
        raise _classify_error(exc) from exc
    except Exception as exc:
        raise _classify_error(exc) from exc
    finally:
        if cookies_path and cookies_path.exists():
            cookies_path.unlink(missing_ok=True)


def list_downloaded_files() -> list[dict[str, Any]]:
    """List downloaded reel files sorted newest first."""
    items: list[dict[str, Any]] = []
    for path in DOWNLOADS_DIR.iterdir():
        if not path.is_file() or path.suffix.lower() not in ALLOWED_MEDIA_EXTS:
            continue
        stat = path.stat()
        items.append(
            {
                "filename": path.name,
                "size_bytes": stat.st_size,
                "modified_at": stat.st_mtime,
                "media_type": "audio" if path.suffix.lower() in {".mp3", ".m4a"} else "video",
                "download_url": f"/api/files/{path.name}",
                "preview_url": f"/api/files/{path.name}?inline=1",
            }
        )
    items.sort(key=lambda item: item["modified_at"], reverse=True)
    return items


def delete_all_downloaded_files() -> int:
    """Delete all downloaded media files inside DOWNLOADS_DIR."""
    deleted = 0
    for path in DOWNLOADS_DIR.iterdir():
        if path.is_file() and path.suffix.lower() in ALLOWED_MEDIA_EXTS:
            path.unlink(missing_ok=True)
            deleted += 1
    return deleted


def create_zip_bundle(filenames: list[str] | None = None) -> Path:
    """Bundle requested or all downloaded media files into a temporary ZIP archive."""
    import zipfile

    targets: list[Path] = []
    if filenames:
        for name in filenames:
            targets.append(resolve_safe_file(name))
    else:
        for path in DOWNLOADS_DIR.iterdir():
            if path.is_file() and path.suffix.lower() in ALLOWED_MEDIA_EXTS:
                targets.append(path)

    if not targets:
        raise FileNotFoundError("No downloaded files available to bundle.")

    fd, temp_zip = tempfile.mkstemp(prefix="instareels_", suffix=".zip")
    os.close(fd)
    zip_path = Path(temp_zip)
    with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_STORED) as zf:
        for file_path in targets:
            zf.write(file_path, arcname=file_path.name)
    return zip_path
