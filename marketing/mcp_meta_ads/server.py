from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

GRAPH_VERSION = os.getenv("META_GRAPH_VERSION", "v22.0").strip() or "v22.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_VERSION}"

mcp = MCPServer("meta-ads")


def _get_token() -> str:
    load_dotenv(BASE_DIR / ".env", override=True)
    token = os.getenv("META_ACCESS_TOKEN", "").strip()
    if not token:
        raise ValueError(
            "META_ACCESS_TOKEN no configurado. Agrégalo en "
            f"{BASE_DIR / '.env'} antes de usar este servidor MCP."
        )
    return token


def _resolve_account(ad_account_id: str | None = None) -> str:
    load_dotenv(BASE_DIR / ".env", override=True)
    acc = (ad_account_id or os.getenv("META_AD_ACCOUNT_ID", "")).strip()
    if not acc:
        raise ValueError("ad_account_id requerido (o configura META_AD_ACCOUNT_ID en .env).")
    return acc if acc.startswith("act_") else f"act_{acc}"


async def _graph_request(
    method: str,
    endpoint: str,
    *,
    params: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    files: dict[str, Any] | None = None,
    timeout: float = 120.0,
) -> dict[str, Any]:
    token = _get_token()
    url = f"{GRAPH_BASE}/{endpoint.lstrip('/')}"
    req_params = dict(params or {})
    headers = {"Authorization": f"Bearer {token}"}

    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.request(
            method,
            url,
            params=req_params,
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
        raise RuntimeError(f"Meta Graph API error ({resp.status_code}): {json.dumps(err, ensure_ascii=False)}")
    return payload


@mcp.tool()
async def meta_account_summary(ad_account_id: str | None = None) -> dict[str, Any]:
    """Verifica el token, la cuenta publicitaria y las páginas de Facebook/Instagram conectadas."""
    acc = _resolve_account(ad_account_id)
    account = await _graph_request(
        "GET",
        acc,
        params={"fields": "id,name,account_status,currency,timezone_name,amount_spent"},
    )
    pages = await _graph_request(
        "GET",
        "me/accounts",
        params={"fields": "id,name,instagram_business_account{id,username}"},
    )
    return {"account": account, "pages": pages.get("data", [])}


@mcp.tool()
async def meta_list_campaigns(
    ad_account_id: str | None = None,
    limit: int = 25,
) -> list[dict[str, Any]]:
    """Lista las campañas de la cuenta publicitaria."""
    acc = _resolve_account(ad_account_id)
    res = await _graph_request(
        "GET",
        f"{acc}/campaigns",
        params={
            "fields": "id,name,status,effective_status,objective,daily_budget,lifetime_budget,created_time",
            "limit": limit,
        },
    )
    return res.get("data", [])


@mcp.tool()
async def meta_create_campaign(
    name: str,
    objective: str = "OUTCOME_TRAFFIC",
    daily_budget_usd: float | None = None,
    status: str = "PAUSED",
    special_ad_categories: list[str] | None = None,
    ad_account_id: str | None = None,
) -> dict[str, Any]:
    """Crea una campaña en Meta Ads (PAUSED por defecto para evitar gasto accidental).

    Objetivos válidos: OUTCOME_TRAFFIC, OUTCOME_ENGAGEMENT, OUTCOME_LEADS,
    OUTCOME_SALES, OUTCOME_AWARENESS, OUTCOME_APP_PROMOTION.
    """
    acc = _resolve_account(ad_account_id)
    data: dict[str, Any] = {
        "name": name,
        "objective": objective,
        "status": status,
        "special_ad_categories": json.dumps(special_ad_categories or []),
        "is_adset_budget_sharing_enabled": "false",
    }
    if daily_budget_usd is not None:
        data["daily_budget"] = str(int(round(daily_budget_usd * 100)))
    return await _graph_request("POST", f"{acc}/campaigns", data=data)


@mcp.tool()
async def meta_list_adsets(
    campaign_id: str | None = None,
    ad_account_id: str | None = None,
    limit: int = 25,
) -> list[dict[str, Any]]:
    """Lista conjuntos de anuncios por campaña o por cuenta."""
    target = campaign_id if campaign_id else _resolve_account(ad_account_id)
    res = await _graph_request(
        "GET",
        f"{target}/adsets",
        params={
            "fields": "id,name,campaign_id,status,effective_status,daily_budget,optimization_goal,billing_event,targeting",
            "limit": limit,
        },
    )
    return res.get("data", [])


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
) -> dict[str, Any]:
    """Crea un conjunto de anuncios con segmentación por radio geográfico y edad (PAUSED por defecto)."""
    acc = _resolve_account(ad_account_id)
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
        "targeting_automation": {
            "advantage_audience": 1 if advantage_audience else 0
        },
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
    return await _graph_request("POST", f"{acc}/adsets", data=data)


