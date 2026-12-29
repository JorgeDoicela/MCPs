from __future__ import annotations

import json
import sys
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

TIKTOK_API_BASE = "https://open.tiktokapis.com/v2"
DEFAULT_CHUNK_BYTES = 10 * 1024 * 1024  # 10 MB (dentro del rango oficial 5 MB..64 MB de TikTok v2)

mcp = MCPServer("tiktok-organic")
_HTTP_TRANSPORT: httpx.AsyncBaseTransport | None = None


def _env_map(client_id: str | None = None) -> dict[str, str]:
    return load_profile_env(BASE_DIR, client_id)


def _get_token(env: dict[str, str], client_id: str | None = None) -> str:
    token = env.get("TIKTOK_ORGANIC_ACCESS_TOKEN", "").strip()
    if not token:
        label = f".env.{client_id}" if client_id else ".env"
        raise ValueError(f"TIKTOK_ORGANIC_ACCESS_TOKEN no configurado en {BASE_DIR / label}.")
    return token


async def _tt_api_request(
    method: str,
    endpoint: str,
    *,
    client_id: str | None = None,
    json_body: dict[str, Any] | None = None,
    timeout: float = 120.0,
) -> dict[str, Any]:
    cid = sanitize_client_id(client_id)
    env = _env_map(cid)
    headers = {
        "Authorization": f"Bearer {_get_token(env, cid)}",
        "Content-Type": "application/json; charset=UTF-8",
    }
    url = f"{TIKTOK_API_BASE}/{endpoint.lstrip('/')}"
    async with httpx.AsyncClient(timeout=timeout, transport=_HTTP_TRANSPORT) as client:
        resp = await client.request(method, url, headers=headers, json=json_body or {})
    try:
        payload = resp.json()
    except Exception:
        payload = {"status_code": resp.status_code, "text": resp.text}

    err = payload.get("error") or {}
    err_code = str(err.get("code") or "ok").lower()
    if resp.status_code >= 400 or (err_code not in {"ok", ""}):
        raise RuntimeError(
            f"TikTok Content Posting API error ({resp.status_code}): {json.dumps(payload, ensure_ascii=False)}"
        )
    return payload.get("data", payload)


@mcp.tool()
async def tiktok_organic_list_profiles() -> dict[str, Any]:
    """Lista los perfiles multi-cliente (`.env.<client_id>`) configurados localmente (sin secretos)."""
    return {
        "has_default_env": (BASE_DIR / ".env").is_file(),
        "client_profiles": list_client_profiles(BASE_DIR),
    }


@mcp.tool()
async def tiktok_organic_creator_info(client_id: str | None = None) -> dict[str, Any]:
    """Consulta información y límites de publicación de la cuenta creadora autenticada."""
    data = await _tt_api_request("POST", "post/publish/creator_info/query/", client_id=client_id)
    return {"client_id": client_id or "default", "creator": data}


@mcp.tool()
async def tiktok_organic_upload_to_inbox(
    file_path: str,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Sube un video MP4 local a la bandeja de borradores (Inbox) de TikTok sin publicarlo automáticamente."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Video no encontrado: '{path}'.")
    raw = path.read_bytes()
    total_size = len(raw)
    if total_size == 0:
        raise ValueError(f"El archivo de video está vacío: '{path}'.")

    if total_size <= DEFAULT_CHUNK_BYTES:
        chunk_size = total_size
        total_chunks = 1
    else:
        chunk_size = DEFAULT_CHUNK_BYTES
        total_chunks = (total_size + chunk_size - 1) // chunk_size

    init_data = await _tt_api_request(
        "POST",
        "post/publish/inbox/video/init/",
        client_id=client_id,
        json_body={
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": total_size,
                "chunk_size": chunk_size,
                "total_chunk_count": total_chunks,
            }
        },
    )
    upload_url = str(init_data.get("upload_url") or "")
    publish_id = str(init_data.get("publish_id") or "")
    if not upload_url:
        raise RuntimeError("TikTok Content Posting API no devolvió 'upload_url'.")

    async with httpx.AsyncClient(timeout=300.0, transport=_HTTP_TRANSPORT) as client:
        for idx in range(total_chunks):
            start = idx * chunk_size
            end = min(total_size, start + chunk_size)
            chunk = raw[start:end]
            put_headers = {
                "Content-Type": "video/mp4",
                "Content-Length": str(len(chunk)),
                "Content-Range": f"bytes {start}-{end - 1}/{total_size}",
            }
            put_resp = await client.put(upload_url, headers=put_headers, content=chunk)
            if put_resp.status_code >= 400:
                raise RuntimeError(
                    f"Error subiendo chunk {idx + 1}/{total_chunks} a TikTok Inbox "
                    f"({put_resp.status_code}): {put_resp.text[:300]}"
                )

    return {
        "client_id": client_id or "default",
        "publish_id": publish_id,
        "mode": "INBOX_DRAFT",
        "size_bytes": total_size,
        "chunks_uploaded": total_chunks,
    }


@mcp.tool()
async def tiktok_organic_publish_status(
    publish_id: str,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Consulta el estado de procesamiento de un `publish_id` enviado al Inbox de TikTok."""
    data = await _tt_api_request(
        "POST",
        "post/publish/status/fetch/",
        client_id=client_id,
        json_body={"publish_id": publish_id.strip()},
    )
    return {"client_id": client_id or "default", "status": data}


@mcp.tool()
async def tiktok_organic_upload_from_manifest(
    manifest_path: str,
    deliverable_id: str | None = None,
    target_id: str = "tiktok",
    client_id: str | None = None,
) -> dict[str, Any]:
    """Valida `delivery_manifest.json` (SHA-256 + client_id) y sube el MP4 al Inbox de borradores de TikTok."""
    verified = load_and_verify_manifest_deliverable(
        manifest_path,
        deliverable_id=deliverable_id,
        target_id=None if deliverable_id else target_id,
        allowed_platforms=("tiktok",),
        expected_client_id=client_id,
    )
    eff_client = sanitize_client_id(client_id) or sanitize_client_id(verified["client_id"] or None)
    deliv = verified["deliverable"]
    if str(deliv.get("media_type") or "") != "video":
        raise ValueError(
            f"tiktok_organic_upload_from_manifest requiere un entregable de video (recibido: '{deliv.get('media_type')}')."
        )
    res = await tiktok_organic_upload_to_inbox(str(verified["file_path"]), client_id=eff_client)
    return {
        "client_id": eff_client or "default",
        "deliverable_id": deliv["id"],
        "target_id": deliv["target_id"],
        "upload": res,
        "copy": verified["copy"],
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
