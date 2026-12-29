from __future__ import annotations

import base64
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
    compact_records,
    list_client_profiles,
    load_and_verify_manifest_deliverable,
    load_profile_env,
    sanitize_client_id,
)

OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"

mcp = MCPServer("google-ads")
_HTTP_TRANSPORT: httpx.AsyncBaseTransport | None = None

# Caché OAuth2 estrictamente aislada por perfil de cliente (cero cruce de tokens)
_token_cache: dict[str, dict[str, Any]] = {}


def _env_map(client_id: str | None = None) -> dict[str, str]:
    return load_profile_env(BASE_DIR, client_id)


def _api_base(env: dict[str, str]) -> str:
    version = env.get("GOOGLE_ADS_API_VERSION", "v19").strip() or "v19"
    return f"https://googleads.googleapis.com/{version}"


def _clean_cid(customer_id: str | None = None, *, env: dict[str, str], client_id: str | None = None) -> str:
    cid = (customer_id or env.get("GOOGLE_ADS_CUSTOMER_ID", "")).replace("-", "").strip()
    if not cid:
        label = f".env.{client_id}" if client_id else ".env"
        raise ValueError(f"customer_id requerido (configura GOOGLE_ADS_CUSTOMER_ID en {BASE_DIR / label}).")
    return cid


async def _get_access_token(env: dict[str, str], client_id: str | None = None) -> str:
    cache_key = sanitize_client_id(client_id) or "__default__"
    now = time.time()
    cached = _token_cache.get(cache_key)
    if cached and cached.get("access_token") and now < float(cached.get("expires_at", 0.0)) - 60:
        return str(cached["access_token"])

    oauth_client_id = env.get("GOOGLE_ADS_CLIENT_ID", "").strip()
    oauth_client_secret = env.get("GOOGLE_ADS_CLIENT_SECRET", "").strip()
    refresh_token = env.get("GOOGLE_ADS_REFRESH_TOKEN", "").strip()
    if not all([oauth_client_id, oauth_client_secret, refresh_token]):
        label = f".env.{client_id}" if client_id else ".env"
        raise ValueError(
            "Faltan GOOGLE_ADS_CLIENT_ID, GOOGLE_ADS_CLIENT_SECRET o GOOGLE_ADS_REFRESH_TOKEN en "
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
            f"Error OAuth2 Google Ads ({resp.status_code}): {json.dumps(payload, ensure_ascii=False)}"
        )

    _token_cache[cache_key] = {
        "access_token": str(payload["access_token"]),
        "expires_at": now + float(payload.get("expires_in", 3500)),
    }
    return str(payload["access_token"])


async def _ads_request(
    method: str,
    endpoint: str,
    *,
    client_id: str | None = None,
    json_body: dict[str, Any] | None = None,
    timeout: float = 60.0,
) -> Any:
    cid_profile = sanitize_client_id(client_id)
    env = _env_map(cid_profile)
    dev_token = env.get("GOOGLE_ADS_DEVELOPER_TOKEN", "").strip()
    if not dev_token:
        label = f".env.{cid_profile}" if cid_profile else ".env"
        raise ValueError(f"Falta GOOGLE_ADS_DEVELOPER_TOKEN en {BASE_DIR / label}.")

    access_token = await _get_access_token(env, cid_profile)
    headers: dict[str, str] = {
        "Authorization": f"Bearer {access_token}",
        "developer-token": dev_token,
        "Content-Type": "application/json",
    }
    login_cid = env.get("GOOGLE_ADS_LOGIN_CUSTOMER_ID", "").replace("-", "").strip()
    if login_cid:
        headers["login-customer-id"] = login_cid

    url = f"{_api_base(env)}/{endpoint.lstrip('/')}"
    async with httpx.AsyncClient(timeout=timeout, transport=_HTTP_TRANSPORT) as client:
        resp = await client.request(method, url, headers=headers, json=json_body)

    try:
        payload = resp.json()
    except Exception:
        payload = {"status_code": resp.status_code, "text": resp.text}

    if resp.status_code >= 400:
        raise RuntimeError(
            f"Google Ads API error ({resp.status_code}): {json.dumps(payload, ensure_ascii=False)}"
        )
    return payload


