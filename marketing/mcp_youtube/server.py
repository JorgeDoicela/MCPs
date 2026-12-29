from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.mcp_common import (  # noqa: E402
    list_client_profiles,
    load_and_verify_manifest_deliverable,
    load_profile_env,
    sanitize_client_id,
)

OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"
YOUTUBE_UPLOAD_BASE = "https://www.googleapis.com/upload/youtube/v3"
MAX_THUMBNAIL_BYTES = 2 * 1024 * 1024

mcp = MCPServer("youtube")
_HTTP_TRANSPORT: httpx.AsyncBaseTransport | None = None
_token_cache: dict[str, dict[str, Any]] = {}


def _env_map(client_id: str | None = None) -> dict[str, str]:
    return load_profile_env(BASE_DIR, client_id)


async def _get_access_token(env: dict[str, str], client_id: str | None = None) -> str:
    cache_key = sanitize_client_id(client_id) or "__default__"
    now = time.time()
    cached = _token_cache.get(cache_key)
    if cached and cached.get("access_token") and now < float(cached.get("expires_at", 0.0)) - 60:
        return str(cached["access_token"])

    oauth_client_id = env.get("YOUTUBE_CLIENT_ID", "").strip()
    oauth_client_secret = env.get("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh_token = env.get("YOUTUBE_REFRESH_TOKEN", "").strip()
    if not all([oauth_client_id, oauth_client_secret, refresh_token]):
        label = f".env.{client_id}" if client_id else ".env"
        raise ValueError(
            "Faltan YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET o YOUTUBE_REFRESH_TOKEN en "
            f"{BASE_DIR / label}."
        )

    async with httpx.AsyncClient(timeout=30.0, transport=_HTTP_TRANSPORT) as client:
        resp = await client.post(
            OAUTH_TOKEN_URL,
            data={
                "client_id": oauth_client_id,
                "client_secret": oauth_client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
    payload = resp.json()
    if resp.status_code >= 400 or "access_token" not in payload:
        raise RuntimeError(
            f"Error OAuth2 YouTube ({resp.status_code}): {json.dumps(payload, ensure_ascii=False)}"
        )

    _token_cache[cache_key] = {
        "access_token": str(payload["access_token"]),
        "expires_at": now + float(payload.get("expires_in", 3500)),
    }
    return str(payload["access_token"])


async def _yt_request(
    method: str,
    url: str,
    *,
    client_id: str | None = None,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    content: bytes | None = None,
    extra_headers: dict[str, str] | None = None,
    timeout: float = 120.0,
) -> httpx.Response:
    cid = sanitize_client_id(client_id)
    env = _env_map(cid)
    token = await _get_access_token(env, cid)
    headers = {"Authorization": f"Bearer {token}"}
    if extra_headers:
        headers.update(extra_headers)

    async with httpx.AsyncClient(timeout=timeout, transport=_HTTP_TRANSPORT) as client:
        resp = await client.request(
            method,
            url,
            headers=headers,
            params=params,
            json=json_body,
            content=content,
        )

    if resp.status_code >= 400:
        try:
            err = resp.json()
        except Exception:
            err = {"status_code": resp.status_code, "text": resp.text}
        raise RuntimeError(
            f"YouTube Data API error ({resp.status_code}): {json.dumps(err, ensure_ascii=False)}"
        )
    return resp


@mcp.tool()
async def youtube_list_profiles() -> dict[str, Any]:
    """Lista los perfiles multi-cliente (`.env.<client_id>`) configurados localmente (sin secretos)."""
    return {
        "has_default_env": (BASE_DIR / ".env").is_file(),
        "client_profiles": list_client_profiles(BASE_DIR),
    }


@mcp.tool()
async def youtube_channel_summary(client_id: str | None = None) -> dict[str, Any]:
    """Verifica credenciales OAuth2 y retorna metadatos y estadísticas del canal autenticado."""
    resp = await _yt_request(
        "GET",
        f"{YOUTUBE_API_BASE}/channels",
        client_id=client_id,
        params={"part": "snippet,statistics", "mine": "true"},
    )
    return {"client_id": client_id or "default", "data": resp.json()}


@mcp.tool()
async def youtube_upload_video(
    file_path: str,
    title: str,
    description: str = "",
    tags: list[str] | None = None,
    category_id: str | None = None,
    privacy_status: str = "private",
    made_for_kids: bool = False,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Sube un video MP4 local a YouTube mediante Resumable Upload (en `private` por defecto)."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Video no encontrado: '{path}'.")
    priv = privacy_status.strip().lower()
    if priv not in {"private", "unlisted", "public"}:
        raise ValueError("privacy_status debe ser private, unlisted o public.")

    env = _env_map(client_id)
    cat_id = (category_id or env.get("YOUTUBE_DEFAULT_CATEGORY_ID", "22")).strip() or "22"
    file_bytes = path.read_bytes()

    metadata = {
        "snippet": {
            "title": title.strip()[:100],
            "description": description.strip()[:5000],
            "tags": [t.lstrip("#").strip() for t in (tags or []) if t.strip()][:30],
            "categoryId": cat_id,
        },
        "status": {
            "privacyStatus": priv,
            "selfDeclaredMadeForKids": bool(made_for_kids),
        },
    }

    # Paso 1: iniciar sesión resumible
    init_resp = await _yt_request(
        "POST",
        f"{YOUTUBE_UPLOAD_BASE}/videos",
        client_id=client_id,
        params={"uploadType": "resumable", "part": "snippet,status"},
        json_body=metadata,
        extra_headers={
            "X-Upload-Content-Length": str(len(file_bytes)),
            "X-Upload-Content-Type": "video/mp4",
        },
    )
    upload_url = init_resp.headers.get("Location") or init_resp.headers.get("location")
    if not upload_url:
        raise RuntimeError("YouTube Resumable Upload no devolvió cabecera 'Location'.")

    # Paso 2: enviar carga binaria a la URL de sesión
    upload_resp = await _yt_request(
        "PUT",
        upload_url,
        client_id=client_id,
        content=file_bytes,
        extra_headers={"Content-Type": "video/mp4"},
        timeout=600.0,
    )
    return {"client_id": client_id or "default", "video": upload_resp.json()}


@mcp.tool()
async def youtube_set_thumbnail(
    video_id: str,
    thumbnail_path: str,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Asigna una miniatura PNG/JPG (<= 2 MB) a un video de YouTube existente."""
    path = Path(thumbnail_path)
    if not path.is_file():
        raise FileNotFoundError(f"Miniatura no encontrada: '{path}'.")
    raw = path.read_bytes()
    if len(raw) > MAX_THUMBNAIL_BYTES:
        raise ValueError(
            f"La miniatura excede el límite oficial de YouTube (2 MB): {len(raw) / (1024 * 1024):.2f} MB."
        )
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    resp = await _yt_request(
        "POST",
        f"{YOUTUBE_UPLOAD_BASE}/thumbnails/set",
        client_id=client_id,
        params={"videoId": video_id.strip(), "uploadType": "media"},
        content=raw,
        extra_headers={"Content-Type": mime},
    )
    return {"client_id": client_id or "default", "thumbnail": resp.json()}


@mcp.tool()
async def youtube_update_privacy(
    video_id: str,
    privacy_status: str,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Cambia explícitamente la privacidad de un video (`private`, `unlisted`, `public`)."""
    priv = privacy_status.strip().lower()
    if priv not in {"private", "unlisted", "public"}:
        raise ValueError("privacy_status debe ser private, unlisted o public.")
    resp = await _yt_request(
        "PUT",
        f"{YOUTUBE_API_BASE}/videos",
        client_id=client_id,
        params={"part": "status"},
        json_body={"id": video_id.strip(), "status": {"privacyStatus": priv}},
    )
    return {"client_id": client_id or "default", "video": resp.json()}


@mcp.tool()
async def youtube_upload_from_manifest(
    manifest_path: str,
    deliverable_id: str | None = None,
    target_id: str | None = None,
    privacy_status: str = "private",
    client_id: str | None = None,
) -> dict[str, Any]:
    """Valida `delivery_manifest.json` (SHA-256 + client_id) y sube video + miniatura a YouTube en `private`."""
    verified = load_and_verify_manifest_deliverable(
        manifest_path,
        deliverable_id=deliverable_id,
        target_id=target_id,
        allowed_platforms=("youtube",),
        expected_client_id=client_id,
    )
    eff_client = sanitize_client_id(client_id) or sanitize_client_id(verified["client_id"] or None)
    deliv = verified["deliverable"]
    if str(deliv.get("media_type") or "") != "video":
        raise ValueError(
            f"youtube_upload_from_manifest requiere un entregable de video (recibido: '{deliv.get('media_type')}')."
        )
    copy_block: dict[str, Any] = verified["copy"]
    hashtags = list(copy_block.get("hashtags") or ())
    desc = "\n\n".join(p for p in [copy_block.get("caption", ""), " ".join(hashtags)] if p).strip()

    upload = await youtube_upload_video(
        str(verified["file_path"]),
        title=copy_block.get("title") or verified["project_slug"],
        description=desc,
        tags=hashtags,
        privacy_status=privacy_status,
        client_id=eff_client,
    )
    video_id = str((upload.get("video") or {}).get("id") or "")
    thumb_res = None
    if video_id and verified["thumbnail_path"] is not None:
        thumb_res = await youtube_set_thumbnail(
            video_id,
            str(verified["thumbnail_path"]),
            client_id=eff_client,
        )

    return {
        "client_id": eff_client or "default",
        "deliverable_id": deliv["id"],
        "target_id": deliv["target_id"],
        "video": upload["video"],
        "thumbnail": thumb_res,
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
