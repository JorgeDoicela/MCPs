from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

API_VERSION = os.getenv("GOOGLE_ADS_API_VERSION", "v19").strip() or "v19"
API_BASE = f"https://googleads.googleapis.com/{API_VERSION}"
OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"

mcp = MCPServer("google-ads")

_token_cache: dict[str, Any] = {"access_token": "", "expires_at": 0.0}


def _env(key: str, default: str = "") -> str:
    load_dotenv(BASE_DIR / ".env", override=True)
    return os.getenv(key, default).strip()


def _clean_cid(customer_id: str | None = None) -> str:
    cid = (customer_id or _env("GOOGLE_ADS_CUSTOMER_ID")).replace("-", "").strip()
    if not cid:
        raise ValueError(
            "customer_id requerido (configura GOOGLE_ADS_CUSTOMER_ID en "
            f"{BASE_DIR / '.env'})."
        )
    return cid


async def _get_access_token() -> str:
    now = time.time()
    if _token_cache["access_token"] and now < _token_cache["expires_at"] - 60:
        return str(_token_cache["access_token"])

    client_id = _env("GOOGLE_ADS_CLIENT_ID")
    client_secret = _env("GOOGLE_ADS_CLIENT_SECRET")
    refresh_token = _env("GOOGLE_ADS_REFRESH_TOKEN")
    if not all([client_id, client_secret, refresh_token]):
        raise ValueError(
            "Faltan GOOGLE_ADS_CLIENT_ID, GOOGLE_ADS_CLIENT_SECRET o GOOGLE_ADS_REFRESH_TOKEN en "
            f"{BASE_DIR / '.env'}."
        )

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            OAUTH_TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
    payload = resp.json()
    if resp.status_code >= 400 or "access_token" not in payload:
        raise RuntimeError(f"Error OAuth2 Google Ads ({resp.status_code}): {json.dumps(payload, ensure_ascii=False)}")

    _token_cache["access_token"] = payload["access_token"]
    _token_cache["expires_at"] = now + float(payload.get("expires_in", 3500))
    return str(payload["access_token"])


async def _ads_request(
    method: str,
    endpoint: str,
    *,
    json_body: dict[str, Any] | None = None,
    timeout: float = 60.0,
) -> Any:
    dev_token = _env("GOOGLE_ADS_DEVELOPER_TOKEN")
    if not dev_token:
        raise ValueError(f"Falta GOOGLE_ADS_DEVELOPER_TOKEN en {BASE_DIR / '.env'}.")

    access_token = await _get_access_token()
    headers: dict[str, str] = {
        "Authorization": f"Bearer {access_token}",
        "developer-token": dev_token,
        "Content-Type": "application/json",
    }
    login_cid = _env("GOOGLE_ADS_LOGIN_CUSTOMER_ID").replace("-", "")
    if login_cid:
        headers["login-customer-id"] = login_cid

    url = f"{API_BASE}/{endpoint.lstrip('/')}"
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.request(method, url, headers=headers, json=json_body)

    try:
        payload = resp.json()
    except Exception:
        payload = {"status_code": resp.status_code, "text": resp.text}

    if resp.status_code >= 400:
        raise RuntimeError(f"Google Ads API error ({resp.status_code}): {json.dumps(payload, ensure_ascii=False)}")
    return payload


@mcp.tool()
async def google_ads_account_summary(customer_id: str | None = None) -> dict[str, Any]:
    """Verifica el token OAuth2 + Developer Token, lista cuentas accesibles y muestra la cuenta activa."""
    accessible = await _ads_request("GET", "customers:listAccessibleCustomers")
    cid = (customer_id or _env("GOOGLE_ADS_CUSTOMER_ID")).replace("-", "").strip()
    account_info: Any = None
    if cid:
        account_info = await _ads_request(
            "POST",
            f"customers/{cid}/googleAds:searchStream",
            json_body={
                "query": (
                    "SELECT customer.id, customer.descriptive_name, "
                    "customer.currency_code, customer.time_zone, customer.status "
                    "FROM customer LIMIT 1"
                )
            },
        )
    return {
        "accessible_customers": accessible.get("resourceNames", []),
        "account": account_info,
    }


