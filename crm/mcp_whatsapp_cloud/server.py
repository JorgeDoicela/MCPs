from __future__ import annotations

import json
import re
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

MAX_WA_VIDEO_BYTES = 16 * 1024 * 1024
MAX_WA_IMAGE_BYTES = 5 * 1024 * 1024

mcp = MCPServer("whatsapp-cloud")
_HTTP_TRANSPORT: httpx.AsyncBaseTransport | None = None


def _env_map(client_id: str | None = None) -> dict[str, str]:
    return load_profile_env(BASE_DIR, client_id)


def _graph_base(env: dict[str, str]) -> str:
    version = env.get("WHATSAPP_GRAPH_VERSION", "v22.0").strip() or "v22.0"
    return f"https://graph.facebook.com/{version}"


def _get_token(env: dict[str, str], client_id: str | None = None) -> str:
    token = env.get("WHATSAPP_ACCESS_TOKEN", "").strip()
    if not token:
        label = f".env.{client_id}" if client_id else ".env"
        raise ValueError(f"WHATSAPP_ACCESS_TOKEN no configurado en {BASE_DIR / label}.")
    return token


def _resolve_phone_id(
    phone_number_id: str | None, *, env: dict[str, str], client_id: str | None = None
) -> str:
    pid = (phone_number_id or env.get("WHATSAPP_PHONE_NUMBER_ID", "")).strip()
    if not pid:
        label = f".env.{client_id}" if client_id else ".env"
        raise ValueError(
            f"phone_number_id requerido (o configura WHATSAPP_PHONE_NUMBER_ID en {BASE_DIR / label})."
        )
    return pid


async def _wa_request(
    method: str,
    endpoint: str,
    *,
    client_id: str | None = None,
    json_body: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    files: dict[str, Any] | None = None,
    timeout: float = 120.0,
) -> dict[str, Any]:
    cid = sanitize_client_id(client_id)
    env = _env_map(cid)
    headers = {"Authorization": f"Bearer {_get_token(env, cid)}"}
    url = f"{_graph_base(env)}/{endpoint.lstrip('/')}"

    async with httpx.AsyncClient(timeout=timeout, transport=_HTTP_TRANSPORT) as client:
        resp = await client.request(
            method,
            url,
            headers=headers,
            json=json_body,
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
            f"WhatsApp Cloud API error ({resp.status_code}): {json.dumps(err, ensure_ascii=False)}"
        )
    return payload


@mcp.tool()
async def whatsapp_list_profiles() -> dict[str, Any]:
    """Lista los perfiles multi-cliente (`.env.<client_id>`) configurados localmente (sin secretos)."""
    return {
        "has_default_env": (BASE_DIR / ".env").is_file(),
        "client_profiles": list_client_profiles(BASE_DIR),
    }


@mcp.tool()
async def whatsapp_phone_summary(
    phone_number_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Verifica el token y devuelve información del número oficial de WhatsApp Business."""
    env = _env_map(client_id)
    pid = _resolve_phone_id(phone_number_id, env=env, client_id=client_id)
    info = await _wa_request("GET", pid, client_id=client_id)
    return {"client_id": client_id or "default", "phone": info}


@mcp.tool()
async def whatsapp_upload_media(
    file_path: str,
    media_type: str = "video",
    phone_number_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Sube un video (<= 16 MB) o imagen (<= 5 MB) a WhatsApp Media API y retorna su `media_id`."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Archivo no encontrado: '{path}'.")
    m_type = media_type.strip().lower()
    size = path.stat().st_size

    if m_type == "video":
        if size > MAX_WA_VIDEO_BYTES:
            raise ValueError(
                f"Video excede el límite oficial de WhatsApp Cloud API (16 MB): {size / (1024 * 1024):.2f} MB."
            )
        mime = "video/mp4"
    elif m_type == "image":
        if size > MAX_WA_IMAGE_BYTES:
            raise ValueError(
                f"Imagen excede el límite oficial de WhatsApp Cloud API (5 MB): {size / (1024 * 1024):.2f} MB."
            )
        mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    else:
        raise ValueError("media_type debe ser 'video' o 'image'.")

    env = _env_map(client_id)
    pid = _resolve_phone_id(phone_number_id, env=env, client_id=client_id)
    with path.open("rb") as fh:
        res = await _wa_request(
            "POST",
            f"{pid}/media",
            client_id=client_id,
            data={"messaging_product": "whatsapp", "type": mime},
            files={"file": (path.name, fh, mime)},
            timeout=180.0,
        )
    return {"client_id": client_id or "default", "media_type": m_type, "result": res}


@mcp.tool()
async def whatsapp_send_template_message(
    to_phone: str,
    template_name: str,
    language_code: str = "es",
    header_media_id: str | None = None,
    header_media_type: str | None = None,
    body_params: list[str] | None = None,
    dry_run: bool = True,
    phone_number_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Envía una plantilla aprobada de WhatsApp Cloud API (`dry_run=True` por defecto para seguridad)."""
    env = _env_map(client_id)
    pid = _resolve_phone_id(phone_number_id, env=env, client_id=client_id)

    components: list[dict[str, Any]] = []
    if header_media_id and header_media_type:
        h_type = header_media_type.strip().lower()
        if h_type not in {"image", "video"}:
            raise ValueError("header_media_type debe ser 'image' o 'video'.")
        components.append(
            {
                "type": "header",
                "parameters": [{"type": h_type, h_type: {"id": header_media_id.strip()}}],
            }
        )
    if body_params:
        components.append(
            {
                "type": "body",
                "parameters": [{"type": "text", "text": str(p)} for p in body_params],
            }
        )

    digits_phone = re.sub(r"\D+", "", to_phone)
    if not (7 <= len(digits_phone) <= 15):
        raise ValueError(
            f"Número de teléfono inválido '{to_phone}': debe contener entre 7 y 15 dígitos E.164."
        )

    body: dict[str, Any] = {
        "messaging_product": "whatsapp",
        "to": digits_phone,
        "type": "template",
        "template": {
            "name": template_name.strip(),
            "language": {"code": language_code.strip() or "es"},
        },
    }
    if components:
        body["template"]["components"] = components

    if dry_run:
        return {
            "client_id": client_id or "default",
            "dry_run": True,
            "endpoint": f"{pid}/messages",
            "payload": body,
        }

    res = await _wa_request("POST", f"{pid}/messages", client_id=client_id, json_body=body)
    return {"client_id": client_id or "default", "dry_run": False, "result": res}


@mcp.tool()
async def whatsapp_upload_from_manifest(
    manifest_path: str,
    deliverable_id: str | None = None,
    target_id: str = "whatsapp_cloud",
    phone_number_id: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    """Valida `delivery_manifest.json` (SHA-256 + client_id) y sube el medio a WhatsApp Media API."""
    verified = load_and_verify_manifest_deliverable(
        manifest_path,
        deliverable_id=deliverable_id,
        target_id=None if deliverable_id else target_id,
        allowed_platforms=("whatsapp",),
        expected_client_id=client_id,
    )
    eff_client = sanitize_client_id(client_id) or sanitize_client_id(verified["client_id"] or None)
    deliv = verified["deliverable"]
    m_type = str(deliv.get("media_type") or "video").lower()
    upload = await whatsapp_upload_media(
        str(verified["file_path"]),
        media_type=m_type,
        phone_number_id=phone_number_id,
        client_id=eff_client,
    )
    return {
        "client_id": eff_client or "default",
        "deliverable_id": deliv["id"],
        "target_id": deliv["target_id"],
        "media_type": m_type,
        "upload": upload["result"],
        "copy": verified["copy"],
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
