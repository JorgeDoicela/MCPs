# MCPs — Colección Modular de Servidores MCP Locales

Repositorio centralizado de servidores Model Context Protocol (MCP) 100% locales, sin intermediarios SaaS y con aislamiento estricto de credenciales mediante archivos `.env` locales ignorados por Git.

## Estructura Actual

```text
MCPs/
├── .gitignore                 # Bloqueo estricto de secretos y entornos
├── LICENSE                    # MIT
├── SECURITY.md                # Estándar obligatorio de seguridad para todos los MCPs
├── README.md                  # Índice general y despliegue
├── marketing/
│   ├── mcp_meta_ads/          # Meta Marketing API (Graph API v22.0) — ver SETUP.md
│   ├── mcp_google_ads/        # Google Ads API (REST v19 + GAQL) — ver SETUP.md
│   └── mcp_tiktok_ads/        # TikTok Marketing API v1.3 + Spark Ads — ver SETUP.md
└── networking/
    └── mcp_packet_tracer/     # Automatización Cisco Packet Tracer
```

## Guías de Configuración por Servidor

* **Meta Ads:** [marketing/mcp_meta_ads/SETUP.md](marketing/mcp_meta_ads/SETUP.md)
* **Google Ads:** [marketing/mcp_google_ads/SETUP.md](marketing/mcp_google_ads/SETUP.md)
* **TikTok Ads:** [marketing/mcp_tiktok_ads/SETUP.md](marketing/mcp_tiktok_ads/SETUP.md)
* **Política de seguridad y contribución:** [SECURITY.md](SECURITY.md)

## Principios de Seguridad Operativa

1. **Cero secretos en Git:** `.gitignore` bloquea `.env`, `.env.*`, `client_secret*.json`, `credentials*.json`, `*.pem` y `*.key`. Solo se versionan plantillas `.env.example`.
2. **Autenticación por cabeceras:** Todos los conectores envían tokens únicamente en encabezados HTTP (`Authorization: Bearer` / `Access-Token`), nunca en parámetros de URL.
3. **Estado seguro por defecto:** Toda creación de campañas, conjuntos o anuncios se inicializa en `PAUSED` (Meta/Google) o `DISABLE` (TikTok) para evitar gasto accidental antes de revisión humana.

## Instalación por Servidor (Python + `uv`)

```bash
cd marketing/mcp_meta_ads
cp .env.example .env
# Completar credenciales locales en .env según SETUP.md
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

## Roadmap Modular (Próximos Dominios)

El repositorio sigue una taxonomía por dominio para incorporar nuevos conectores locales bajo el mismo contrato de seguridad ([SECURITY.md](SECURITY.md)):

| Dominio | Servidores planificados | Caso de uso principal |
|---|---|---|
| `marketing/` | `mcp_google_business_profile`, `mcp_ga4_search_console` | Gestión de reseñas, horarios, publicaciones locales y analítica web/SEO. |
| `crm/` | `mcp_whatsapp_cloud` | Plantillas aprobadas, atención y notificaciones vía WhatsApp Cloud API oficial. |
| `payments/` | `mcp_stripe`, `mcp_payphone` | Consulta de cobros, conciliación y enlaces de pago en modo seguro. |
| `ops/` | `mcp_erp_facturacion` | Integración local con inventarios, catálogos y facturación electrónica. |
