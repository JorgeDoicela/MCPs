# MCPs — Colección Modular de Servidores MCP Locales

Repositorio centralizado de servidores Model Context Protocol (MCP) locales, organizados por dominio funcional, con aislamiento multi-cliente mediante `.env.<client_id>` y consumo validado de `delivery_manifest.json` v1.0 generado por `video_pipeline`.

---

## 1. Requisitos Previos

* **Python:** 3.11 o superior.
* **Gestor de entornos:** `uv` (`>= 0.5`).
* **Java (JDK/JRE 11+):** Solo requerido para `networking/mcp_packet_tracer`.

---

## 2. Inicio Rápido (Quickstart)

```bash
# 1. Seleccionar un servidor MCP y crear su archivo de entorno local (ignorado por Git)
cd marketing/mcp_youtube
cp .env.example .env

# 2. Instalar el entorno aislado reproducible desde uv.lock
uv sync

# 3. Volver a la raíz y validar formato, linting y suite completa de pruebas offline
cd ../..
uv run --with ruff ruff format --check shared tests crm marketing networking
uv run --with ruff ruff check shared tests crm marketing networking
uv run --with pytest --with httpx --with python-dotenv --with mcp pytest -v tests
```

---

## 3. Comandos Principales

| Tarea | Comando | Descripción |
| :--- | :--- | :--- |
| **Instalar un servidor MCP** | `uv sync --directory <dominio>/mcp_<servicio>` | Crea `.venv` aislado del servidor a partir de su `pyproject.toml` y `uv.lock`. |
| **Pruebas unitarias (offline)** | `uv run --with pytest --with httpx --with python-dotenv --with mcp pytest -v tests` | Ejecuta las 17 pruebas unitarias y de gobernanza arquitectónica (con `httpx.MockTransport` y sin llamadas de red). |
| **Linter (Ruff)** | `uv run --with ruff ruff check shared tests crm marketing networking` | Verifica reglas estáticas definidas en `pyproject.toml` raíz. |
| **Formato (Ruff)** | `uv run --with ruff ruff format --check shared tests crm marketing networking` | Comprueba formato uniforme en todos los servidores, `shared/` y `tests/`. |

---

## 4. Catálogo de Servidores MCP

| Dominio | Plataforma / Servicio | Pauta (Ads) | Orgánico / Operativo | Estado Seguro por Defecto |
| :--- | :--- | :--- | :--- | :--- |
| **marketing** | Facebook / Instagram | [mcp_meta_ads](marketing/mcp_meta_ads/SETUP.md) | [mcp_meta_organic](marketing/mcp_meta_organic/SETUP.md) | `PAUSED` / `published=False` / contenedor sin publicar |
| **marketing** | YouTube | Vía Google Ads | [mcp_youtube](marketing/mcp_youtube/SETUP.md) | `privacyStatus="private"` |
| **marketing** | TikTok | [mcp_tiktok_ads](marketing/mcp_tiktok_ads/SETUP.md) | [mcp_tiktok_organic](marketing/mcp_tiktok_organic/SETUP.md) | `DISABLE` / `INBOX_DRAFT` |
| **marketing** | Google | [mcp_google_ads](marketing/mcp_google_ads/SETUP.md) | [mcp_google_business_profile](marketing/mcp_google_business_profile/SETUP.md) | `PAUSED` / `dry_run=True` |
| **crm** | WhatsApp | Click-to-WhatsApp vía Meta Ads | [mcp_whatsapp_cloud](crm/mcp_whatsapp_cloud/SETUP.md) | `dry_run=True` |
| **networking** | Cisco Packet Tracer | — | [mcp_packet_tracer](networking/mcp_packet_tracer/SETUP.md) | Operación local IPC en topología activa |

---

## 5. Estructura del Repositorio

```text
MCPs/
├── .github/workflows/ci.yml              # CI multi-SO (Linux/Windows): auditoría de secretos, Ruff y pytest
├── .gitignore                            # Bloqueo estricto de secretos (.env, .env.*, keys)
├── pyproject.toml                        # Configuración raíz de Ruff y pytest para todo el monorepo
├── LICENSE                               # MIT
├── SECURITY.md                           # Estándar obligatorio de seguridad para todos los MCPs
├── README.md                             # Guía de entrada y referencia rápida
├── docs/                                 # Documentación técnica modular Docs-as-Code
│   ├── 00-indice-general.md
│   ├── 01-arquitectura/
│   │   └── 01-arquitectura-y-seguridad.md
│   ├── 02-contratos/
│   │   └── 01-contrato-delivery-manifest.md
│   └── 03-guia-desarrollo/
│       └── 01-crear-nuevo-mcp.md
├── shared/
│   ├── mcp_common.py                     # Aislamiento multi-cliente (.env.<client_id>), validador SHA-256 y compactación
│   └── http_utils.py                     # Parseo JSON seguro, resumen de perfiles, require_env_value y GoogleOAuthTokenCache
├── marketing/                            # 7 servidores MCP (Meta, Google, TikTok, YouTube)
├── crm/                                  # 1 servidor MCP (WhatsApp Cloud)
├── networking/                           # 1 servidor MCP (Cisco Packet Tracer)
└── tests/                                # Suite de pruebas unitarias offline con httpx.MockTransport
```

---

## 6. Documentación Técnica Detallada (Docs-as-Code)

Consulta el catálogo maestro:
* [Documentación Técnica Completa](docs/00-indice-general.md)

Módulos cubiertos:
1. [01 — Arquitectura y Seguridad](docs/01-arquitectura/01-arquitectura-y-seguridad.md): Fronteras del monorepo, `shared/mcp_common.py`, aislamiento `.env.<client_id>` y CI.
2. [02 — Contrato `delivery_manifest.json` v1.0](docs/02-contratos/01-contrato-delivery-manifest.md): Validaciones SHA-256, bloqueo multi-cliente y soporte de carruseles desde `video_pipeline`.
3. [03 — Guía para Crear un Nuevo Servidor MCP](docs/03-guia-desarrollo/01-crear-nuevo-mcp.md): Plantilla estándar, patrón de pruebas offline y checklist de seguridad.

---

## 7. Seguridad y Licencia

* **Seguridad de Secretos:** Consulta [SECURITY.md](SECURITY.md). Nunca se versionan archivos `.env` ni credenciales reales; los perfiles de cliente se aíslan en `<dominio>/<mcp>/.env.<client_id>` (bloqueados por `.gitignore` y auditados en CI).
* **Licencia:** [MIT](LICENSE).
