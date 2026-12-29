# Configuración — `mcp_tiktok_organic`

Servidor MCP local para **TikTok Content Posting API v2**, con perfiles multi-cliente (`.env.<client_id>`) y consumo validado de `delivery_manifest.json` v1.0.

## 1. Instalación local
```bash
cd marketing/mcp_tiktok_organic
cp .env.example .env
# Para un cliente: cp .env.example .env.cliente_acme
uv sync
```

## 2. Política de Seguridad
* Todas las subidas (`tiktok_organic_upload_to_inbox`, `tiktok_organic_upload_from_manifest`) utilizan el endpoint oficial de **Inbox / Borradores** (`/v2/post/publish/inbox/video/init/`): el video llega a la bandeja del creador en la app de TikTok para revisión final y publicación manual, evitando publicaciones accidentales.