@mcp.tool()
async def google_ads_query(query: str, customer_id: str | None = None) -> list[dict[str, Any]]:
    """Ejecuta una consulta GAQL (Google Ads Query Language) en la cuenta."""
    cid = _clean_cid(customer_id)
    batches = await _ads_request(
        "POST",
        f"customers/{cid}/googleAds:searchStream",
        json_body={"query": query},
    )
    rows: list[dict[str, Any]] = []
    if isinstance(batches, list):
        for batch in batches:
            rows.extend(batch.get("results", []))
    return rows


@mcp.tool()
async def google_ads_list_campaigns(customer_id: str | None = None, limit: int = 25) -> list[dict[str, Any]]:
    """Lista las campañas de Google Ads con su estado, canal y presupuesto diario."""
    q = (
        "SELECT campaign.id, campaign.name, campaign.status, "
        "campaign.advertising_channel_type, campaign_budget.amount_micros "
        f"FROM campaign WHERE campaign.status != 'REMOVED' LIMIT {int(limit)}"
    )
    return await google_ads_query(q, customer_id=customer_id)


@mcp.tool()
async def google_ads_create_search_campaign(
    name: str,
    latitude: float,
    longitude: float,
    daily_budget_usd: float = 1.0,
    radius_km: float = 10.0,
    status: str = "PAUSED",
    customer_id: str | None = None,
) -> dict[str, Any]:
    """Crea presupuesto + campaña de Búsqueda en Google Ads con radio geográfico (PAUSED por defecto)."""
    cid = _clean_cid(customer_id)
    amount_micros = str(int(round(daily_budget_usd * 1_000_000)))

    budget_res = await _ads_request(
        "POST",
        f"customers/{cid}/campaignBudgets:mutate",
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

    # Radio geográfico exacto (proximity en microgrados)
    prox_res = await _ads_request(
        "POST",
        f"customers/{cid}/campaignCriteria:mutate",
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
) -> dict[str, Any]:
    """Crea un grupo de anuncios, palabras clave y anuncio adaptable de búsqueda (PAUSED por defecto)."""
    cid = _clean_cid(customer_id)
    if len(headlines) < 3 or len(descriptions) < 2:
        raise ValueError("Google Ads RSA requiere al menos 3 titulares (<=30 chars) y 2 descripciones (<=90 chars).")

    ag_res = await _ads_request(
        "POST",
        f"customers/{cid}/adGroups:mutate",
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
        json_body={"operations": kw_ops},
    )

    ad_res = await _ads_request(
        "POST",
        f"customers/{cid}/adGroupAds:mutate",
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
) -> dict[str, Any]:
    """Cambia el estado de una campaña (ENABLED o PAUSED)."""
    cid = _clean_cid(customer_id)
    st = status.upper().strip()
    if st not in {"ENABLED", "PAUSED"}:
        raise ValueError("status debe ser ENABLED o PAUSED.")
    return await _ads_request(
        "POST",
        f"customers/{cid}/campaigns:mutate",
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
) -> list[dict[str, Any]]:
    """Obtiene métricas de rendimiento por campaña (impresiones, clics, CTR, gasto y conversiones)."""
    q = (
        "SELECT campaign.id, campaign.name, campaign.status, "
        "metrics.impressions, metrics.clicks, metrics.ctr, "
        "metrics.average_cpc, metrics.cost_micros, metrics.conversions "
        f"FROM campaign WHERE segments.date DURING {date_range}"
    )
    return await google_ads_query(q, customer_id=customer_id)


if __name__ == "__main__":
    mcp.run(transport="stdio")