@mcp.tool()
async def google_ads_list_profiles() -> dict[str, Any]:
    """Lista los perfiles multi-cliente (`.env.<client_id>`) configurados localmente (sin exponer secretos)."""
    return {
        "has_default_env": (BASE_DIR / ".env").is_file(),
        "client_profiles": list_client_profiles(BASE_DIR),
    }


@mcp.tool()
async def google_ads_account_summary(
    customer_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Verifica el token OAuth2 + Developer Token, lista cuentas accesibles y muestra la cuenta activa."""
    env = _env_map(client_id)
    accessible = await _ads_request("GET", "customers:listAccessibleCustomers", client_id=client_id)
    cid = (customer_id or env.get("GOOGLE_ADS_CUSTOMER_ID", "")).replace("-", "").strip()
    account_info: Any = None
    if cid:
        account_info = await _ads_request(
            "POST",
            f"customers/{cid}/googleAds:searchStream",
            client_id=client_id,
            json_body={
                "query": (
                    "SELECT customer.id, customer.descriptive_name, "
                    "customer.currency_code, customer.time_zone, customer.status "
                    "FROM customer LIMIT 1"
                )
            },
        )
    return {
        "client_id": client_id or "default",
        "accessible_customers": accessible.get("resourceNames", []),
        "account": account_info,
    }


@mcp.tool()
async def google_ads_query(
    query: str,
    customer_id: str | None = None,
    max_rows: int = 50,
    client_id: str | None = None,
) -> list[dict[str, Any]] | dict[str, Any]:
    """Ejecuta una consulta GAQL (Google Ads Query Language) con salida compacta acotada."""
    env = _env_map(client_id)
    cid = _clean_cid(customer_id, env=env, client_id=client_id)
    batches = await _ads_request(
        "POST",
        f"customers/{cid}/googleAds:searchStream",
        client_id=client_id,
        json_body={"query": query},
    )
    rows: list[dict[str, Any]] = []
    if isinstance(batches, list):
        for batch in batches:
            rows.extend(batch.get("results", []))
    return compact_records(rows, max_items=max(1, int(max_rows)))


@mcp.tool()
async def google_ads_list_campaigns(
    customer_id: str | None = None,
    limit: int = 25,
    client_id: str | None = None,
) -> list[dict[str, Any]]:
    """Lista las campañas de Google Ads con su estado, canal y presupuesto diario."""
    q = (
        "SELECT campaign.id, campaign.name, campaign.status, "
        "campaign.advertising_channel_type, campaign_budget.amount_micros "
        f"FROM campaign WHERE campaign.status != 'REMOVED' LIMIT {int(limit)}"
    )
    return await google_ads_query(q, customer_id=customer_id, client_id=client_id)


@mcp.tool()
async def google_ads_upload_image_asset(
    file_path: str,
    asset_name: str | None = None,
    customer_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Sube una imagen local (PNG/JPG) como Asset de Google Ads para Display y Performance Max."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Imagen no encontrada: {path}")
    env = _env_map(client_id)
    cid = _clean_cid(customer_id, env=env, client_id=client_id)
    b64_data = base64.b64encode(path.read_bytes()).decode("ascii")
    mime_type = "IMAGE_PNG" if path.suffix.lower() == ".png" else "IMAGE_JPEG"
    res = await _ads_request(
        "POST",
        f"customers/{cid}/assets:mutate",
        client_id=client_id,
        json_body={
            "operations": [
                {
                    "create": {
                        "name": asset_name or path.stem,
                        "type": "IMAGE",
                        "imageAsset": {
                            "data": b64_data,
                            "mimeType": mime_type,
                        },
                    }
                }
            ]
        },
        timeout=120.0,
    )
    return {"client_id": client_id or "default", "result": res}


@mcp.tool()
async def google_ads_upload_from_manifest(
    manifest_path: str,
    deliverable_id: str | None = None,
    target_id: str = "google_ads",
    customer_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Valida `delivery_manifest.json` (SHA-256 + client_id + preflight) y sube la creatividad de imagen a Google Ads."""
    verified = load_and_verify_manifest_deliverable(
        manifest_path,
        deliverable_id=deliverable_id,
        target_id=None if deliverable_id else target_id,
        allowed_platforms=("google",),
        expected_client_id=client_id,
    )
    eff_client = sanitize_client_id(client_id) or sanitize_client_id(verified["client_id"] or None)
    deliv = verified["deliverable"]
    if str(deliv.get("media_type") or "") != "image":
        raise ValueError(
            f"google_ads_upload_from_manifest requiere un entregable de imagen (recibido: '{deliv.get('media_type')}')."
        )
    copy_block: dict[str, Any] = verified["copy"]
    upload = await google_ads_upload_image_asset(
        str(verified["file_path"]),
        asset_name=copy_block.get("title") or deliv["id"],
        customer_id=customer_id,
        client_id=eff_client,
    )
    return {
        "client_id": eff_client or "default",
        "deliverable_id": deliv["id"],
        "target_id": deliv["target_id"],
        "upload": upload,
        "copy": copy_block,
    }


@mcp.tool()
async def google_ads_create_search_campaign(
    name: str,
    latitude: float,
    longitude: float,
    daily_budget_usd: float = 1.0,
    radius_km: float = 10.0,
    status: str = "PAUSED",
    customer_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Crea presupuesto + campaña de Búsqueda en Google Ads con radio geográfico (PAUSED por defecto)."""
    env = _env_map(client_id)
    cid = _clean_cid(customer_id, env=env, client_id=client_id)
    amount_micros = str(int(round(daily_budget_usd * 1_000_000)))

    budget_res = await _ads_request(
        "POST",
        f"customers/{cid}/campaignBudgets:mutate",
        client_id=client_id,
        json_body={
            "operations": [
                {
                    "create": {
                        "name": f"Budget - {name}",
                        "amountMicros": amount_micros,
                        "deliveryMethod": "STANDARD",
                        "explicitlyShared": False,
                    }
                }
            ]
        },
    )
    budget_rn = budget_res["results"][0]["resourceName"]

    camp_res = await _ads_request(
        "POST",
        f"customers/{cid}/campaigns:mutate",
        client_id=client_id,
        json_body={
            "operations": [
                {
                    "create": {
                        "name": name,
                        "advertisingChannelType": "SEARCH",
                        "status": status.upper(),
                        "campaignBudget": budget_rn,
                        "maximizeClicks": {},
                        "networkSettings": {
                            "targetGoogleSearch": True,
                            "targetSearchNetwork": True,
                            "targetContentNetwork": False,
                        },
                        "geoTargetTypeSetting": {
                            "positiveGeoTargetType": "PRESENCE",
                        },
                    }
                }
            ]
        },
    )
    camp_rn = camp_res["results"][0]["resourceName"]

    prox_res = await _ads_request(
        "POST",
        f"customers/{cid}/campaignCriteria:mutate",
        client_id=client_id,
        json_body={
            "operations": [
                {
                    "create": {
                        "campaign": camp_rn,
                        "proximity": {
                            "geoPoint": {
                                "latitudeInMicroDegrees": int(round(latitude * 1_000_000)),
                                "longitudeInMicroDegrees": int(round(longitude * 1_000_000)),
                            },
                            "radius": radius_km,
                            "radiusUnits": "KILOMETERS",
                        },
                    }
                }
            ]
        },
    )
    return {
        "budget": budget_rn,
        "campaign": camp_rn,
        "proximity": prox_res["results"][0]["resourceName"],
        "status": status.upper(),
    }


@mcp.tool()
async def google_ads_create_ad_group_with_keywords(
    campaign_resource_name: str,
    ad_group_name: str,
    keywords: list[str],
    headlines: list[str],
    descriptions: list[str],
    final_url: str,
    match_type: str = "PHRASE",
    status: str = "PAUSED",
    customer_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Crea un grupo de anuncios, palabras clave y anuncio adaptable de búsqueda (PAUSED por defecto)."""
    env = _env_map(client_id)
    cid = _clean_cid(customer_id, env=env, client_id=client_id)
    if len(headlines) < 3 or len(descriptions) < 2:
        raise ValueError(
            "Google Ads RSA requiere al menos 3 titulares (<=30 chars) y 2 descripciones (<=90 chars)."
        )

    ag_res = await _ads_request(
        "POST",
        f"customers/{cid}/adGroups:mutate",
        client_id=client_id,
        json_body={
            "operations": [
                {
                    "create": {
                        "name": ad_group_name,
                        "campaign": campaign_resource_name,
                        "type": "SEARCH_STANDARD",
                        "status": "ENABLED",
                    }
                }
            ]
        },
    )
    ag_rn = ag_res["results"][0]["resourceName"]

    kw_ops = [
        {
            "create": {
                "adGroup": ag_rn,
                "status": "ENABLED",
                "keyword": {"text": kw, "matchType": match_type.upper()},
            }
        }
        for kw in keywords
    ]
    kw_res = await _ads_request(
        "POST",
        f"customers/{cid}/adGroupCriteria:mutate",
        client_id=client_id,
        json_body={"operations": kw_ops},
    )

    ad_res = await _ads_request(
        "POST",
        f"customers/{cid}/adGroupAds:mutate",
        client_id=client_id,
        json_body={
            "operations": [
                {
                    "create": {
                        "adGroup": ag_rn,
                        "status": status.upper(),
                        "ad": {
                            "finalUrls": [final_url],
                            "responsiveSearchAd": {
                                "headlines": [{"text": h[:30]} for h in headlines[:15]],
                                "descriptions": [{"text": d[:90]} for d in descriptions[:4]],
                            },
                        },
                    }
                }
            ]
        },
    )
    return {
        "ad_group": ag_rn,
        "keywords_created": len(kw_res.get("results", [])),
        "ad": ad_res["results"][0]["resourceName"],
    }


@mcp.tool()
async def google_ads_update_campaign_status(
    campaign_resource_name: str,
    status: str,
    customer_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Cambia el estado de una campaña (ENABLED o PAUSED)."""
    env = _env_map(client_id)
    cid = _clean_cid(customer_id, env=env, client_id=client_id)
    st = status.upper().strip()
    if st not in {"ENABLED", "PAUSED"}:
        raise ValueError("status debe ser ENABLED o PAUSED.")
    return await _ads_request(
        "POST",
        f"customers/{cid}/campaigns:mutate",
        client_id=client_id,
        json_body={
            "operations": [
                {
                    "update": {"resourceName": campaign_resource_name, "status": st},
                    "updateMask": "status",
                }
            ]
        },
    )


@mcp.tool()
async def google_ads_get_insights(
    date_range: str = "LAST_7_DAYS",
    customer_id: str | None = None,
    client_id: str | None = None,
) -> list[dict[str, Any]]:
    """Obtiene métricas de rendimiento por campaña (impresiones, clics, CTR, gasto y conversiones)."""
    q = (
        "SELECT campaign.id, campaign.name, campaign.status, "
        "metrics.impressions, metrics.clicks, metrics.ctr, "
        "metrics.average_cpc, metrics.cost_micros, metrics.conversions "
        f"FROM campaign WHERE segments.date DURING {date_range}"
    )
    return await google_ads_query(q, customer_id=customer_id, client_id=client_id)


if __name__ == "__main__":
    mcp.run(transport="stdio")
