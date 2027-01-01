"""Tests unitarios con HTTP mocks para `mcp_meta_organic` y `mcp_youtube` (Fase 4A)."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

MCPS_ROOT = Path(__file__).resolve().parents[1]
if str(MCPS_ROOT) not in sys.path:
    sys.path.insert(0, str(MCPS_ROOT))

from shared.mcp_common import compute_file_sha256  # noqa: E402


def _load_server(rel_path: str, mod_name: str):
    path = MCPS_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(mod_name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_manifest(
    tmp_path: Path,
    *,
    client_id: str,
    target_id: str,
    platform: str,
    media_type: str = "video",
    with_thumb: bool = True,
) -> Path:
    dist_dir = tmp_path / "dist"
    ext = "mp4" if media_type == "video" else "jpg"
    rel_media = f"{target_id}/{target_id}.{ext}"
    media_file = dist_dir / rel_media
    media_file.parent.mkdir(parents=True, exist_ok=True)
    media_file.write_bytes(b"synthetic-video-or-image-bytes-phase4a")

    thumb_rel = None
    if with_thumb:
        thumb_rel = f"{target_id}/cover.png"
        (dist_dir / thumb_rel).write_bytes(b"\x89PNG\r\n\x1a\nmini-thumb")

    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "project_slug": "video-fase4a",
        "client_id": client_id,
        "brand": "Acme",
        "deliverables": [
            {
                "id": f"{target_id}_{media_type}",
                "target_id": target_id,
                "platform": platform,
                "placement": "main",
                "media_type": media_type,
                "path": rel_media,
                "thumbnail_path": thumb_rel,
                "specs": {
                    "width": 1080,
                    "height": 1920,
                    "aspect_ratio": "9:16",
                    "size_bytes": media_file.stat().st_size,
                    "sha256": compute_file_sha256(media_file),
                },
                "copy": {
                    "title": "Video Organico",
                    "caption": "Descripcion principal",
                    "hashtags": ["#acme", "#video"],
                },
                "preflight_passed": True,
                "warnings": [],
                "errors": [],
            }
        ],
    }
    m_path = dist_dir / "delivery_manifest.json"
    m_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return m_path


def test_meta_organic_fb_draft_and_ig_optional_staging(tmp_path: Path, monkeypatch) -> None:
    mod = _load_server("marketing/mcp_meta_organic/server.py", "test_meta_organic_srv")
    staging_dir = tmp_path / "staging_out"
    (tmp_path / ".env.acme").write_text(
        f"META_ACCESS_TOKEN=org_tok_acme\n"
        f"META_PAGE_ID=page_101\n"
        f"META_IG_USER_ID=ig_202\n"
        f"META_STAGING_DIR={staging_dir}\n"
        f"META_STAGING_PUBLIC_BASE_URL=https://cdn.example.com/tmp\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(mod, "BASE_DIR", tmp_path)

    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer org_tok_acme"
        seen_urls.append(str(request.url))
        if request.url.path.endswith("/videos"):
            return httpx.Response(200, json={"id": "fb_vid_1"})
        if request.url.path.endswith("/media"):
            return httpx.Response(200, json={"id": "ig_container_99"})
        return httpx.Response(200, json={"id": "ok"})

    monkeypatch.setattr(mod, "_HTTP_TRANSPORT", httpx.MockTransport(handler))

    # 1. Facebook draft desde manifiesto (published=False por defecto)
    fb_manifest = _make_manifest(
        tmp_path / "fb", client_id="acme", target_id="facebook_feed", platform="facebook"
    )
    fb_res = asyncio.run(
        mod.meta_organic_draft_from_manifest(
            str(fb_manifest), target_id="facebook_feed", client_id="acme"
        )
    )
    assert fb_res["published"] is False
    assert fb_res["result"]["id"] == "fb_vid_1"

    # 2. Instagram contenedor con staging opcional automático
    ig_manifest = _make_manifest(
        tmp_path / "ig", client_id="acme", target_id="instagram_reels", platform="instagram"
    )
    ig_res = asyncio.run(
        mod.meta_organic_draft_from_manifest(
            str(ig_manifest), target_id="instagram_reels", client_id="acme"
        )
    )
    assert ig_res["published"] is False
    assert ig_res["container"]["container_id"] == "ig_container_99"
    assert ig_res["container"]["staged_url"].startswith("https://cdn.example.com/tmp/")
    assert len(list(staging_dir.iterdir())) == 2  # video + cover staged


def test_meta_organic_ig_rejects_local_file_without_staging(tmp_path: Path, monkeypatch) -> None:
    mod = _load_server("marketing/mcp_meta_organic/server.py", "test_meta_organic_nostage")
    (tmp_path / ".env.acme").write_text(
        "META_ACCESS_TOKEN=tok\nMETA_PAGE_ID=1\nMETA_IG_USER_ID=2\n", encoding="utf-8"
    )
    monkeypatch.setattr(mod, "BASE_DIR", tmp_path)
    local_img = tmp_path / "post.jpg"
    local_img.write_bytes(b"jpg-bytes")

    with pytest.raises(ValueError, match="META_STAGING_DIR"):
        asyncio.run(
            mod.ig_create_media_container(str(local_img), media_type="IMAGE", client_id="acme")
        )


def test_youtube_resumable_upload_private_and_thumbnail_cap(tmp_path: Path, monkeypatch) -> None:
    yt_mod = _load_server("marketing/mcp_youtube/server.py", "test_youtube_srv")
    (tmp_path / ".env.acme").write_text(
        "YOUTUBE_CLIENT_ID=yt_cid\nYOUTUBE_CLIENT_SECRET=yt_sec\nYOUTUBE_REFRESH_TOKEN=yt_ref\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(yt_mod, "BASE_DIR", tmp_path)
    yt_mod._token_cache.clear()

    def handler(request: httpx.Request) -> httpx.Response:
        if "oauth2.googleapis.com" in str(request.url):
            return httpx.Response(200, json={"access_token": "yt_access_tok", "expires_in": 3600})
        assert request.headers["Authorization"] == "Bearer yt_access_tok"
        if request.method == "POST" and "uploadType=resumable" in str(request.url):
            body = json.loads(request.content.decode("utf-8"))
            assert body["status"]["privacyStatus"] == "private"
            return httpx.Response(
                200,
                headers={
                    "Location": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=sess_1"
                },
            )
        if request.method == "PUT" and "upload_id=sess_1" in str(request.url):
            return httpx.Response(
                200, json={"id": "yt_vid_777", "status": {"privacyStatus": "private"}}
            )
        if "thumbnails/set" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "items": [{"default": {"url": "https://i.ytimg.com/vi/yt_vid_777/default.jpg"}}]
                },
            )
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(yt_mod, "_HTTP_TRANSPORT", httpx.MockTransport(handler))
    m_path = _make_manifest(
        tmp_path, client_id="acme", target_id="youtube_long", platform="youtube", with_thumb=True
    )

    res = asyncio.run(yt_mod.youtube_upload_from_manifest(str(m_path), client_id="acme"))
    assert res["video"]["id"] == "yt_vid_777"
    assert res["video"]["status"]["privacyStatus"] == "private"
    assert res["thumbnail"] is not None

    # Verificar bloqueo de miniatura > 2 MB
    huge_thumb = tmp_path / "huge.png"
    huge_thumb.write_bytes(b"0" * (2 * 1024 * 1024 + 10))
    with pytest.raises(ValueError, match="2 MB"):
        asyncio.run(yt_mod.youtube_set_thumbnail("yt_vid_777", str(huge_thumb), client_id="acme"))


def test_meta_organic_carousel_draft_from_manifest_and_safe_staging_url(
    tmp_path: Path, monkeypatch
) -> None:
    mod = _load_server("marketing/mcp_meta_organic/server.py", "test_meta_organic_car")
    staging_dir = tmp_path / "staging"
    (tmp_path / ".env.acme").write_text(
        f"META_ACCESS_TOKEN=tok\nMETA_PAGE_ID=1\nMETA_IG_USER_ID=2\n"
        f"META_STAGING_DIR={staging_dir}\nMETA_STAGING_PUBLIC_BASE_URL=https://cdn.example.com/s\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(mod, "BASE_DIR", tmp_path)

    dist = tmp_path / "dist"
    slides_json = []
    for idx in range(1, 4):
        rel = f"instagram_feed/slide 0{idx}.jpg"
        f_path = dist / rel
        f_path.parent.mkdir(parents=True, exist_ok=True)
        f_path.write_bytes(f"slide-bytes-{idx}".encode())
        slides_json.append(
            {
                "id": f"instagram_feed_slide_0{idx}",
                "target_id": "instagram_feed",
                "platform": "instagram",
                "placement": "feed_carousel",
                "media_type": "image",
                "path": rel,
                "specs": {
                    "width": 1080,
                    "height": 1350,
                    "aspect_ratio": "4:5",
                    "size_bytes": f_path.stat().st_size,
                    "sha256": compute_file_sha256(f_path),
                },
                "copy": {"caption": "Carrusel limpio", "hashtags": ["#acme"]},
                "preflight_passed": True,
            }
        )
    m_path = dist / "delivery_manifest.json"
    m_path.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "project_slug": "car-test",
                "client_id": "acme",
                "brand": "Acme",
                "deliverables": slides_json,
            }
        ),
        encoding="utf-8",
    )

    counter = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        counter["n"] += 1
        body = request.content.decode("utf-8")
        # Verificar que el nombre con espacio fue sanitizado en la URL
        assert "%20" not in body and "slide 0" not in body
        return httpx.Response(200, json={"id": f"cont_{counter['n']}"})

    monkeypatch.setattr(mod, "_HTTP_TRANSPORT", httpx.MockTransport(handler))
    res = asyncio.run(mod.ig_carousel_draft_from_manifest(str(m_path), client_id="acme"))
    assert res["published"] is False
    assert len(res["children_container_ids"]) == 3
    assert res["carousel"]["carousel_container_id"] == "cont_4"
