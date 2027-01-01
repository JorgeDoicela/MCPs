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

from shared.http_utils import (  # noqa: E402
    GoogleOAuthTokenCache,
    build_profiles_summary,
    parse_json_response,
)
from shared.mcp_common import (  # noqa: E402
    load_and_verify_manifest_deliverable,
    load_profile_env,
    sanitize_client_id,
)

GBP_ACCOUNTS_BASE = "https://mybusinessaccountmanagement.googleapis.com/v1"
GBP_POSTS_BASE = "https://mybusiness.googleapis.com/v4"

mcp = MCPServer("google-business-profile")
_HTTP_TRANSPORT: httpx.AsyncBaseTransport | None = None
_token_cache: dict[str, dict[str, Any]] = {}
_oauth = GoogleOAuthTokenCache(
    service_name="Google Business Profile",
    client_id_key="GBP_CLIENT_ID",
    client_secret_key="GBP_CLIENT_SECRET",
    refresh_token_key="GBP_REFRESH_TOKEN",
    cache=_token_cache,
)


def _env_map(client_id: str | None = None) -> dict[str, str]:
    return load_profile_env(BASE_DIR, client_id)


async def _get_access_token(env: dict[str, str], client_id: str | None = None) -> str:
    return await _oauth.get_access_token(
        env, base_dir=BASE_DIR, client_id=client_id, transport=_HTTP_TRANSPORT
    )


async def _gbp_request(
    method: str,
    url: str,
    *,
    client_id: str | None = None,
    json_body: dict[str, Any] | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    cid = sanitize_client_id(client_id)
    env = _env_map(cid)
    token = await _get_access_token(env, cid)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=timeout, transport=_HTTP_TRANSPORT) as client:
        resp = await client.request(method, url, headers=headers, json=json_body)
    payload = parse_json_response(resp)
    if resp.status_code >= 400:
        raise RuntimeError(
            f"Google Business Profile API error ({resp.status_code}): {json.dumps(payload, ensure_ascii=False)}"
        )
    return payload


@mcp.tool()
async def gbp_list_profiles() -> dict[str, Any]:
    """Lista los perfiles multi-cliente (`.env.<client_id>`) configurados localmente (sin secretos)."""
    return build_profiles_summary(BASE_DIR)


@mcp.tool()
async def gbp_list_accounts(client_id: str | None = None) -> dict[str, Any]:
    """Lista las cuentas de Google Business Profile accesibles para el perfil autenticado."""
    res = await _gbp_request("GET", f"{GBP_ACCOUNTS_BASE}/accounts", client_id=client_id)
    return {"client_id": client_id or "default", "accounts": res.get("accounts", [])}


@mcp.tool()
async def gbp_create_local_post(
    summary: str,
    topic_type: str = "STANDARD",
    language_code: str = "es",
    cta_type: str | None = None,
    cta_url: str | None = None,
    media_source_url: str | None = None,
    dry_run: bool = True,
    account_id: str | None = None,
    location_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Crea una publicación local en Google Business Profile (`dry_run=True` por defecto)."""
    env = _env_map(client_id)
    acc_id = (account_id or env.get("GBP_ACCOUNT_ID", "")).strip()
    loc_id = (location_id or env.get("GBP_LOCATION_ID", "")).strip()
    if not acc_id or not loc_id:
        label = f".env.{client_id}" if client_id else ".env"
        raise ValueError(
            f"account_id y location_id requeridos (o configura GBP_ACCOUNT_ID / GBP_LOCATION_ID en {BASE_DIR / label})."
        )

    topic = topic_type.upper().strip()
    if topic not in {"STANDARD", "EVENT", "OFFER", "ALERT"}:
        raise ValueError("topic_type debe ser STANDARD, EVENT, OFFER o ALERT.")

    body: dict[str, Any] = {
        "languageCode": language_code.strip() or "es",
        "summary": summary.strip()[:1500],
        "topicType": topic,
    }
    if cta_type and cta_url:
        valid_ctas = {"BOOK", "ORDER", "SHOP", "LEARN_MORE", "SIGN_UP", "CALL"}
        cta_norm = cta_type.upper().strip()
        if cta_norm not in valid_ctas:
            raise ValueError(
                f"cta_type inválido '{cta_type}'. Válidos: {', '.join(sorted(valid_ctas))}."
            )
        body["callToAction"] = {
            "actionType": cta_norm,
            "url": cta_url.strip(),
        }
    if media_source_url:
        if not media_source_url.strip().startswith("https://"):
            raise ValueError("media_source_url debe ser una URL HTTPS pública.")
        body["media"] = [{"mediaFormat": "PHOTO", "sourceUrl": media_source_url.strip()}]

    endpoint = f"{GBP_POSTS_BASE}/accounts/{acc_id}/locations/{loc_id}/localPosts"
    if dry_run:
        return {
            "client_id": client_id or "default",
            "dry_run": True,
            "endpoint": endpoint,
            "payload": body,
        }

    res = await _gbp_request("POST", endpoint, client_id=client_id, json_body=body)
    return {"client_id": client_id or "default", "dry_run": False, "result": res}


@mcp.tool()
async def gbp_prepare_post_from_manifest(
    manifest_path: str,
    deliverable_id: str | None = None,
    target_id: str = "google_ads",
    cta_type: str = "LEARN_MORE",
    cta_url: str | None = None,
    media_source_url: str | None = None,
    dry_run: bool = True,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Valida `delivery_manifest.json` (Google) y arma el Local Post en `dry_run=True` por defecto."""
    verified = load_and_verify_manifest_deliverable(
        manifest_path,
        deliverable_id=deliverable_id,
        target_id=None if deliverable_id else target_id,
        allowed_platforms=("google",),
        expected_client_id=client_id,
    )
    eff_client = sanitize_client_id(client_id) or sanitize_client_id(verified["client_id"] or None)
    copy_block: dict[str, Any] = verified["copy"]
    summary = (
        "\n\n".join(
            p for p in [copy_block.get("title", ""), copy_block.get("caption", "")] if p
        ).strip()
        or verified["project_slug"]
    )

    post_res = await gbp_create_local_post(
        summary=summary,
        language_code=copy_block.get("language") or "es",
        cta_type=cta_type if cta_url else None,
        cta_url=cta_url,
        media_source_url=media_source_url,
        dry_run=dry_run,
        client_id=eff_client,
    )
    return {
        "client_id": eff_client or "default",
        "deliverable_id": verified["deliverable"]["id"],
        "local_asset_path": str(verified["file_path"]),
        "post": post_res,
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
