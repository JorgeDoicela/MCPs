# 03 — Guía para Crear un Nuevo Servidor MCP

Este procedimiento define los pasos obligatorios para agregar un nuevo servidor MCP al repositorio manteniendo homogeneidad, aislamiento multi-cliente y cobertura de pruebas.

---

## 1. Estructura Estándar del Servidor

Ubica el servidor dentro de su dominio correspondiente (`marketing/`, `crm/`, `networking/` o un nuevo dominio en minúsculas) con prefijo `mcp_` en `snake_case`:

```text
<dominio>/mcp_<servicio>/
├── .env.example       # Plantilla de variables sin valores reales
├── .gitignore         # Bloqueo local de .env, .venv/ y cachés
├── SETUP.md           # Guía de credenciales, registro MCP y tabla de herramientas
├── pyproject.toml     # Metadatos y dependencias mínimas del servidor
├── uv.lock            # Lockfile reproducible generado con `uv lock`
└── server.py          # Implementación FastMCP / stdio
```

---

## 2. Patrón de Implementación en `server.py`

1. **Resolución de `shared/mcp_common.py`:**
   ```python
   import sys
   from pathlib import Path

   BASE_DIR = Path(__file__).resolve().parent
   REPO_ROOT = BASE_DIR.parent.parent
   if str(REPO_ROOT) not in sys.path:
       sys.path.insert(0, str(REPO_ROOT))

   from shared.http_utils import (  # noqa: E402
       build_profiles_summary,
       parse_json_response,
       require_env_value,
   )
   from shared.mcp_common import (  # noqa: E402
       compact_records,
       load_and_verify_manifest_deliverable,
       load_profile_env,
   )
   ```
2. **Aislamiento multi-cliente:** Toda herramienta acepta `client_id: str | None = None` y lee variables mediante `load_profile_env(BASE_DIR, client_id)` sin mutar `os.environ`.
3. **Listado de perfiles:** Exponer `<servicio>_list_profiles()` delegando en `build_profiles_summary(BASE_DIR)`.
4. **Parseo HTTP y OAuth2:** Usar `parse_json_response(resp)` (prohibido `except Exception:` ciego) y, en APIs de Google, reutilizar `GoogleOAuthTokenCache`.
4. **Transporte de credenciales:** Enviar tokens exclusivamente en cabeceras HTTP (`Authorization`, `Access-Token`, etc.), nunca en query params.
5. **Estado seguro por defecto:** Toda operación de creación o envío debe iniciarse en `PAUSED`, `DISABLE`, `private`, `INBOX_DRAFT` o `dry_run=True`.
6. **Inyección de transporte para tests:** Definir `_HTTP_TRANSPORT: httpx.AsyncBaseTransport | None = None` a nivel de módulo y pasarlo a `httpx.AsyncClient(transport=_HTTP_TRANSPORT, ...)` para permitir pruebas 100% offline con `httpx.MockTransport`.

---

## 3. Pruebas y Verificación Antes de Commit

1. Generar el lockfile reproducible del servidor:
   ```bash
   uv lock --directory <dominio>/mcp_<servicio>
   ```
2. Añadir pruebas unitarias en `tests/` verificando:
   * Aislamiento multi-cliente (`.env.<client_id>`).
   * Validación del manifiesto (si consume `delivery_manifest.json`).
   * Estado seguro por defecto (`dry_run=True` / `PAUSED` / `private`).
   * Ausencia de tokens en la URL.
3. Ejecutar la batería local completa (idéntica al CI):
   ```bash
   uv run --with ruff ruff format --check shared tests crm marketing networking
   uv run --with ruff ruff check shared tests crm marketing networking
   uv run --with pytest --with httpx --with python-dotenv --with mcp pytest -v tests
   ```
4. Registrar el nuevo servidor en [`docs/00-indice-general.md`](../00-indice-general.md) y en el [`README.md`](../../README.md) raíz.

---

## 4. Enlaces Relacionados

* [01 — Arquitectura y Seguridad](../01-arquitectura/01-arquitectura-y-seguridad.md)
* [02 — Contrato `delivery_manifest.json` v1.0](../02-contratos/01-contrato-delivery-manifest.md)
* [Estándar de Seguridad (SECURITY.md)](../../SECURITY.md)
* [Volver al Índice General](../00-indice-general.md)
