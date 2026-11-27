from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import downloader
from app import app


client = TestClient(app)


def test_validate_instagram_url_accepts_reel_with_query_params():
    url = "https://www.instagram.com/reel/DMEjLRAJUcF/?hvrq=emE0ZmFkb3gxMW90"
    assert downloader.validate_instagram_url(url) == "https://www.instagram.com/reel/DMEjLRAJUcF/"


def test_validate_instagram_url_accepts_reels_and_p_and_user_paths():
    assert (
        downloader.validate_instagram_url("instagram.com/reels/AbC_123-x/")
        == "https://www.instagram.com/reel/AbC_123-x/"
    )
    assert (
        downloader.validate_instagram_url("https://www.instagram.com/creator.name/reel/XYZ987/")
        == "https://www.instagram.com/reel/XYZ987/"
    )
    assert (
        downloader.validate_instagram_url("https://instagr.am/p/PostCode1/")
        == "https://instagr.am/p/PostCode1/"
    )


def test_validate_instagram_url_rejects_non_instagram_or_non_media():
    with pytest.raises(downloader.ReelValidationError):
        downloader.validate_instagram_url("https://youtube.com/watch?v=123")
    with pytest.raises(downloader.ReelValidationError):
        downloader.validate_instagram_url("https://www.instagram.com/explore/")


def test_health_endpoint():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "yt_dlp_version" in body
    assert isinstance(body["ffmpeg_available"], bool)


def test_index_serves_html():
    resp = client.get("/")
    assert resp.status_code == 200
    assert "InstaReel Studio" in resp.text


def test_info_endpoint_returns_mocked_metadata():
    fake_info = {
        "id": "DMEjLRAJUcF",
        "title": "Sample Reel",
        "description": "Caption text",
        "uploader": "Creator",
        "uploader_id": "creator",
        "duration": 15.2,
        "width": 1080,
        "height": 1920,
        "thumbnail": "https://scontent.cdninstagram.com/thumb.jpg",
        "webpage_url": "https://www.instagram.com/reel/DMEjLRAJUcF/",
        "view_count": 1000,
        "like_count": 50,
        "formats": [{"id": "best", "label": "Best Quality (MP4)", "mode": "video"}],
    }
    with patch("app.extract_reel_info", return_value=fake_info):
        resp = client.post(
            "/api/info",
            json={"url": "https://www.instagram.com/reel/DMEjLRAJUcF/?hvrq=emE0ZmFkb3gxMW90"},
        )
    assert resp.status_code == 200
    assert resp.json()["id"] == "DMEjLRAJUcF"


def test_files_list_serve_and_delete_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(downloader, "DOWNLOADS_DIR", tmp_path)
    sample_file = tmp_path / "creator_DMEjLRAJUcF_dash-123v+dash-456a.mp4"
    sample_file.write_bytes(b"fake-mp4-data")

    list_resp = client.get("/api/files")
    assert list_resp.status_code == 200
    assert len(list_resp.json()["files"]) == 1
    assert list_resp.json()["files"][0]["filename"] == sample_file.name

    dl_resp = client.get(f"/api/files/{sample_file.name}")
    assert dl_resp.status_code == 200
    assert dl_resp.content == b"fake-mp4-data"

    zip_resp = client.get("/api/bundle-zip")
    assert zip_resp.status_code == 200
    assert zip_resp.headers["content-type"] == "application/zip"

    bad_resp = client.get("/api/files/..%5Capp.py")
    assert bad_resp.status_code in (400, 404)

    del_resp = client.delete(f"/api/files/{sample_file.name}")
    assert del_resp.status_code == 200
    assert not sample_file.exists()


def test_delete_all_files_endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(downloader, "DOWNLOADS_DIR", tmp_path)
    (tmp_path / "a.mp4").write_bytes(b"1")
    (tmp_path / "b.mp3").write_bytes(b"2")

    resp = client.delete("/api/files")
    assert resp.status_code == 200
    assert resp.json()["deleted_count"] == 2
    assert list(tmp_path.iterdir()) == []


def test_pwa_manifest_and_service_worker():
    manifest_resp = client.get("/manifest.webmanifest")
    assert manifest_resp.status_code == 200
    manifest = manifest_resp.json()
    assert manifest["share_target"]["action"] == "/"
    assert manifest["share_target"]["params"]["text"] == "text"

    sw_resp = client.get("/sw.js")
    assert sw_resp.status_code == 200
    assert sw_resp.headers.get("service-worker-allowed") == "/"


def test_download_endpoint_returns_file_metadata():
    fake_result = {
        "filename": "creator_DMEjLRAJUcF_best.mp4",
        "size_bytes": 123456,
        "title": "Sample Reel",
        "uploader": "creator",
        "duration": 12.0,
        "media_type": "video",
        "download_url": "/api/files/creator_DMEjLRAJUcF_best.mp4",
        "preview_url": "/api/files/creator_DMEjLRAJUcF_best.mp4?inline=1",
    }
    with patch("app.download_reel", return_value=fake_result):
        resp = client.post(
            "/api/download",
            json={
                "url": "https://www.instagram.com/reel/DMEjLRAJUcF/?hvrq=emE0ZmFkb3gxMW90",
                "quality_id": "best",
            },
        )
    assert resp.status_code == 200
    assert resp.json()["filename"] == "creator_DMEjLRAJUcF_best.mp4"


def test_info_endpoint_surfaces_extraction_error_status():
    err = downloader.ReelExtractionError("Blocked by firewall", status_code=403)
    with patch("app.extract_reel_info", side_effect=err):
        resp = client.post(
            "/api/info",
            json={"url": "https://www.instagram.com/reel/DMEjLRAJUcF/"},
        )
    assert resp.status_code == 403
    assert "Blocked by firewall" in resp.json()["detail"]


def test_validate_proxy_url():
    assert downloader.validate_proxy_url(None) is None
    assert downloader.validate_proxy_url("http://127.0.0.1:7890") == "http://127.0.0.1:7890"
    with pytest.raises(downloader.ReelValidationError):
        downloader.validate_proxy_url("ftp://127.0.0.1:21")
