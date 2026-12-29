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
    compact_records,
    list_client_profiles,
    load_and_verify_manifest_deliverable,
    load_profile_env,
    sanitize_client_id,
)

mcp = MCPServer("meta-ads")
_HTTP_TRANSPORT: httpx.AsyncBaseTransport | None = None


def _env_map(client_id: str | None = None) -> dict[str, str]:
    return load_profile_env(BASE_DIR, client_id)


def _graph_base(env: dict[str, str]) -> str:
    version = env.get("META_GRAPH_VERSION", "v22.0").strip() or "v22.0"
    return f"https://graph.facebook.com/{version}"


def _get_token(env: dict[str, str], client_id: str | None = None) -> str:
    token = env.get("META_ACCESS_TOKEN", "").strip()
    if not token:
        label = f".env.{client_id}" if client_id else ".env"
        raise ValueError(f"META_ACCESS_TOKEN no configurado en {BASE_DIR / label}.")
    return token


def _resolve_account(ad_account_id: str | None = None, *, env: dict[str, str]) -> str:
    acc = (ad_account_id or env.get("META_AD_ACCOUNT_ID", "")).strip()
    if not acc:
        raise ValueError("ad_account_id requerido (o configura META_AD_ACCOUNT_ID en .env).")
    return acc if acc.startswith("act_") else f"act_{acc}"


async def _graph_request(
    method: str,
    endpoint: str,
    *,
    client_id: str | None = None,
    params: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    files: dict[str, Any] | None = None,
    timeout: float = 120.0,
) -> dict[str, Any]:
    cid = sanitize_client_id(client_id)
    env = _env_map(cid)
    token = _get_token(env, cid)
    url = f"{_graph_base(env)}/{endpoint.lstrip('/')}"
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
            f"Meta Graph API error ({resp.status_code}): {json.dumps(err, ensure_ascii=False)}"
        )
    return payload


@mcp.tool()
async def meta_list_profiles() -> dict[str, Any]:
    """Lista los perfiles multi-cliente (`.env.<client_id>`) configurados localmente (sin exponer secretos)."""
    return {
        "has_default_env": (BASE_DIR / ".env").is_file(),
        "client_profiles": list_client_profiles(BASE_DIR),
    }


