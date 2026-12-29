from __future__ import annotations

import json
import re
import shutil
import sys
import uuid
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
    load_and_verify_manifest_carousel,
    load_and_verify_manifest_deliverable,
    load_profile_env,
    sanitize_client_id,
)

mcp = MCPServer("meta-organic")
_HTTP_TRANSPORT: httpx.AsyncBaseTransport | None = None


def _env_map(client_id: str | None = None) -> dict[str, str]:
    return load_profile_env(BASE_DIR, client_id)


def _graph_base(env: dict[str, str], *, video_host: bool = False) -> str:
    version = env.get("META_GRAPH_VERSION", "v22.0").strip() or "v22.0"
    host = "graph-video.facebook.com" if video_host else "graph.facebook.com"
    return f"https://{host}/{version}"


def _get_token(env: dict[str, str], client_id: str | None = None) -> str:
    token = env.get("META_ACCESS_TOKEN", "").strip()
    if not token:
        label = f".env.{client_id}" if client_id else ".env"
        raise ValueError(f"META_ACCESS_TOKEN no configurado en {BASE_DIR / label}.")
    return token


def _resolve_page_id(page_id: str | None, *, env: dict[str, str], client_id: str | None = None) -> str:
    pid = (page_id or env.get("META_PAGE_ID", "")).strip()
    if not pid:
        label = f".env.{client_id}" if client_id else ".env"
        raise ValueError(f"page_id requerido (o configura META_PAGE_ID en {BASE_DIR / label}).")
    return pid


def _resolve_ig_user_id(
    ig_user_id: str | None, *, env: dict[str, str], client_id: str | None = None
) -> str:
    uid = (ig_user_id or env.get("META_IG_USER_ID", "")).strip()
    if not uid:
        label = f".env.{client_id}" if client_id else ".env"
        raise ValueError(f"ig_user_id requerido (o configura META_IG_USER_ID en {BASE_DIR / label}).")
    return uid


def _resolve_public_media_url(
    media_url_or_path: str, *, env: dict[str, str]
) -> str:
    """Retorna URL HTTPS directa o usa el adaptador opcional de staging local si está configurado."""
    raw = media_url_or_path.strip()
    if raw.startswith("https://"):
        return raw
    if raw.startswith("http://"):
        raise ValueError("Instagram Graph API requiere estrictamente URLs HTTPS públicas (no http://).")

    local_file = Path(raw)
    if not local_file.is_file():
        raise FileNotFoundError(f"Archivo local no encontrado para staging: '{local_file}'.")

    staging_dir_raw = env.get("META_STAGING_DIR", "").strip()
    public_base = env.get("META_STAGING_PUBLIC_BASE_URL", "").strip().rstrip("/")
    if not staging_dir_raw or not public_base:
        raise ValueError(
            "Instagram Graph API exige una URL HTTPS pública. "
            "Pasa una URL https://... o configura META_STAGING_DIR y META_STAGING_PUBLIC_BASE_URL en .env."
        )
    if not public_base.startswith("https://"):
        raise ValueError("META_STAGING_PUBLIC_BASE_URL debe iniciar con 'https://'.")

    staging_dir = Path(staging_dir_raw).expanduser().resolve()
    staging_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^a-zA-Z0-9._-]+", "_", local_file.name).strip("_") or "asset"
    staged_name = f"{uuid.uuid4().hex[:12]}_{safe_name}"
    shutil.copy2(local_file, staging_dir / staged_name)
    return f"{public_base}/{staged_name}"


async def _graph_request(
    method: str,
    endpoint: str,
    *,
    client_id: str | None = None,
    video_host: bool = False,
    params: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    files: dict[str, Any] | None = None,
    timeout: float = 180.0,
) -> dict[str, Any]:
    cid = sanitize_client_id(client_id)
    env = _env_map(cid)
    token = _get_token(env, cid)
    url = f"{_graph_base(env, video_host=video_host)}/{endpoint.lstrip('/')}"
    headers = {"Authorization": f"Bearer {token}"}

    async with httpx.AsyncClient(timeout=timeout, transport=_HTTP_TRANSPORT) as client:
        resp = await client.request(
            method,
            url,
            params=dict(params or {}),
            headers=headers,
            data=data,
            files=files,
        )
    try:
        payload = resp.json()
    except Exception:
        payload = {"status_code": resp.status_code, "text": resp.text}

    if resp.status_code >= 400 or "error" in payload:
        err = payload.get("error", payload)
        raise RuntimeError(
            f"Meta Organic Graph API error ({resp.status_code}): {json.dumps(err, ensure_ascii=False)}"
        )
    return payload


