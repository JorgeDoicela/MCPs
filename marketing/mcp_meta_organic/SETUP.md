# Configuración — `mcp_meta_organic`

Servidor MCP local para publicación orgánica en **Facebook Pages** e **Instagram Business** (Graph API v22.0), compatible con perfiles multi-cliente (`.env.<client_id>`) y `delivery_manifest.json` v1.0 de `video_pipeline`.

## 1. Permisos requeridos en Meta Developers
* `pages_manage_posts`, `pages_read_engagement` (Facebook Pages).
* `instagram_basic`, `instagram_content_publish` (Instagram Business/Creator vinculado a la Página).

## 2. Instalación local
```bash
cd marketing/mcp_meta_organic
cp .env.example .env
# Para un cliente específico: cp .env.example .env.cliente_acme
uv sync
```

## 3. Nota técnica sobre Instagram Graph API (Staging opcional)
* **Facebook Pages** admite subida binaria directa desde disco local (`fb_publish_photo`, `fb_publish_video` con `published=False` por defecto).
* **Instagram Graph API** exige una URL HTTPS accesible públicamente al crear contenedores (`ig_create_media_container`, `ig_create_carousel_container`). Puedes:
  1. Pasar directamente una URL `https://...` pública, o
  2. Configurar opcionalmente `META_STAGING_DIR` + `META_STAGING_PUBLIC_BASE_URL` en `.env` (por ejemplo, una carpeta sincronizada a Cloudflare R2 o S3) para copiar el activo local automáticamente y obtener su URL HTTPS temporal.
* La publicación final en Instagram requiere invocar explícitamente `ig_publish_container` tras confirmar el estado `FINISHED`.
