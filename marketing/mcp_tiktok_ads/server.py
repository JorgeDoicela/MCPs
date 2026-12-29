from __future__ import annotations

import hashlib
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
    strip_empty_fields,
)

API_BASE = "https://business-api.tiktok.com/open_api/v1.3"

mcp = MCPServer("tiktok-ads")
_HTTP_TRANSPORT: httpx.AsyncBaseTransport | None = None


def _env_map(client_id: str | None = None) -> dict[str, str]:
    return load_profile_env(BASE_DIR, client_id)


def _get_token(env: dict[str, str], client_id: str | None = None) -> str:
    token = env.get("TIKTOK_ACCESS_TOKEN", "").strip()
    if not token:
        label = f".env.{client_id}" if client_id else ".env"
        raise ValueError(f"Falta TIKTOK_ACCESS_TOKEN en {BASE_DIR / label}.")
    return token


def _resolve_advertiser(
    advertiser_id: str | None = None,
    *,
    env: dict[str, str],
    client_id: str | None = None,
) -> str:
    adv = (advertiser_id or env.get("TIKTOK_ADVERTISER_ID", "")).strip()
    if not adv:
        label = f".env.{client_id}" if client_id else ".env"
        raise ValueError(f"advertiser_id requerido (o configura TIKTOK_ADVERTISER_ID en {BASE_DIR / label}).")
    return adv


async def _tt_request(
    method: str,
    endpoint: str,
    *,
    client_id: str | None = None,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    files: dict[str, Any] | None = None,
    timeout: float = 120.0,
) -> dict[str, Any]:
    cid = sanitize_client_id(client_id)
    env = _env_map(cid)
    headers = {"Access-Token": _get_token(env, cid)}
    if json_body is not None:
        headers["Content-Type"] = "application/json"

    url = f"{API_BASE}/{endpoint.lstrip('/')}"
    async with httpx.AsyncClient(timeout=timeout, transport=_HTTP_TRANSPORT) as client:
        resp = await client.request(
            method,
            url,
            headers=headers,
            params=params,
            json=json_body,
            data=data,
            files=files,
        )
    try:
        payload = resp.json()
    except Exception:
        payload = {"status_code": resp.status_code, "text": resp.text}

    if resp.status_code >= 400 or payload.get("code", 0) != 0:
        raise RuntimeError(
            f"TikTok Marketing API error ({resp.status_code}): {json.dumps(payload, ensure_ascii=False)}"
        )
    return payload.get("data", payload)


@mcp.tool()
async def tiktok_list_profiles() -> dict[str, Any]:
    """Lista los perfiles multi-cliente (`.env.<client_id>`) configurados localmente (sin exponer secretos)."""
    return {
        "has_default_env": (BASE_DIR / ".env").is_file(),
        "client_profiles": list_client_profiles(BASE_DIR),
    }