@mcp.tool()
async def meta_organic_list_profiles() -> dict[str, Any]:
    """Lista los perfiles multi-cliente (`.env.<client_id>`) configurados localmente (sin secretos)."""
    return {
        "has_default_env": (BASE_DIR / ".env").is_file(),
        "client_profiles": list_client_profiles(BASE_DIR),
    }


@mcp.tool()
async def meta_organic_account_summary(
    page_id: str | None = None,
    ig_user_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Verifica el token, la Página de Facebook y la cuenta de Instagram Business asociada."""
    env = _env_map(client_id)
    pid = _resolve_page_id(page_id, env=env, client_id=client_id)
    page_info = await _graph_request(
        "GET",
        pid,
        client_id=client_id,
        params={"fields": "id,name,fan_count,instagram_business_account{id,username,followers_count}"},
    )
    ig_id = (ig_user_id or env.get("META_IG_USER_ID", "")).strip()
    ig_info = None
    if ig_id:
        ig_info = await _graph_request(
            "GET",
            ig_id,
            client_id=client_id,
            params={"fields": "id,username,followers_count,media_count"},
        )
    return {"client_id": client_id or "default", "page": page_info, "instagram": ig_info}


@mcp.tool()
async def fb_publish_photo(
    file_path: str,
    caption: str = "",
    published: bool = False,
    scheduled_publish_time: int | None = None,
    page_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Sube una imagen local a Facebook Page (por defecto `published=False`, borrador seguro)."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Imagen no encontrada: '{path}'.")
    env = _env_map(client_id)
    pid = _resolve_page_id(page_id, env=env, client_id=client_id)
    data: dict[str, Any] = {
        "caption": caption,
        "published": "true" if published else "false",
    }
    if scheduled_publish_time is not None:
        data["published"] = "false"
        data["scheduled_publish_time"] = str(int(scheduled_publish_time))
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    with path.open("rb") as fh:
        return await _graph_request(
            "POST",
            f"{pid}/photos",
            client_id=client_id,
            data=data,
            files={"source": (path.name, fh, mime)},
        )


@mcp.tool()
async def fb_publish_video(
    file_path: str,
    title: str = "",
    description: str = "",
    published: bool = False,
    scheduled_publish_time: int | None = None,
    page_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Sube un video MP4 local a Facebook Page (por defecto `published=False`, borrador seguro)."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Video no encontrado: '{path}'.")
    env = _env_map(client_id)
    pid = _resolve_page_id(page_id, env=env, client_id=client_id)
    data: dict[str, Any] = {
        "title": title or path.stem,
        "description": description,
        "published": "true" if published else "false",
    }
    if scheduled_publish_time is not None:
        data["published"] = "false"
        data["scheduled_publish_time"] = str(int(scheduled_publish_time))
    with path.open("rb") as fh:
        return await _graph_request(
            "POST",
            f"{pid}/videos",
            client_id=client_id,
            video_host=True,
            data=data,
            files={"source": (path.name, fh, "video/mp4")},
            timeout=300.0,
        )


@mcp.tool()
async def ig_create_media_container(
    media_url_or_path: str,
    media_type: str = "REELS",
    caption: str = "",
    cover_url_or_path: str | None = None,
    is_carousel_item: bool = False,
    ig_user_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Paso 1 seguro en Instagram: crea un contenedor de media (IMAGE o REELS) sin publicarlo todavía."""
    env = _env_map(client_id)
    uid = _resolve_ig_user_id(ig_user_id, env=env, client_id=client_id)
    m_type = media_type.upper().strip()
    if m_type not in {"IMAGE", "REELS"}:
        raise ValueError("media_type debe ser IMAGE o REELS.")

    public_url = _resolve_public_media_url(media_url_or_path, env=env)
    data: dict[str, Any] = {}
    if m_type == "IMAGE":
        data["image_url"] = public_url
    else:
        data["media_type"] = "REELS"
        data["video_url"] = public_url
        if cover_url_or_path:
            data["cover_url"] = _resolve_public_media_url(cover_url_or_path, env=env)

    if is_carousel_item:
        data["is_carousel_item"] = "true"
    elif caption:
        data["caption"] = caption

    res = await _graph_request("POST", f"{uid}/media", client_id=client_id, data=data)
    return {
        "client_id": client_id or "default",
        "container_id": res.get("id"),
        "media_type": m_type,
        "staged_url": public_url,
        "published": False,
    }


@mcp.tool()
async def ig_create_carousel_container(
    children_container_ids: list[str],
    caption: str = "",
    ig_user_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Paso 1B seguro en Instagram: agrupa contenedores hijos en un carrusel (2..10 items) sin publicar."""
    if len(children_container_ids) < 2 or len(children_container_ids) > 10:
        raise ValueError("Un carrusel de Instagram requiere entre 2 y 10 contenedores hijos.")
    env = _env_map(client_id)
    uid = _resolve_ig_user_id(ig_user_id, env=env, client_id=client_id)
    data: dict[str, Any] = {
        "media_type": "CAROUSEL",
        "children": ",".join(c.strip() for c in children_container_ids),
    }
    if caption:
        data["caption"] = caption
    res = await _graph_request("POST", f"{uid}/media", client_id=client_id, data=data)
    return {
        "client_id": client_id or "default",
        "carousel_container_id": res.get("id"),
        "children_count": len(children_container_ids),
        "published": False,
    }


@mcp.tool()
async def ig_container_status(
    container_id: str,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Consulta el estado de procesamiento (`FINISHED`, `IN_PROGRESS`, `ERROR`) de un contenedor IG."""
    return await _graph_request(
        "GET",
        container_id,
        client_id=client_id,
        params={"fields": "id,status_code,status"},
    )


@mcp.tool()
async def ig_publish_container(
    creation_id: str,
    ig_user_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Paso 2 explícito: publica en Instagram un contenedor previamente creado y verificado."""
    env = _env_map(client_id)
    uid = _resolve_ig_user_id(ig_user_id, env=env, client_id=client_id)
    return await _graph_request(
        "POST",
        f"{uid}/media_publish",
        client_id=client_id,
        data={"creation_id": creation_id.strip()},
    )


@mcp.tool()
async def meta_organic_draft_from_manifest(
    manifest_path: str,
    deliverable_id: str | None = None,
    target_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Valida `delivery_manifest.json` y crea un borrador seguro (FB `published=False` o contenedor IG)."""
    verified = load_and_verify_manifest_deliverable(
        manifest_path,
        deliverable_id=deliverable_id,
        target_id=target_id,
        allowed_platforms=("instagram", "facebook"),
        expected_client_id=client_id,
    )
    eff_client = sanitize_client_id(client_id) or sanitize_client_id(verified["client_id"] or None)
    deliv = verified["deliverable"]
    platform = str(deliv.get("platform") or "").lower()
    media_type = str(deliv.get("media_type") or "video").lower()
    copy_block: dict[str, Any] = verified["copy"]
    hashtags = " ".join(copy_block.get("hashtags") or ())
    full_caption = "\n\n".join(p for p in [copy_block.get("caption", ""), hashtags] if p).strip()

    if platform == "facebook":
        if media_type == "image":
            res = await fb_publish_photo(
                str(verified["file_path"]),
                caption=full_caption,
                published=False,
                client_id=eff_client,
            )
        else:
            res = await fb_publish_video(
                str(verified["file_path"]),
                title=copy_block.get("title") or verified["project_slug"],
                description=full_caption,
                published=False,
                client_id=eff_client,
            )
        return {
            "client_id": eff_client or "default",
            "platform": "facebook",
            "deliverable_id": deliv["id"],
            "published": False,
            "result": res,
        }

    # Instagram: crea contenedor sin publicar (requiere ig_publish_container explícito)
    ig_type = "IMAGE" if media_type == "image" else "REELS"
    container = await ig_create_media_container(
        str(verified["file_path"]),
        media_type=ig_type,
        caption=full_caption,
        cover_url_or_path=str(verified["thumbnail_path"]) if verified["thumbnail_path"] else None,
        client_id=eff_client,
    )
    return {
        "client_id": eff_client or "default",
        "platform": "instagram",
        "deliverable_id": deliv["id"],
        "published": False,
        "container": container,
    }


@mcp.tool()
async def ig_carousel_draft_from_manifest(
    manifest_path: str,
    target_id: str = "instagram_feed",
    client_id: str | None = None,
) -> dict[str, Any]:
    """Valida todos los slides de un carrusel en `delivery_manifest.json` y crea el contenedor CAROUSEL sin publicar."""
    verified = load_and_verify_manifest_carousel(
        manifest_path,
        target_id=target_id,
        expected_client_id=client_id,
    )
    eff_client = sanitize_client_id(client_id) or sanitize_client_id(verified["client_id"] or None)
    copy_block: dict[str, Any] = verified["copy"]
    hashtags = " ".join(copy_block.get("hashtags") or ())
    full_caption = "\n\n".join(p for p in [copy_block.get("caption", ""), hashtags] if p).strip()

    child_ids: list[str] = []
    for entry in verified["slides"]:
        c_res = await ig_create_media_container(
            str(entry["file_path"]),
            media_type="IMAGE",
            is_carousel_item=True,
            client_id=eff_client,
        )
        child_ids.append(str(c_res["container_id"]))

    carousel_res = await ig_create_carousel_container(
        child_ids,
        caption=full_caption,
        client_id=eff_client,
    )
    return {
        "client_id": eff_client or "default",
        "target_id": target_id,
        "children_container_ids": child_ids,
        "carousel": carousel_res,
        "published": False,
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
