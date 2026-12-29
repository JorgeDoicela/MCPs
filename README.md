# MCPs — Colección Modular de Servidores MCP Locales

Repositorio centralizado de servidores Model Context Protocol (MCP) 100% locales, sin intermediarios SaaS, con aislamiento multi-cliente mediante `.env.<client_id>` y consumo validado de `delivery_manifest.json` v1.0 generado por `video_pipeline`.

## Estructura Actual

```text
MCPs/
├── .github/workflows/ci.yml              # CI automático: pytest + auditoría de secretos SECURITY.md
├── .gitignore                            # Bloqueo estricto de secretos (.env, .env.*, keys)
├── LICENSE                               # MIT
├── SECURITY.md                           # Estándar obligatorio de seguridad para todos los MCPs
├── README.md                             # Índice general y despliegue
├── shared/
│   └── mcp_common.py                     # Aislamiento multi-cliente (.env.<client_id>) + validador SHA-256 de delivery_manifest.json
├── marketing/
│   ├── mcp_meta_ads/                     # Meta Marketing API v22.0 (PAUSED por defecto)
│   ├── mcp_meta_organic/                 # Facebook Pages + Instagram Graph (borradores/contenedores + staging opcional)
│   ├── mcp_google_ads/                   # Google Ads API v19 + GAQL + Image Assets (PAUSED por defecto)
│   ├── mcp_google_business_profile/      # Google Business Profile Local Posts (dry_run=True por defecto)
│   ├── mcp_tiktok_ads/                   # TikTok Marketing API v1.3 + Spark Ads (DISABLE por defecto)
│   ├── mcp_tiktok_organic/               # TikTok Content Posting API v2 (subida multi-chunk a Inbox/Borradores)
│   └── mcp_youtube/                      # YouTube Data API v3 Resumable Upload (private por defecto)
├── crm/
│   └── mcp_whatsapp_cloud/               # WhatsApp Cloud API oficial (dry_run=True por defecto, límites 16MB/5MB)
├── networking/
│   └── mcp_packet_tracer/                # Automatización Cisco Packet Tracer
└── tests/                                # Suite de pruebas unitarias con httpx.MockTransport
```

## Cobertura Multiplataforma (Orgánico + Ads + CRM)

| Plataforma | Pauta (Ads) | Orgánico / Mensajería | Estado Seguro por Defecto |
| :--- | :--- | :--- | :--- |
| **Facebook / Instagram** | [mcp_meta_ads](marketing/mcp_meta_ads/SETUP.md) | [mcp_meta_organic](marketing/mcp_meta_organic/SETUP.md) | `PAUSED` / `published=False` / contenedor sin publicar |
| **YouTube** | Vía Google Ads | [mcp_youtube](marketing/mcp_youtube/SETUP.md) | `privacyStatus="private"` |
| **TikTok** | [mcp_tiktok_ads](marketing/mcp_tiktok_ads/SETUP.md) | [mcp_tiktok_organic](marketing/mcp_tiktok_organic/SETUP.md) | `DISABLE` / `INBOX_DRAFT` |
| **Google** | [mcp_google_ads](marketing/mcp_google_ads/SETUP.md) | [mcp_google_business_profile](marketing/mcp_google_business_profile/SETUP.md) | `PAUSED` / `dry_run=True` |
| **WhatsApp** | Click-to-WhatsApp vía Meta Ads | [mcp_whatsapp_cloud](crm/mcp_whatsapp_cloud/SETUP.md) | `dry_run=True` |

## Operación Multi-Cliente (Agencia) y Uso Personal

1. **Uso personal / comunidad:** crea `.env` a partir de `.env.example` dentro del servidor MCP que necesites y omite `client_id`.
2. **Operación multi-cliente:** crea `.env.<client_id>` (por ejemplo `.env.cliente_acme`, ya bloqueado por `.gitignore`) dentro de cada servidor MCP y pasa `client_id="cliente_acme"` en las herramientas.
   * `shared/mcp_common.py` carga cada perfil con `dotenv_values()` en un diccionario aislado por llamada (nunca muta `os.environ`) y los clientes OAuth2 mantienen cachés de token separados por `client_id`.
   * Cada servidor expone `*_list_profiles()` para consultar perfiles configurados sin exponer secretos.
3. **Integración con `video_pipeline`:** todas las herramientas `*_from_manifest` validan `schema_version == "1.0"`, coincidencia estricta de `client_id`, `allowed_platforms`, `preflight_passed`, rutas confinadas y `sha256` antes de subir archivos.
4. **Compactado automático de respuestas (ahorro de tokens):** las consultas de listados e insights en los MCPs de Ads aplican `compact_records` / `strip_empty_fields` desde `shared/mcp_common.py`, eliminando campos vacíos y acotando listas grandes (`truncated`, `returned`, `total`) para no saturar el contexto del agente.

## Instalación y Pruebas Locales

```bash
# Instalar un servidor específico
cd marketing/mcp_youtube
cp .env.example .env
uv sync

# Ejecutar la suite completa de tests (100% offline con mocks HTTP)
cd ../..
uv run --with pytest --with httpx --with python-dotenv --with mcp pytest -v tests
```

## Principios de Seguridad Operativa

Consulta el estándar completo en [SECURITY.md](SECURITY.md): cero secretos en Git, autenticación exclusivamente por cabeceras HTTP y creación de recursos siempre en estado no público / no facturable.
