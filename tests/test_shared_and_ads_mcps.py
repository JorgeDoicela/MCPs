"""Tests unitarios con HTTP mocks (`httpx.MockTransport`) para `shared.mcp_common` y los 3 MCPs de Ads."""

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

from shared.mcp_common import (  # noqa: E402
    compute_file_sha256,
    list_client_profiles,
    load_and_verify_manifest_deliverable,
    load_profile_env,
    sanitize_client_id,
)


def _load_server_module(rel_path: str, module_name: str):
    path = MCPS_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_manifest(
    tmp_path: Path,
    *,
    client_id: str = "acme",
    media_type: str = "video",
    target_id: str = "instagram_reels",
    platform: str = "instagram",
    with_thumb: bool = False,
) -> Path:
    dist_dir = tmp_path / "dist"
    ext = "mp4" if media_type == "video" else "jpg"
    rel_media = f"{target_id}/{target_id}.{ext}"
    media_file = dist_dir / rel_media
    media_file.parent.mkdir(parents=True, exist_ok=True)
    media_file.write_bytes(b"deterministic-media-payload-0123456789")

    thumb_rel = None
    if with_thumb:
        thumb_rel = f"{target_id}/cover.png"
        (dist_dir / thumb_rel).write_bytes(b"\x89PNG\r\n\x1a\nfake-png")

    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "project_slug": "promo-q1",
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
                "copy": {"title": "Titulo Test", "caption": "Caption Test", "cta": "Comprar"},
                "preflight_passed": True,
                "warnings": [],
                "errors": [],
            }
        ],
    }
    m_path = dist_dir / "delivery_manifest.json"
    m_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return m_path


