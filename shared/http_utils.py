"""Utilidades HTTP y OAuth2 compartidas por todos los servidores MCP basados en APIs REST.

Mantiene `shared/mcp_common.py` libre de dependencias HTTP mientras centraliza:
- Parseo seguro de respuestas JSON (sin capturas ciegas `except Exception`).
- Resolución validada de variables de entorno requeridas por perfil de cliente.
- Resumen estándar de perfiles multi-cliente (`*_list_profiles`).
- Caché OAuth2 de Google estrictamente aislada por `client_id`.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import httpx

from shared.mcp_common import list_client_profiles, sanitize_client_id

GOOGLE_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"


def parse_json_response(resp: httpx.Response) -> Any:
    """Decodifica una respuesta HTTP como JSON o retorna un diccionario estructurado de error."""
    try:
        return resp.json()
    except (ValueError, json.JSONDecodeError):
        return {"status_code": resp.status_code, "text": resp.text}


def build_profiles_summary(base_dir: Path) -> dict[str, Any]:
    """Construye la respuesta estándar de `*_list_profiles()` sin exponer secretos."""
    return {
        "has_default_env": (base_dir / ".env").is_file(),
        "client_profiles": list_client_profiles(base_dir),
    }


def require_env_value(
    env: dict[str, str],
    key: str,
    *,
    base_dir: Path,
    client_id: str | None = None,
    override: str | None = None,
    param_name: str | None = None,
) -> str:
    """Obtiene una variable requerida desde `override` o `env` con mensaje contextual de perfil."""
    value = (override if override is not None else "").strip() or env.get(key, "").strip()
    if not value:
        label = f".env.{client_id}" if client_id else ".env"
        if param_name:
            raise ValueError(f"{param_name} requerido (o configura {key} en {base_dir / label}).")
        raise ValueError(f"Falta {key} en {base_dir / label}.")
    return value


class GoogleOAuthTokenCache:
    """Gestor de tokens OAuth2 (`refresh_token`) de Google aislado por `client_id`."""

    def __init__(
        self,
        *,
        service_name: str,
        client_id_key: str,
        client_secret_key: str,
        refresh_token_key: str,
        token_url: str = GOOGLE_OAUTH_TOKEN_URL,
        cache: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self.service_name = service_name
        self.client_id_key = client_id_key
        self.client_secret_key = client_secret_key
        self.refresh_token_key = refresh_token_key
        self.token_url = token_url
        self._cache: dict[str, dict[str, Any]] = cache if cache is not None else {}

    def clear(self) -> None:
        """Limpia la caché en memoria (útil para pruebas o rotación de credenciales)."""
        self._cache.clear()

    async def get_access_token(
        self,
        env: dict[str, str],
        *,
        base_dir: Path,
        client_id: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> str:
        cache_key = sanitize_client_id(client_id) or "__default__"
        now = time.time()
        cached = self._cache.get(cache_key)
        if (
            cached
            and cached.get("access_token")
            and now < float(cached.get("expires_at", 0.0)) - 60
        ):
            return str(cached["access_token"])

        oauth_client_id = env.get(self.client_id_key, "").strip()
        oauth_client_secret = env.get(self.client_secret_key, "").strip()
        refresh_token = env.get(self.refresh_token_key, "").strip()
        if not all([oauth_client_id, oauth_client_secret, refresh_token]):
            label = f".env.{client_id}" if client_id else ".env"
            raise ValueError(
                f"Faltan {self.client_id_key}, {self.client_secret_key} o "
                f"{self.refresh_token_key} en {base_dir / label}."
            )

        async with httpx.AsyncClient(timeout=30.0, transport=transport) as client:
            resp = await client.post(
                self.token_url,
                data={
                    "client_id": oauth_client_id,
                    "client_secret": oauth_client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
            )
        payload = parse_json_response(resp)
        if (
            resp.status_code >= 400
            or not isinstance(payload, dict)
            or "access_token" not in payload
        ):
            raise RuntimeError(
                f"Error OAuth2 {self.service_name} ({resp.status_code}): "
                f"{json.dumps(payload, ensure_ascii=False)}"
            )

        self._cache[cache_key] = {
            "access_token": str(payload["access_token"]),
            "expires_at": now + float(payload.get("expires_in", 3500)),
        }
        return str(payload["access_token"])
