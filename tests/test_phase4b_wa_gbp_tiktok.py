"""Tests unitarios con HTTP mocks para WhatsApp Cloud, Google Business Profile y TikTok Orgánico (Fase 4B)."""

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
) -> Path:
    dist_dir = tmp_path / "dist"
    ext = "mp4" if media_type == "video" else "jpg"
    rel_media = f"{target_id}/{target_id}.{ext}"
    media_file = dist_dir / rel_media
    media_file.parent.mkdir(parents=True, exist_ok=True)
    media_file.write_bytes(b"phase4b-valid-media-bytes")

    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "project_slug": "promo-fase4b",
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
                "specs": {
                    "width": 1080,
                    "height": 1920,
                    "aspect_ratio": "9:16",
                    "size_bytes": media_file.stat().st_size,
                    "sha256": compute_file_sha256(media_file),
                },
                "copy": {
                    "title": "Oferta Semanal",
                    "caption": "Disponible hoy en tienda.",
                    "language": "es",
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


def test_whatsapp_cloud_manifest_upload_and_dry_run_default(tmp_path: Path, monkeypatch) -> None:
    wa_mod = _load_server("crm/mcp_whatsapp_cloud/server.py", "test_wa_srv")
    (tmp_path / ".env.acme").write_text(
        "WHATSAPP_ACCESS_TOKEN=wa_tok_acme\nWHATSAPP_PHONE_NUMBER_ID=998877\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(wa_mod, "BASE_DIR", tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer wa_tok_acme"
        if request.url.path.endswith("/998877/media"):
            return httpx.Response(200, json={"id": "wa_media_555"})
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(wa_mod, "_HTTP_TRANSPORT", httpx.MockTransport(handler))
    m_path = _make_manifest(
        tmp_path,
        client_id="acme",
        target_id="whatsapp_cloud",
        platform="whatsapp",
        media_type="video",
    )

    up = asyncio.run(wa_mod.whatsapp_upload_from_manifest(str(m_path), client_id="acme"))
    assert up["upload"]["id"] == "wa_media_555"

    # dry_run=True por defecto no dispara HTTP
    dry = asyncio.run(
        wa_mod.whatsapp_send_template_message(
            to_phone="+593999000111",
            template_name="promo_video",
            header_media_id="wa_media_555",
            header_media_type="video",
            client_id="acme",
        )
    )
    assert dry["dry_run"] is True
    assert dry["payload"]["to"] == "593999000111"
    assert dry["payload"]["template"]["name"] == "promo_video"

    # Bloqueo de video > 16 MB
    big_vid = tmp_path / "huge.mp4"
    big_vid.write_bytes(b"0" * (16 * 1024 * 1024 + 8))
    with pytest.raises(ValueError, match="16 MB"):
        asyncio.run(
            wa_mod.whatsapp_upload_media(str(big_vid), media_type="video", client_id="acme")
        )


def test_google_business_profile_manifest_dry_run_and_publish(tmp_path: Path, monkeypatch) -> None:
    gbp_mod = _load_server("marketing/mcp_google_business_profile/server.py", "test_gbp_srv")
    (tmp_path / ".env.acme").write_text(
        "GBP_CLIENT_ID=cid\nGBP_CLIENT_SECRET=sec\nGBP_REFRESH_TOKEN=ref\n"
        "GBP_ACCOUNT_ID=acc_1\nGBP_LOCATION_ID=loc_2\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(gbp_mod, "BASE_DIR", tmp_path)
    gbp_mod._token_cache.clear()

    def handler(request: httpx.Request) -> httpx.Response:
        if "oauth2.googleapis.com" in str(request.url):
            return httpx.Response(200, json={"access_token": "gbp_tok", "expires_in": 3600})
        assert request.headers["Authorization"] == "Bearer gbp_tok"
        return httpx.Response(200, json={"name": "accounts/acc_1/locations/loc_2/localPosts/p1"})

    monkeypatch.setattr(gbp_mod, "_HTTP_TRANSPORT", httpx.MockTransport(handler))
    m_path = _make_manifest(
        tmp_path, client_id="acme", target_id="google_ads", platform="google", media_type="image"
    )

    dry_res = asyncio.run(
        gbp_mod.gbp_prepare_post_from_manifest(
            str(m_path), cta_url="https://example.com/oferta", client_id="acme"
        )
    )
    assert dry_res["post"]["dry_run"] is True
    assert "Oferta Semanal" in dry_res["post"]["payload"]["summary"]

    live_res = asyncio.run(
        gbp_mod.gbp_prepare_post_from_manifest(
            str(m_path), cta_url="https://example.com/oferta", dry_run=False, client_id="acme"
        )
    )
    assert live_res["post"]["dry_run"] is False
    assert live_res["post"]["result"]["name"].endswith("/localPosts/p1")


def test_tiktok_organic_inbox_draft_from_manifest(tmp_path: Path, monkeypatch) -> None:
    tt_mod = _load_server("marketing/mcp_tiktok_organic/server.py", "test_tt_org_srv")
    (tmp_path / ".env.acme").write_text(
        "TIKTOK_ORGANIC_ACCESS_TOKEN=tt_org_tok\n", encoding="utf-8"
    )
    monkeypatch.setattr(tt_mod, "BASE_DIR", tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        if "inbox/video/init" in str(request.url):
            assert request.headers["Authorization"] == "Bearer tt_org_tok"
            return httpx.Response(
                200,
                json={
                    "error": {"code": "ok"},
                    "data": {
                        "publish_id": "v_inbox_123",
                        "upload_url": "https://open-upload.tiktokapis.com/video/?upload_id=u1",
                    },
                },
            )
        if request.method == "PUT" and "upload_id=u1" in str(request.url):
            assert request.headers["Content-Range"].startswith("bytes 0-")
            return httpx.Response(201, text="")
        return httpx.Response(200, json={"error": {"code": "ok"}, "data": {}})

    monkeypatch.setattr(tt_mod, "_HTTP_TRANSPORT", httpx.MockTransport(handler))
    m_path = _make_manifest(
        tmp_path, client_id="acme", target_id="tiktok", platform="tiktok", media_type="video"
    )

    res = asyncio.run(tt_mod.tiktok_organic_upload_from_manifest(str(m_path), client_id="acme"))
    assert res["upload"]["mode"] == "INBOX_DRAFT"
    assert res["upload"]["publish_id"] == "v_inbox_123"
    assert res["upload"]["chunks_uploaded"] == 1

    # Verificar subida multi-chunk cuando el video supera el tamaño de chunk
    monkeypatch.setattr(tt_mod, "DEFAULT_CHUNK_BYTES", 10)
    chunks_seen: list[str] = []

    def multi_handler(request: httpx.Request) -> httpx.Response:
        if "inbox/video/init" in str(request.url):
            body = json.loads(request.content.decode("utf-8"))
            assert body["source_info"]["total_chunk_count"] == 3
            return httpx.Response(
                200,
                json={
                    "error": {"code": "ok"},
                    "data": {
                        "publish_id": "v_multi",
                        "upload_url": "https://open-upload.tiktokapis.com/u2",
                    },
                },
            )
        if request.method == "PUT":
            chunks_seen.append(request.headers["Content-Range"])
            return httpx.Response(206, text="")
        return httpx.Response(200, json={"error": {"code": "ok"}, "data": {}})

    monkeypatch.setattr(tt_mod, "_HTTP_TRANSPORT", httpx.MockTransport(multi_handler))
    res_multi = asyncio.run(
        tt_mod.tiktok_organic_upload_from_manifest(str(m_path), client_id="acme")
    )
    assert res_multi["upload"]["chunks_uploaded"] == 3
    assert chunks_seen == ["bytes 0-9/25", "bytes 10-19/25", "bytes 20-24/25"]