def test_shared_multi_client_isolation_and_profile_listing(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text("TOKEN=placeholder\n", encoding="utf-8")
    (tmp_path / ".env.client_a").write_text("TOKEN=tok_a\nONLY_IN_A=secret_a\n", encoding="utf-8")
    (tmp_path / ".env.client_b").write_text("TOKEN=tok_b\n", encoding="utf-8")

    assert list_client_profiles(tmp_path) == ["client_a", "client_b"]

    env_a = load_profile_env(tmp_path, "client_a")
    env_b = load_profile_env(tmp_path, "client_b")
    assert env_a["TOKEN"] == "tok_a"
    assert env_a["ONLY_IN_A"] == "secret_a"
    assert env_b["TOKEN"] == "tok_b"
    # Cero fugas de variables entre clientes
    assert "ONLY_IN_A" not in env_b

    with pytest.raises(ValueError, match="client_id inválido"):
        sanitize_client_id("../escape")


def test_shared_manifest_blocks_client_mismatch_and_tampering(tmp_path: Path) -> None:
    m_path = _make_manifest(tmp_path, client_id="acme")
    ok = load_and_verify_manifest_deliverable(
        m_path, target_id="instagram_reels", expected_client_id="acme"
    )
    assert ok["client_id"] == "acme"

    with pytest.raises(ValueError, match="Bloqueo de seguridad multi-cliente"):
        load_and_verify_manifest_deliverable(
            m_path, target_id="instagram_reels", expected_client_id="otro"
        )

    # Alterar el archivo del entregable -> debe fallar por SHA-256
    asset = ok["file_path"]
    asset.write_bytes(b"deterministic-media-payload-9999999999")
    with pytest.raises(ValueError, match="SHA-256"):
        load_and_verify_manifest_deliverable(
            m_path, target_id="instagram_reels", expected_client_id="acme"
        )

    # Bloqueo de plataforma incompatible (ej. entregable instagram sobre google)
    with pytest.raises(ValueError, match="compatible"):
        load_and_verify_manifest_deliverable(
            m_path, allowed_platforms=("google",), expected_client_id="acme"
        )


def test_meta_ads_multi_client_and_manifest_upload(tmp_path: Path, monkeypatch) -> None:
    meta_mod = _load_server_module("marketing/mcp_meta_ads/server.py", "test_meta_srv")
    (tmp_path / ".env.acme").write_text(
        "META_ACCESS_TOKEN=token_acme\nMETA_AD_ACCOUNT_ID=111222\n", encoding="utf-8"
    )
    monkeypatch.setattr(meta_mod, "BASE_DIR", tmp_path)

    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        assert request.headers["Authorization"] == "Bearer token_acme"
        assert "access_token" not in str(request.url)
        if request.url.path.endswith("/advideos"):
            return httpx.Response(200, json={"id": "vid_999"})
        if request.url.path.endswith("/adimages"):
            return httpx.Response(200, json={"images": {"cover.png": {"hash": "img_hash_123"}}})
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(meta_mod, "_HTTP_TRANSPORT", httpx.MockTransport(handler))
    m_path = _make_manifest(tmp_path, client_id="acme", media_type="video", with_thumb=True)

    res = asyncio.run(
        meta_mod.meta_upload_from_manifest(
            str(m_path), target_id="instagram_reels", client_id="acme"
        )
    )
    assert res["client_id"] == "acme"
    assert res["upload"]["id"] == "vid_999"
    assert res["thumbnail_upload"]["images"]["cover.png"]["hash"] == "img_hash_123"
    assert len(captured_requests) == 2


def test_google_ads_per_client_oauth_isolation_and_manifest_image(
    tmp_path: Path, monkeypatch
) -> None:
    g_mod = _load_server_module("marketing/mcp_google_ads/server.py", "test_google_srv")
    (tmp_path / ".env.client_a").write_text(
        "GOOGLE_ADS_DEVELOPER_TOKEN=dev_a\nGOOGLE_ADS_CLIENT_ID=cid_a\n"
        "GOOGLE_ADS_CLIENT_SECRET=sec_a\nGOOGLE_ADS_REFRESH_TOKEN=ref_a\nGOOGLE_ADS_CUSTOMER_ID=111-111-1111\n",
        encoding="utf-8",
    )
    (tmp_path / ".env.client_b").write_text(
        "GOOGLE_ADS_DEVELOPER_TOKEN=dev_b\nGOOGLE_ADS_CLIENT_ID=cid_b\n"
        "GOOGLE_ADS_CLIENT_SECRET=sec_b\nGOOGLE_ADS_REFRESH_TOKEN=ref_b\nGOOGLE_ADS_CUSTOMER_ID=222-222-2222\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(g_mod, "BASE_DIR", tmp_path)
    g_mod._token_cache.clear()

    def handler(request: httpx.Request) -> httpx.Response:
        if "oauth2.googleapis.com" in str(request.url):
            body = request.content.decode("utf-8")
            tok = "access_a" if "ref_a" in body else "access_b"
            return httpx.Response(200, json={"access_token": tok, "expires_in": 3600})
        if request.url.path.endswith("/assets:mutate"):
            return httpx.Response(
                200, json={"results": [{"resourceName": "customers/1111111111/assets/55"}]}
            )
        return httpx.Response(200, json={"resourceNames": ["customers/2222222222"]})

    monkeypatch.setattr(g_mod, "_HTTP_TRANSPORT", httpx.MockTransport(handler))

    m_path = _make_manifest(
        tmp_path,
        client_id="client_a",
        media_type="image",
        target_id="google_ads",
        platform="google",
    )
    res_a = asyncio.run(g_mod.google_ads_upload_from_manifest(str(m_path), client_id="client_a"))
    assert res_a["upload"]["result"]["results"][0]["resourceName"].endswith("/assets/55")

    res_b = asyncio.run(g_mod.google_ads_account_summary(client_id="client_b"))
    assert res_b["client_id"] == "client_b"
    assert g_mod._token_cache["client_a"]["access_token"] == "access_a"
    assert g_mod._token_cache["client_b"]["access_token"] == "access_b"


def test_tiktok_ads_manifest_upload_uses_header_auth(tmp_path: Path, monkeypatch) -> None:
    tt_mod = _load_server_module("marketing/mcp_tiktok_ads/server.py", "test_tiktok_srv")
    (tmp_path / ".env.acme").write_text(
        "TIKTOK_ACCESS_TOKEN=tt_tok_acme\nTIKTOK_ADVERTISER_ID=777888\n", encoding="utf-8"
    )
    monkeypatch.setattr(tt_mod, "BASE_DIR", tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Access-Token"] == "tt_tok_acme"
        return httpx.Response(200, json={"code": 0, "data": [{"video_id": "tt_vid_42"}]})

    monkeypatch.setattr(tt_mod, "_HTTP_TRANSPORT", httpx.MockTransport(handler))
    m_path = _make_manifest(
        tmp_path, client_id="acme", media_type="video", target_id="tiktok", platform="tiktok"
    )

    res = asyncio.run(tt_mod.tiktok_upload_from_manifest(str(m_path), client_id="acme"))
    assert res["client_id"] == "acme"
    assert res["upload"][0]["video_id"] == "tt_vid_42"


def test_shared_compact_records_strips_empty_and_truncates() -> None:
    from shared.mcp_common import compact_records

    rows = [
        {"id": f"c_{i}", "name": f"Camp {i}", "empty_str": "", "none_val": None, "empty_list": []}
        for i in range(10)
    ]
    comp = compact_records(rows, max_items=3)
    assert isinstance(comp, dict)
    assert comp["truncated"] is True
    assert comp["total"] == 10
    assert comp["returned"] == 3
    assert comp["items"][0] == {"id": "c_0", "name": "Camp 0"}
