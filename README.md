# MCPs — Colección Modular de Servidores MCP Locales

Repositorio centralizado de servidores Model Context Protocol (MCP) 100% locales, sin intermediarios SaaS y con aislamiento estricto de credenciales mediante archivos `.env` locales ignorados por Git.

## Estructura del Repositorio

```text
MCPs/
├── marketing/
│   ├── mcp_meta_ads/        # Meta Marketing API (Graph API v22.0)
│   ├── mcp_google_ads/      # Google Ads API (REST v19 + GAQL)
│   └── mcp_tiktok_ads/      # TikTok Marketing API v1.3 (incluye Spark Ads)
└── networking/
    └── mcp_packet_tracer/   # Automatización Cisco Packet Tracer
```

## Principios de Seguridad Operativa

1. **Cero secretos en Git:** `.gitignore` bloquea `.env`, `.env.*`, `client_secret*.json`, `credentials*.json`, `*.pem` y `*.key`. Solo se versionan plantillas `.env.example`.
2. **Autenticación por cabeceras:** Todos los conectores envían tokens únicamente en encabezados HTTP (`Authorization: Bearer` / `Access-Token`), nunca en parámetros de URL.
3. **Estado seguro por defecto:** Toda creación de campañas, conjuntos o anuncios se inicializa en `PAUSED` (Meta/Google) o `DISABLE` (TikTok) para evitar gasto accidental antes de revisión humana.

## Instalación por Servidor (Python + `uv`)

Cada servidor dentro de `marketing/` mantiene su propio entorno aislado:

```bash
cd marketing/mcp_meta_ads
cp .env.example .env
# Completar credenciales locales en .env
uv sync
```

Repetir el mismo flujo para `marketing/mcp_google_ads` y `marketing/mcp_tiktok_ads`.

## Registro en `mcp_config.json`

Reemplaza `<RUTA_REPOS>` por la ruta absoluta donde clonaste este repositorio:

```json
{
  "mcpServers": {
    "meta_ads": {
      "command": "<RUTA_REPOS>/MCPs/marketing/mcp_meta_ads/.venv/Scripts/python.exe",
      "args": ["<RUTA_REPOS>/MCPs/marketing/mcp_meta_ads/server.py"]
    },
    "google_ads": {
      "command": "<RUTA_REPOS>/MCPs/marketing/mcp_google_ads/.venv/Scripts/python.exe",
      "args": ["<RUTA_REPOS>/MCPs/marketing/mcp_google_ads/server.py"]
    },
    "tiktok_ads": {
      "command": "<RUTA_REPOS>/MCPs/marketing/mcp_tiktok_ads/.venv/Scripts/python.exe",
      "args": ["<RUTA_REPOS>/MCPs/marketing/mcp_tiktok_ads/server.py"]
    },
    "packet_tracer": {
      "command": "python",
      "args": ["<RUTA_REPOS>/MCPs/networking/mcp_packet_tracer/mcp_server/server.py"]
    }
  }
}
```

## Requisitos de Credenciales por Plataforma

* **`mcp_meta_ads`:** System User Token en Meta Business Suite con `ads_management`, `ads_read`, `pages_read_engagement`, `pages_show_list` + `META_AD_ACCOUNT_ID` (`act_...`).
* **`mcp_google_ads`:** `GOOGLE_ADS_DEVELOPER_TOKEN` (MCC), credenciales OAuth2 (`GOOGLE_ADS_CLIENT_ID`, `GOOGLE_ADS_CLIENT_SECRET`, `GOOGLE_ADS_REFRESH_TOKEN`) y `GOOGLE_ADS_CUSTOMER_ID`.
* **`mcp_tiktok_ads`:** `TIKTOK_ACCESS_TOKEN` (app de TikTok Marketing API v1.3) y `TIKTOK_ADVERTISER_ID`. Soporta Spark Ads con códigos de autorización de terceros (`tiktok_authorize_spark_ad`).
