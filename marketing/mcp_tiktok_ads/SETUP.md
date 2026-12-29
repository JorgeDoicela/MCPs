# Guía de Configuración — `mcp_tiktok_ads`

Conector MCP local para TikTok Marketing API (`v1.3`), con soporte nativo para **Spark Ads**.

## 1. Instalación del entorno

```bash
cd marketing/mcp_tiktok_ads
cp .env.example .env
uv sync
```

## 2. Obtención de credenciales

1. **Cuenta publicitaria:**
   * Crea o abre tu cuenta en `https://ads.tiktok.com/` y copia tu **Advertiser ID** numérico (`TIKTOK_ADVERTISER_ID`).
2. **App de TikTok Marketing API:**
   * Regístrate en `https://business-api.tiktok.com/` -> crea una aplicación de tipo **Marketing API**.
   * Solicita los scopes de gestión de anuncios, biblioteca de medios y reportes (`Ad Account Management`, `Ads Management`, `Reporting`, `Video Upload`).
   * Tras la aprobación (1 a 3 días hábiles), autoriza tu cuenta publicitaria mediante el flujo OAuth de TikTok y guarda el token en `TIKTOK_ACCESS_TOKEN`.

## 3. Flujo Spark Ads (anunciar desde la cuenta de un tercero sin contraseña)

Cuando el perfil de TikTok pertenece a un cliente y tú administras la pauta desde tu propio Ads Manager:

1. El propietario de la cuenta publica el video orgánicamente en TikTok.
2. En el video toca **`...` -> Configuración de anuncios -> Autorización de anuncios** y genera un **Código de video** (7, 30 o 60 días).
3. Ejecuta `tiktok_authorize_spark_ad(auth_code="<CODIGO>")` para registrar el video y obtener su `item_id`.
4. Crea el anuncio con `tiktok_create_ad(..., tiktok_item_id="<ITEM_ID>")`. El anuncio se publica mostrando el perfil orgánico del cliente y en estado `DISABLE` (pausado) hasta confirmación manual.

## 4. Notas operativas

* TikTok Ads suele exigir un presupuesto diario mínimo por grupo de anuncios (habitualmente `$20 USD` en cuentas estándar).
* Debes pasar `location_ids` explícitos de TikTok Ads en `tiktok_create_adgroup`.

## 5. Operación Multi-Cliente e Integración con `delivery_manifest.json`

* **Multi-cliente:** crea `.env.<client_id>` junto a `.env` (bloqueado por `.gitignore`) y pasa `client_id` en cualquier herramienta. Usa `tiktok_list_profiles()` para verificar perfiles locales sin exponer secretos.
* **Subida desde `video_pipeline`:** `tiktok_upload_from_manifest(manifest_path, target_id="tiktok", client_id="...")` verifica `client_id`, plataforma `tiktok`, `preflight_passed` y `sha256` antes de subir el MP4.

## 6. Registro en `mcp_config.json`

```json
"tiktok_ads": {
  "command": "<RUTA>/MCPs/marketing/mcp_tiktok_ads/.venv/Scripts/python.exe",
  "args": ["<RUTA>/MCPs/marketing/mcp_tiktok_ads/server.py"]
}
```