@mcp.tool()
async def meta_account_summary(
    ad_account_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Verifica el token, la cuenta publicitaria y las páginas de Facebook/Instagram conectadas."""
    env = _env_map(client_id)
    acc = _resolve_account(ad_account_id, env=env)
    account = await _graph_request(
        "GET",
        acc,
        client_id=client_id,
        params={"fields": "id,name,account_status,currency,timezone_name,amount_spent"},
    )
    pages = await _graph_request(
        "GET",
        "me/accounts",
        client_id=client_id,
        params={"fields": "id,name,instagram_business_account{id,username}"},
    )
    return {"client_id": client_id or "default", "account": account, "pages": pages.get("data", [])}


@mcp.tool()
async def meta_list_campaigns(
    ad_account_id: str | None = None,
    limit: int = 25,
    client_id: str | None = None,
) -> list[dict[str, Any]]:
    """Lista las campañas de la cuenta publicitaria."""
    env = _env_map(client_id)
    acc = _resolve_account(ad_account_id, env=env)
    res = await _graph_request(
        "GET",
        f"{acc}/campaigns",
        client_id=client_id,
        params={
            "fields": "id,name,status,effective_status,objective,daily_budget,lifetime_budget,created_time",
            "limit": limit,
        },
    )
    return compact_records(res.get("data", []), max_items=limit)


@mcp.tool()
async def meta_create_campaign(
    name: str,
    objective: str = "OUTCOME_TRAFFIC",
    daily_budget_usd: float | None = None,
    status: str = "PAUSED",
    special_ad_categories: list[str] | None = None,
    ad_account_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Crea una campaña en Meta Ads (PAUSED por defecto para evitar gasto accidental).

    Objetivos válidos: OUTCOME_TRAFFIC, OUTCOME_ENGAGEMENT, OUTCOME_LEADS,
    OUTCOME_SALES, OUTCOME_AWARENESS, OUTCOME_APP_PROMOTION.
    """
    env = _env_map(client_id)
    acc = _resolve_account(ad_account_id, env=env)
    data: dict[str, Any] = {
        "name": name,
        "objective": objective,
        "status": status,
        "special_ad_categories": json.dumps(special_ad_categories or []),
        "is_adset_budget_sharing_enabled": "false",
    }
    if daily_budget_usd is not None:
        data["daily_budget"] = str(int(round(daily_budget_usd * 100)))
    return await _graph_request("POST", f"{acc}/campaigns", client_id=client_id, data=data)


@mcp.tool()
async def meta_list_adsets(
    campaign_id: str | None = None,
    ad_account_id: str | None = None,
    limit: int = 25,
    client_id: str | None = None,
) -> list[dict[str, Any]]:
    """Lista conjuntos de anuncios por campaña o por cuenta."""
    env = _env_map(client_id)
    target = campaign_id if campaign_id else _resolve_account(ad_account_id, env=env)
    res = await _graph_request(
        "GET",
        f"{target}/adsets",
        client_id=client_id,
        params={
            "fields": "id,name,campaign_id,status,effective_status,daily_budget,optimization_goal,billing_event,targeting",
            "limit": limit,
        },
    )
    return compact_records(res.get("data", []), max_items=limit)


@mcp.tool()
async def meta_create_adset(
    campaign_id: str,
    name: str,
    latitude: float,
    longitude: float,
    daily_budget_usd: float = 1.0,
    radius_km: int = 10,
    age_min: int = 18,
    age_max: int = 65,
    optimization_goal: str = "LANDING_PAGE_VIEWS",
    billing_event: str = "IMPRESSIONS",
    bid_strategy: str = "LOWEST_COST_WITHOUT_CAP",
    publisher_platforms: list[str] | None = None,
    advantage_audience: bool = False,
    status: str = "PAUSED",
    ad_account_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Crea un conjunto de anuncios con segmentación por radio geográfico y edad (PAUSED por defecto)."""
    env = _env_map(client_id)
    acc = _resolve_account(ad_account_id, env=env)
    targeting: dict[str, Any] = {
        "geo_locations": {
            "custom_locations": [
                {
                    "latitude": latitude,
                    "longitude": longitude,
                    "radius": radius_km,
                    "distance_unit": "kilometer",
                }
            ]
        },
        "age_min": age_min,
        "age_max": age_max,
        "targeting_automation": {"advantage_audience": 1 if advantage_audience else 0},
    }
    if publisher_platforms:
        targeting["publisher_platforms"] = publisher_platforms

    data: dict[str, Any] = {
        "campaign_id": campaign_id,
        "name": name,
        "daily_budget": str(int(round(daily_budget_usd * 100))),
        "billing_event": billing_event,
        "optimization_goal": optimization_goal,
        "bid_strategy": bid_strategy,
        "targeting": json.dumps(targeting),
        "status": status,
    }
    return await _graph_request("POST", f"{acc}/adsets", client_id=client_id, data=data)


@mcp.tool()
async def meta_upload_video(
    file_path: str,
    title: str | None = None,
    ad_account_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Sube un archivo MP4 local a la biblioteca de videos de la cuenta publicitaria."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Video no encontrado: {path}")
    env = _env_map(client_id)
    acc = _resolve_account(ad_account_id, env=env)
    data = {"title": title or path.stem}
    with path.open("rb") as fh:
        files = {"source": (path.name, fh, "video/mp4")}
        return await _graph_request(
            "POST",
            f"{acc}/advideos",
            client_id=client_id,
            data=data,
            files=files,
            timeout=300.0,
        )


@mcp.tool()
async def meta_upload_image(
    file_path: str,
    ad_account_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Sube una imagen local (PNG/JPG) y retorna su image_hash para creatividades/miniaturas."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Imagen no encontrada: {path}")
    env = _env_map(client_id)
    acc = _resolve_account(ad_account_id, env=env)
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    with path.open("rb") as fh:
        files = {"filename": (path.name, fh, mime)}
        return await _graph_request(
            "POST",
            f"{acc}/adimages",
            client_id=client_id,
            files=files,
            timeout=120.0,
        )


@mcp.tool()
async def meta_upload_from_manifest(
    manifest_path: str,
    deliverable_id: str | None = None,
    target_id: str | None = None,
    ad_account_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Valida `delivery_manifest.json` (SHA-256 + client_id + preflight) y sube video/imagen + portada a Meta Ads."""
    verified = load_and_verify_manifest_deliverable(
        manifest_path,
        deliverable_id=deliverable_id,
        target_id=target_id,
        allowed_platforms=("instagram", "facebook"),
        expected_client_id=client_id,
    )
    eff_client = sanitize_client_id(client_id) or sanitize_client_id(verified["client_id"] or None)
    deliv = verified["deliverable"]
    media_type = str(deliv.get("media_type") or "video")
    file_path: Path = verified["file_path"]
    copy_block: dict[str, Any] = verified["copy"]

    if media_type == "image":
        upload_res = await meta_upload_image(
            str(file_path), ad_account_id=ad_account_id, client_id=eff_client
        )
        thumb_res = None
    else:
        upload_res = await meta_upload_video(
            str(file_path),
            title=copy_block.get("title") or verified["project_slug"],
            ad_account_id=ad_account_id,
            client_id=eff_client,
        )
        thumb_res = None
        if verified["thumbnail_path"] is not None:
            thumb_res = await meta_upload_image(
                str(verified["thumbnail_path"]),
                ad_account_id=ad_account_id,
                client_id=eff_client,
            )

    return {
        "client_id": eff_client or "default",
        "deliverable_id": deliv["id"],
        "target_id": deliv["target_id"],
        "media_type": media_type,
        "upload": upload_res,
        "thumbnail_upload": thumb_res,
        "copy": copy_block,
    }


@mcp.tool()
async def meta_create_video_ad(
    adset_id: str,
    ad_name: str,
    video_id: str,
    page_id: str,
    primary_text: str,
    headline: str,
    link_url: str,
    thumbnail_image_hash: str | None = None,
    description: str = "",
    call_to_action: str = "ORDER_NOW",
    instagram_actor_id: str | None = None,
    status: str = "PAUSED",
    ad_account_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Crea la creatividad de video + el anuncio vinculado al conjunto (PAUSED por defecto)."""
    env = _env_map(client_id)
    acc = _resolve_account(ad_account_id, env=env)
    video_data: dict[str, Any] = {
        "video_id": video_id,
        "message": primary_text,
        "title": headline,
        "link_description": description,
        "call_to_action": {
            "type": call_to_action,
            "value": {"link": link_url},
        },
    }
    if thumbnail_image_hash:
        video_data["image_hash"] = thumbnail_image_hash

    story_spec: dict[str, Any] = {
        "page_id": page_id,
        "video_data": video_data,
    }
    ig_id = (instagram_actor_id or env.get("META_IG_ACTOR_ID", "")).strip()
    if ig_id:
        story_spec["instagram_user_id"] = ig_id

    creative = await _graph_request(
        "POST",
        f"{acc}/adcreatives",
        client_id=client_id,
        data={
            "name": f"{ad_name} - Creative",
            "object_story_spec": json.dumps(story_spec),
        },
    )
    ad = await _graph_request(
        "POST",
        f"{acc}/ads",
        client_id=client_id,
        data={
            "name": ad_name,
            "adset_id": adset_id,
            "creative": json.dumps({"creative_id": creative["id"]}),
            "status": status,
        },
    )
    return {"creative": creative, "ad": ad}


@mcp.tool()
async def meta_update_status(
    object_id: str,
    status: str,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Cambia el estado de una campaña, conjunto o anuncio (ACTIVE, PAUSED, ARCHIVED)."""
    st = status.upper().strip()
    if st not in {"ACTIVE", "PAUSED", "ARCHIVED"}:
        raise ValueError("status debe ser ACTIVE, PAUSED o ARCHIVED.")
    return await _graph_request("POST", object_id, client_id=client_id, data={"status": st})


@mcp.tool()
async def meta_get_insights(
    object_id: str | None = None,
    date_preset: str = "last_7d",
    level: str = "campaign",
    limit: int = 25,
    client_id: str | None = None,
) -> list[dict[str, Any]] | dict[str, Any]:
    """Consulta métricas de rendimiento (gasto, impresiones, alcance, clics, CTR, CPC)."""
    env = _env_map(client_id)
    target = object_id or _resolve_account(env=env)
    res = await _graph_request(
        "GET",
        f"{target}/insights",
        client_id=client_id,
        params={
            "fields": "campaign_name,adset_name,ad_name,impressions,reach,clicks,ctr,cpc,spend,actions",
            "date_preset": date_preset,
            "level": level,
        },
    )
    return compact_records(res.get("data", []), max_items=limit)


if __name__ == "__main__":
    mcp.run(transport="stdio")
