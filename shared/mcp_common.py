"""Resolución aislada de perfiles multi-cliente (`.env.<client_id>`) y validación de `delivery_manifest.json` v1.0.

Reglas de seguridad:
1. Nunca muta `os.environ` al cargar perfiles de cliente (cero fugas entre clientes).
2. Bloquea path traversal en `client_id` y en rutas de `delivery_manifest.json`.
3. Valida coincidencia estricta de `client_id`, `preflight_passed`, tamaño y SHA-256 antes de subir cualquier archivo.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

MANIFEST_SCHEMA_VERSION = "1.0"
_CLIENT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_IGNORED_ENV_SUFFIXES = {"example", "template", "sample", "dist"}


def sanitize_client_id(client_id: str | None) -> str | None:
    """Valida y normaliza un `client_id` para evitar path traversal o nombres inválidos."""
    if client_id is None:
        return None
    clean = client_id.strip().lower()
    if not clean:
        return None
    if not _CLIENT_ID_RE.match(clean):
        raise ValueError(
            f"client_id inválido '{client_id}'. "
            "Usa solo minúsculas, números, '-' o '_' (1-64 caracteres, sin rutas)."
        )
    return clean


def resolve_env_file(base_dir: Path, client_id: str | None = None) -> Path:
    """Resuelve `.env.<client_id>` si se pasa `client_id`, o `.env` por defecto."""
    cid = sanitize_client_id(client_id)
    base_resolved = base_dir.resolve()
    filename = f".env.{cid}" if cid else ".env"
    target = (base_resolved / filename).resolve()
    if not target.is_relative_to(base_resolved):
        raise ValueError(f"Ruta de entorno bloqueada por seguridad: '{filename}'.")
    return target


def load_profile_env(base_dir: Path, client_id: str | None = None) -> dict[str, str]:
    """Carga variables de entorno en un diccionario aislado por llamada (cero fugas en `os.environ`).

    - Si `client_id` está definido: exige que exista `.env.<client_id>` y lee únicamente de ese archivo.
    - Si `client_id` es None: lee `.env` si existe, con fallback a `os.environ` para contenedores/CI.
    """
    cid = sanitize_client_id(client_id)
    env_file = resolve_env_file(base_dir, cid)

    if cid is not None:
        if not env_file.is_file():
            available = list_client_profiles(base_dir)
            hint = f" Disponibles: {', '.join(available)}." if available else ""
            raise FileNotFoundError(
                f"Perfil de cliente '{cid}' no encontrado en '{env_file.name}'.{hint}"
            )
        parsed = dotenv_values(env_file)
        return {k: str(v).strip() for k, v in parsed.items() if k and v is not None}

    merged: dict[str, str] = {k: v.strip() for k, v in os.environ.items()}
    if env_file.is_file():
        parsed = dotenv_values(env_file)
        for k, v in parsed.items():
            if k and v is not None:
                merged[k] = str(v).strip()
    return merged


def get_env_value(
    base_dir: Path,
    key: str,
    *,
    client_id: str | None = None,
    default: str = "",
) -> str:
    """Obtiene una variable específica del perfil aislado de cliente."""
    return load_profile_env(base_dir, client_id).get(key, default).strip()


def list_client_profiles(base_dir: Path) -> list[str]:
    """Lista los perfiles `.env.<client_id>` configurados localmente (sin exponer secretos)."""
    profiles: list[str] = []
    if not base_dir.is_dir():
        return profiles
    for path in sorted(base_dir.iterdir()):
        if not path.is_file():
            continue
        name = path.name
        if not name.startswith(".env.") or name == ".env":
            continue
        suffix = name[5:].strip().lower()
        if not suffix or suffix in _IGNORED_ENV_SUFFIXES:
            continue
        if _CLIENT_ID_RE.match(suffix):
            profiles.append(suffix)
    return profiles


def compute_file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_relative_asset(base_dir: Path, rel_path: str) -> Path:
    raw = str(rel_path or "").strip()
    if not raw:
        raise ValueError("Ruta de activo vacía en delivery_manifest.json.")
    cand = Path(raw)
    if cand.is_absolute() or cand.anchor:
        raise ValueError(f"Ruta absoluta bloqueada en delivery_manifest.json: '{raw}'.")
    resolved_base = base_dir.resolve()
    resolved = (resolved_base / cand).resolve()
    if not resolved.is_relative_to(resolved_base):
        raise ValueError(f"Path traversal bloqueado en delivery_manifest.json: '{raw}'.")
    if not resolved.is_file():
        raise FileNotFoundError(f"Archivo declarado en manifiesto no encontrado: '{resolved}'.")
    return resolved


def load_and_verify_manifest_deliverable(
    manifest_path: str | Path,
    *,
    deliverable_id: str | None = None,
    target_id: str | None = None,
    platform: str | None = None,
    allowed_platforms: tuple[str, ...] | None = None,
    expected_client_id: str | None = None,
    verify_hash: bool = True,
) -> dict[str, Any]:
    """Carga `delivery_manifest.json` v1.0, valida cliente + SHA-256 y devuelve el entregable listo."""
    m_path = Path(manifest_path).resolve()
    if not m_path.is_file():
        raise FileNotFoundError(f"Manifiesto de entrega no encontrado: '{m_path}'.")
    try:
        data = json.loads(m_path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON inválido en '{m_path}': {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"El manifiesto '{m_path}' debe ser un objeto JSON.")

    version = str(data.get("schema_version") or "")
    if version != MANIFEST_SCHEMA_VERSION:
        raise ValueError(
            f"Versión de manifiesto no soportada '{version}' (esperada '{MANIFEST_SCHEMA_VERSION}')."
        )

    manifest_client = sanitize_client_id(str(data.get("client_id") or "") or None)
    exp_client = sanitize_client_id(expected_client_id)
    if manifest_client and exp_client and manifest_client != exp_client:
        raise ValueError(
            f"Bloqueo de seguridad multi-cliente: el manifiesto pertenece a '{manifest_client}' "
            f"pero se intentó operar sobre '{exp_client}'."
        )

    raw_items = data.get("deliverables")
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("El manifiesto no contiene entregables ('deliverables' vacío).")

    allowed_set = {p.strip().lower() for p in allowed_platforms} if allowed_platforms else None
    matches: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        item_platform = str(item.get("platform") or "").strip().lower()
        if allowed_set is not None and item_platform not in allowed_set:
            continue
        if deliverable_id and str(item.get("id") or "") != deliverable_id:
            continue
        if target_id and str(item.get("target_id") or "") != target_id:
            continue
        if platform and item_platform != platform.strip().lower():
            continue
        matches.append(item)

    if not matches:
        available = [
            f"{i.get('id')} ({i.get('target_id')})" for i in raw_items if isinstance(i, dict)
        ]
        raise ValueError(
            f"No se encontró un entregable compatible (id={deliverable_id}, target={target_id}, "
            f"platform={platform}, allowed_platforms={allowed_platforms}). "
            f"Disponibles: {', '.join(available)}."
        )
    if len(matches) > 1 and not deliverable_id:
        ids = ", ".join(str(m.get("id")) for m in matches)
        raise ValueError(
            f"Selección ambigua: {len(matches)} entregables coinciden ({ids}). "
            "Especifica 'deliverable_id' o 'target_id' exacto para evitar subir el archivo equivocado."
        )

    chosen = matches[0]
    if not bool(chosen.get("preflight_passed", False)):
        raise ValueError(
            f"El entregable '{chosen.get('id')}' falló el preflight: {chosen.get('errors')}"
        )

    base_dir = m_path.parent
    file_path = _resolve_relative_asset(base_dir, str(chosen.get("path") or ""))
    specs = chosen.get("specs") or {}
    expected_size = int(specs.get("size_bytes", -1))
    actual_size = file_path.stat().st_size
    if expected_size >= 0 and actual_size != expected_size:
        raise ValueError(
            f"Integridad fallida en '{chosen.get('id')}': tamaño esperado {expected_size}B, actual {actual_size}B."
        )
    expected_hash = str(specs.get("sha256") or "").strip()
    if verify_hash and expected_hash:
        actual_hash = compute_file_sha256(file_path)
        if actual_hash != expected_hash:
            raise ValueError(
                f"Integridad SHA-256 fallida en '{chosen.get('id')}' (archivo modificado o corrupto)."
            )

    thumb_path = (
        _resolve_relative_asset(base_dir, str(chosen["thumbnail_path"]))
        if chosen.get("thumbnail_path")
        else None
    )
    srt_path = (
        _resolve_relative_asset(base_dir, str(chosen["subtitles_path"]))
        if chosen.get("subtitles_path")
        else None
    )

    return {
        "manifest_path": m_path,
        "client_id": manifest_client or exp_client or "",
        "project_slug": str(data.get("project_slug") or ""),
        "brand": str(data.get("brand") or ""),
        "deliverable": chosen,
        "file_path": file_path,
        "thumbnail_path": thumb_path,
        "subtitles_path": srt_path,
        "copy": chosen.get("copy") or {},
    }


def load_and_verify_manifest_carousel(
    manifest_path: str | Path,
    *,
    target_id: str = "instagram_feed",
    expected_client_id: str | None = None,
    verify_hash: bool = True,
) -> dict[str, Any]:
    """Carga y valida todos los slides (2..10) de un carrusel en `delivery_manifest.json` v1.0."""
    m_path = Path(manifest_path).resolve()
    if not m_path.is_file():
        raise FileNotFoundError(f"Manifiesto de entrega no encontrado: '{m_path}'.")
    data = json.loads(m_path.read_text(encoding="utf-8-sig"))
    if str(data.get("schema_version") or "") != MANIFEST_SCHEMA_VERSION:
        raise ValueError(f"Versión de manifiesto no soportada en '{m_path}'.")

    manifest_client = sanitize_client_id(str(data.get("client_id") or "") or None)
    exp_client = sanitize_client_id(expected_client_id)
    if manifest_client and exp_client and manifest_client != exp_client:
        raise ValueError(
            f"Bloqueo de seguridad multi-cliente: el manifiesto pertenece a '{manifest_client}' "
            f"pero se intentó operar sobre '{exp_client}'."
        )

    raw_items = data.get("deliverables") or []
    slides: list[dict[str, Any]] = []
    base_dir = m_path.parent
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        if str(item.get("target_id") or "") != target_id:
            continue
        if not bool(item.get("preflight_passed", False)):
            raise ValueError(f"Slide '{item.get('id')}' falló el preflight: {item.get('errors')}")
        file_path = _resolve_relative_asset(base_dir, str(item.get("path") or ""))
        specs = item.get("specs") or {}
        if int(specs.get("size_bytes", -1)) not in (-1, file_path.stat().st_size):
            raise ValueError(f"Integridad de tamaño fallida en slide '{item.get('id')}'.")
        expected_hash = str(specs.get("sha256") or "").strip()
        if verify_hash and expected_hash and compute_file_sha256(file_path) != expected_hash:
            raise ValueError(f"Integridad SHA-256 fallida en slide '{item.get('id')}'.")
        slides.append({"deliverable": item, "file_path": file_path})

    if len(slides) < 2 or len(slides) > 10:
        raise ValueError(
            f"Se requieren entre 2 y 10 slides para carrusel en target '{target_id}' (encontrados: {len(slides)})."
        )

    return {
        "manifest_path": m_path,
        "client_id": manifest_client or exp_client or "",
        "project_slug": str(data.get("project_slug") or ""),
        "brand": str(data.get("brand") or ""),
        "target_id": target_id,
        "slides": slides,
        "copy": slides[0]["deliverable"].get("copy") or {},
    }


def strip_empty_fields(obj: Any) -> Any:
    """Elimina recursivamente campos vacíos (`None`, `""`, `[]`, `{}`) para reducir ruido de tokens."""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            c_val = strip_empty_fields(v)
            if c_val in (None, "", [], {}):
                continue
            cleaned[k] = c_val
        return cleaned
    if isinstance(obj, list):
        return [c for item in obj if (c := strip_empty_fields(item)) not in (None, "", [], {})]
    return obj


def compact_records(
    records: list[dict[str, Any]],
    *,
    max_items: int = 25,
) -> list[dict[str, Any]] | dict[str, Any]:
    """Limpia campos vacíos y acota listas grandes sin perder trazabilidad del total real."""
    cleaned = [strip_empty_fields(item) for item in records if isinstance(item, dict)]
    if len(cleaned) <= max_items:
        return cleaned
    return {
        "items": cleaned[:max_items],
        "returned": max_items,
        "total": len(cleaned),
        "truncated": True,
    }