@mcp.tool()
async def meta_upload_video(
    file_path: str,
    title: str | None = None,
    ad_account_id: str | None = None,
) -> dict[str, Any]:
    """Sube un archivo MP4 local a la biblioteca de videos de la cuenta publicitaria."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Video no encontrado: {path}")
    acc = _resolve_account(ad_account_id)
    data = {"title": title or path.stem}
    with path.open("rb") as fh:
        files = {"source": (path.name, fh, "video/mp4")}
        return await _graph_request(
            "POST",
            f"{acc}/advideos",
            data=data,
            files=files,
            timeout=300.0,
        )


@mcp.tool()
async def meta_upload_image(
    file_path: str,
    ad_account_id: str | None = None,
) -> dict[str, Any]:
    """Sube una imagen local (PNG/JPG) y retorna su image_hash para creatividades/miniaturas."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Imagen no encontrada: {path}")
    acc = _resolve_account(ad_account_id)
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    with path.open("rb") as fh:
        files = {"filename": (path.name, fh, mime)}
        return await _graph_request("POST", f"{acc}/adimages", files=files, timeout=120.0)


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
) -> dict[str, Any]:
    """Crea la creatividad de video + el anuncio vinculado al conjunto (PAUSED por defecto)."""
    acc = _resolve_account(ad_account_id)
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
    ig_id = (instagram_actor_id or os.getenv("META_IG_ACTOR_ID", "")).strip()
    if ig_id:
        story_spec["instagram_user_id"] = ig_id

    creative = await _graph_request(
        "POST",
        f"{acc}/adcreatives",
        data={
            "name": f"{ad_name} - Creative",
            "object_story_spec": json.dumps(story_spec),
        },
    )
    ad = await _graph_request(
        "POST",
        f"{acc}/ads",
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
) -> dict[str, Any]:
    """Cambia el estado de una campaña, conjunto o anuncio (ACTIVE, PAUSED, ARCHIVED)."""
    st = status.upper().strip()
    if st not in {"ACTIVE", "PAUSED", "ARCHIVED"}:
        raise ValueError("status debe ser ACTIVE, PAUSED o ARCHIVED.")
    return await _graph_request("POST", object_id, data={"status": st})


@mcp.tool()
async def meta_get_insights(
    object_id: str | None = None,
    date_preset: str = "last_7d",
    level: str = "campaign",
) -> list[dict[str, Any]]:
    """Consulta métricas de rendimiento (gasto, impresiones, alcance, clics, CTR, CPC)."""
    target = object_id or _resolve_account()
    res = await _graph_request(
        "GET",
        f"{target}/insights",
        params={
            "fields": "campaign_name,adset_name,ad_name,impressions,reach,clicks,ctr,cpc,spend,actions",
            "date_preset": date_preset,
            "level": level,
        },
    )
    return res.get("data", [])


if __name__ == "__main__":
    mcp.run(transport="stdio")
