# 01 — Arquitectura y Seguridad del Monorepo `MCPs`

Este documento especifica la arquitectura modular del repositorio de servidores MCP locales, las fronteras de responsabilidad respecto a otros sistemas y los mecanismos implementados en [`shared/mcp_common.py`](../../shared/mcp_common.py).

---

## 1. Frontera de Responsabilidad

El repositorio `MCPs` aloja exclusivamente **servidores MCP atómicos y reutilizables** organizados por dominio funcional:

* Cada servidor expone operaciones concretas hacia una plataforma o herramienta local (`marketing/`, `crm/`, `networking/`).
* La generación de medios, renderizado y empaquetado pertenece al motor externo (`video_pipeline`).
* La orquestación de flujos de negocio multi-plataforma se ejecuta desde el cliente/agente o workspaces externos sin acoplar lógica de negocio dentro de los servidores MCP.

```mermaid
flowchart LR
    VP["video_pipeline (Producción y deliver)"] -->|"delivery_manifest.json v1.0"| COMMON["shared/mcp_common.py (Validación SHA-256 + .env.<client_id>)"]
    COMMON --> MKT["marketing/* (Meta, Google, TikTok, YouTube)"]
    COMMON --> CRM["crm/* (WhatsApp Cloud)"]
    NET["networking/mcp_packet_tracer"] -->|"IPC Java Bridge"| PT["Cisco Packet Tracer"]
```

---

## 2. Organización por Dominios

| Dominio | Servidores Actuales | Criterio de Extensión |
| :--- | :--- | :--- |
| `marketing/` | `mcp_meta_ads`, `mcp_meta_organic`, `mcp_google_ads`, `mcp_google_business_profile`, `mcp_tiktok_ads`, `mcp_tiktok_organic`, `mcp_youtube` | Plataformas de pauta, publicación orgánica y analítica digital. |
| `crm/` | `mcp_whatsapp_cloud` | Mensajería oficial, atención al cliente y CRM. |
| `networking/` | `mcp_packet_tracer` | Simulación, diagnóstico y automatización de redes. |
| `shared/` | `mcp_common.py`, `http_utils.py` | Primitivas transversales: perfiles/manifiesto sin dependencias HTTP (`mcp_common.py`) y utilidades HTTP/OAuth2 compartidas (`http_utils.py`). |

Para nuevos dominios (`cloud/`, `dev/`, `finance/`, `ops/`), se crea una carpeta en raíz en minúsculas solo cuando exista al menos un servidor operativo que la justifique.

---

## 3. Núcleo Compartido (`shared/mcp_common.py`)

| Función | Propósito Técnico |
| :--- | :--- |
| `sanitize_client_id(client_id)` | Valida identificadores `[a-z0-9][a-z0-9_-]{0,63}` bloqueando rutas o *path traversal*. |
| `resolve_env_file(base_dir, client_id)` | Resuelve `.env.<client_id>` o `.env` asegurando confinamiento con `is_relative_to(base_dir)`. |
| `load_profile_env(base_dir, client_id)` | Carga variables mediante `dotenv_values()` en un diccionario aislado por llamada sin mutar `os.environ`. |
| `list_client_profiles(base_dir)` | Enumera perfiles locales configurados ignorando sufijos de plantilla (`example`, `template`, `sample`, `dist`). |
| `load_and_verify_manifest_deliverable(...)` | Valida versión `1.0`, `client_id`, `allowed_platforms`, `preflight_passed`, tamaño y `sha256` antes de cualquier subida. |
| `load_and_verify_manifest_carousel(...)` | Valida de 2 a 10 diapositivas de un carrusel aplicando las mismas comprobaciones de integridad y cliente. |
| `strip_empty_fields(obj)` / `compact_records(records, max_items=25)` | Elimina campos vacíos y acota listados grandes preservando `returned`, `total` y `truncated`. |

### 3.1. Utilidades HTTP y OAuth2 (`shared/http_utils.py`)

| Componente | Propósito Técnico |
| :--- | :--- |
| `parse_json_response(resp)` | Decodifica respuestas JSON capturando `(ValueError, json.JSONDecodeError)` y retornando `{status_code, text}` en respuestas no-JSON (sin `except Exception` ciego). |
| `build_profiles_summary(base_dir)` | Genera el payload uniforme de `*_list_profiles()` (`has_default_env` + `client_profiles`). |
| `require_env_value(...)` | Resuelve una variable obligatoria con mensaje de error contextualizado al `.env` o `.env.<client_id>` activo. |
| `GoogleOAuthTokenCache` | Centraliza el refresco OAuth2 (`refresh_token`) para los 3 servidores de Google (`mcp_google_ads`, `mcp_google_business_profile`, `mcp_youtube`) con caché aislada por `client_id`. |

---

## 4. Controles de Seguridad y CI

> [!IMPORTANT]
> Ningún servidor MCP debe publicar contenido en vivo ni activar campañas facturables por defecto. Todo recurso se crea en estado `PAUSED`, `DISABLE`, `private`, `INBOX_DRAFT` o `dry_run=True`.

El flujo [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) valida en `ubuntu-latest` y `windows-latest`:

1. **Bloqueo de archivos `.env` reales** versionados en Git (solo se permiten `.env.example`).
2. **Escaneo de prefijos de tokens** (`EAAV`, `EAAG`, `AIza`, `GOCSPX-`, `ghp_`, `github_pat_`, `sk-`) en el historial.
3. **Formato y análisis estático con Ruff** (`pyproject.toml` raíz: `ruff format --check` y `ruff check`).
4. **Suite de pruebas unitarias offline** (`pytest -v tests` sobre `httpx.MockTransport`).

---

## 5. Enlaces Relacionados

* [Estándar de Seguridad completo](../../SECURITY.md)
* [02 — Contrato `delivery_manifest.json` v1.0](../02-contratos/01-contrato-delivery-manifest.md)
* [03 — Guía para crear un nuevo servidor MCP](../03-guia-desarrollo/01-crear-nuevo-mcp.md)
* [Volver al Índice General](../00-indice-general.md)