@mcp.tool()
async def tiktok_account_summary(
    advertiser_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Verifica el token y devuelve la información de la cuenta publicitaria de TikTok Ads."""
    env = _env_map(client_id)
    adv = _resolve_advertiser(advertiser_id, env=env, client_id=client_id)
    return await _tt_request(
        "GET",
        "advertiser/info/",
        client_id=client_id,
        params={"advertiser_ids": json.dumps([adv])},
    )


@mcp.tool()
async def tiktok_list_campaigns(
    advertiser_id: str | None = None,
    page_size: int = 20,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Lista las campañas de la cuenta de TikTok Ads."""
    env = _env_map(client_id)
    adv = _resolve_advertiser(advertiser_id, env=env, client_id=client_id)
    res = await _tt_request(
        "GET",
        "campaign/get/",
        client_id=client_id,
        params={"advertiser_id": adv, "page_size": page_size},
    )
    return strip_empty_fields(res)


@mcp.tool()
async def tiktok_create_campaign(
    campaign_name: str,
    objective_type: str = "TRAFFIC",
    budget_usd: float | None = None,
    operation_status: str = "DISABLE",
    advertiser_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Crea una campaña en TikTok Ads (DISABLE / pausada por defecto para evitar gasto accidental).

    objective_type válidos: TRAFFIC, REACH, VIDEO_VIEWS, WEB_CONVERSIONS, LEAD_GENERATION.
    """
    env = _env_map(client_id)
    adv = _resolve_advertiser(advertiser_id, env=env, client_id=client_id)
    body: dict[str, Any] = {
        "advertiser_id": adv,
        "campaign_name": campaign_name,
        "objective_type": objective_type.upper(),
        "budget_mode": "BUDGET_MODE_DAY" if budget_usd else "BUDGET_MODE_INFINITE",
        "operation_status": operation_status.upper(),
    }
    if budget_usd is not None:
        body["budget"] = round(float(budget_usd), 2)
    return await _tt_request("POST", "campaign/create/", client_id=client_id, json_body=body)


@mcp.tool()
async def tiktok_create_adgroup(
    campaign_id: str,
    adgroup_name: str,
    location_ids: list[str],
    daily_budget_usd: float = 20.0,
    age_groups: list[str] | None = None,
    optimization_goal: str = "CLICK",
    billing_event: str = "CPC",
    operation_status: str = "DISABLE",
    advertiser_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Crea un grupo de anuncios en TikTok Ads (DISABLE por defecto).

    Nota: TikTok exige presupuesto mínimo diario (usualmente $20 USD en cuentas estándar).
    Debes pasar location_ids (IDs de ubicación de TikTok Ads, ej. país o ciudad).
    """
    env = _env_map(client_id)
    adv = _resolve_advertiser(advertiser_id, env=env, client_id=client_id)
    body: dict[str, Any] = {
        "advertiser_id": adv,
        "campaign_id": campaign_id,
        "adgroup_name": adgroup_name,
        "placement_type": "PLACEMENT_TYPE_NORMAL",
        "placements": ["PLACEMENT_TIKTOK"],
        "location_ids": location_ids,
        "age_groups": age_groups or ["AGE_18_24", "AGE_25_34", "AGE_35_44", "AGE_45_54"],
        "budget_mode": "BUDGET_MODE_DAY",
        "budget": round(float(daily_budget_usd), 2),
        "schedule_type": "SCHEDULE_FROM_NOW",
        "optimization_goal": optimization_goal.upper(),
        "billing_event": billing_event.upper(),
        "bid_type": "BID_TYPE_NO_BID",
        "operation_status": operation_status.upper(),
    }
    return await _tt_request("POST", "adgroup/create/", client_id=client_id, json_body=body)


@mcp.tool()
async def tiktok_upload_video(
    file_path: str,
    advertiser_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Sube un video MP4 local a la biblioteca de TikTok Ads y devuelve su video_id."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Video no encontrado: {path}")
    env = _env_map(client_id)
    adv = _resolve_advertiser(advertiser_id, env=env, client_id=client_id)
    raw = path.read_bytes()
    signature = hashlib.md5(raw, usedforsecurity=False).hexdigest()
    data = {
        "advertiser_id": adv,
        "upload_type": "UPLOAD_BY_FILE",
        "video_signature": signature,
        "file_name": path.name,
    }
    files = {"video_file": (path.name, raw, "video/mp4")}
    return await _tt_request(
        "POST",
        "file/video/ad/upload/",
        client_id=client_id,
        data=data,
        files=files,
        timeout=300.0,
    )


@mcp.tool()
async def tiktok_upload_from_manifest(
    manifest_path: str,
    deliverable_id: str | None = None,
    target_id: str = "tiktok",
    advertiser_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Valida `delivery_manifest.json` (SHA-256 + client_id + preflight) y sube el video MP4 a TikTok Ads."""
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
            f"tiktok_upload_from_manifest requiere un entregable de video (recibido: '{deliv.get('media_type')}')."
        )
    upload_res = await tiktok_upload_video(
        str(verified["file_path"]),
        advertiser_id=advertiser_id,
        client_id=eff_client,
    )
    return {
        "client_id": eff_client or "default",
        "deliverable_id": deliv["id"],
        "target_id": deliv["target_id"],
        "upload": upload_res,
        "copy": verified["copy"],
    }


@mcp.tool()
async def tiktok_authorize_spark_ad(
    auth_code: str,
    advertiser_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Autoriza un video orgánico de otra cuenta (ej. @cliente_ejemplo) usando su código Spark Ads."""
    env = _env_map(client_id)
    adv = _resolve_advertiser(advertiser_id, env=env, client_id=client_id)
    return await _tt_request(
        "POST",
        "tt_video/authorize/",
        client_id=client_id,
        json_body={"advertiser_id": adv, "auth_code": auth_code.strip()},
    )


@mcp.tool()
async def tiktok_create_ad(
    adgroup_id: str,
    ad_name: str,
    ad_text: str,
    landing_page_url: str,
    video_id: str | None = None,
    tiktok_item_id: str | None = None,
    identity_id: str | None = None,
    identity_type: str = "TT_USER",
    call_to_action: str = "ORDER_NOW",
    operation_status: str = "DISABLE",
    advertiser_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Crea un anuncio de video estándar (video_id) o Spark Ad (tiktok_item_id) en DISABLE por defecto."""
    env = _env_map(client_id)
    adv = _resolve_advertiser(advertiser_id, env=env, client_id=client_id)
    if not video_id and not tiktok_item_id:
        raise ValueError("Debes indicar video_id (anuncio estándar) o tiktok_item_id (Spark Ad).")

    creative: dict[str, Any] = {
        "ad_name": ad_name,
        "ad_format": "SINGLE_VIDEO",
        "ad_text": ad_text,
        "landing_page_url": landing_page_url,
        "call_to_action": call_to_action.upper(),
        "operation_status": operation_status.upper(),
    }
    if tiktok_item_id:
        creative["tiktok_item_id"] = tiktok_item_id
        creative["identity_type"] = "AUTH_CODE"
    else:
        creative["video_id"] = video_id
        ident = (identity_id or env.get("TIKTOK_IDENTITY_ID", "")).strip()
        if ident:
            creative["identity_id"] = ident
            creative["identity_type"] = identity_type

    return await _tt_request(
        "POST",
        "ad/create/",
        client_id=client_id,
        json_body={
            "advertiser_id": adv,
            "adgroup_id": adgroup_id,
            "creatives": [creative],
        },
    )


@mcp.tool()
async def tiktok_update_status(
    level: str,
    object_ids: list[str],
    operation_status: str,
    advertiser_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Activa (ENABLE) o pausa (DISABLE) campañas, adgroups o anuncios en TikTok Ads."""
    env = _env_map(client_id)
    adv = _resolve_advertiser(advertiser_id, env=env, client_id=client_id)
    lvl = level.lower().strip()
    st = operation_status.upper().strip()
    if lvl not in {"campaign", "adgroup", "ad"}:
        raise ValueError("level debe ser campaign, adgroup o ad.")
    if st not in {"ENABLE", "DISABLE", "DELETE"}:
        raise ValueError("operation_status debe ser ENABLE, DISABLE o DELETE.")
    id_field = f"{lvl}_ids"
    return await _tt_request(
        "POST",
        f"{lvl}/status/update/",
        client_id=client_id,
        json_body={
            "advertiser_id": adv,
            id_field: object_ids,
            "operation_status": st,
        },
    )


@mcp.tool()
async def tiktok_get_insights(
    start_date: str,
    end_date: str,
    data_level: str = "AUCTION_CAMPAIGN",
    advertiser_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Consulta métricas de rendimiento (spend, impressions, clicks, ctr, cpc, video_play_actions)."""
    env = _env_map(client_id)
    adv = _resolve_advertiser(advertiser_id, env=env, client_id=client_id)
    res = await _tt_request(
        "GET",
        "report/integrated/get/",
        client_id=client_id,
        params={
            "advertiser_id": adv,
            "report_type": "BASIC",
            "data_level": data_level,
            "dimensions": json.dumps(["campaign_id"]),
            "metrics": json.dumps(["spend", "impressions", "clicks", "ctr", "cpc", "reach"]),
            "start_date": start_date,
            "end_date": end_date,
        },
    )
    return strip_empty_fields(res)


if __name__ == "__main__":
    mcp.run(transport="stdio")
