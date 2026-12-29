# Configuración — `mcp_google_business_profile`

Servidor MCP local para **Google Business Profile API** (publicaciones locales, ofertas y medios de ficha en Google), con perfiles multi-cliente (`.env.<client_id>`) y consumo validado de `delivery_manifest.json` v1.0.

## 1. Instalación local
```bash
cd marketing/mcp_google_business_profile
cp .env.example .env
# Para un cliente: cp .env.example .env.cliente_acme
uv sync
```

## 2. Política de Seguridad
* `gbp_create_local_post` y `gbp_prepare_post_from_manifest` operan con **`dry_run=True` por defecto** para revisar el contenido antes de publicarlo en la ficha pública de Google (`dry_run=False`).
