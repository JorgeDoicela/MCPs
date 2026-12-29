# Configuración — `mcp_youtube`

Servidor MCP local para **YouTube Data API v3** (videos largos y Shorts), con soporte multi-cliente (`.env.<client_id>`), caché OAuth2 aislada por cliente y consumo validado de `delivery_manifest.json` v1.0.

## 1. Requisitos en Google Cloud Console
1. Habilita **YouTube Data API v3** en tu proyecto de Google Cloud.
2. Crea credenciales OAuth 2.0 (Desktop App) y genera un `refresh_token` con scopes:
   * `https://www.googleapis.com/auth/youtube.upload`
   * `https://www.googleapis.com/auth/youtube.readonly`
   * `https://www.googleapis.com/auth/youtube` (solo si deseas cambiar privacidad con `youtube_update_privacy`).

## 2. Instalación local
```bash
cd marketing/mcp_youtube
cp .env.example .env
# Para un cliente: cp .env.example .env.cliente_acme
uv sync
```

## 3. Política de Seguridad
* Todo video subido con `youtube_upload_video` o `youtube_upload_from_manifest` se crea en **`privacyStatus="private"`** por defecto.
* Pasar un video a `unlisted` o `public` requiere invocar explícitamente `youtube_update_privacy` tras revisión humana.
* Las miniaturas se validan antes de enviarse contra el límite oficial de YouTube (`<= 2 MB`).
