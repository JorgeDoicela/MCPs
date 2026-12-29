# Guía de Configuración — `mcp_google_ads`

Conector MCP local para Google Ads API (`REST v19` + consultas GAQL).

## 1. Instalación del entorno

```bash
cd marketing/mcp_google_ads
cp .env.example .env
uv sync
```

## 2. Obtención de credenciales

1. **Developer Token (Cuenta Administradora / MCC):**
   * Crea o abre una cuenta de administrador en `https://ads.google.com/home/tools/manager-accounts/`.
   * Ve a **Herramientas -> Centro de API** y solicita tu **Developer Token**.
   * El nivel *Test Account* se otorga de inmediato; para cuentas reales solicita **Basic Access** (gratuito, aprobación típica de 1 a 3 días hábiles).
2. **Credenciales OAuth2 en Google Cloud Console:**
   * En `https://console.cloud.google.com/` crea o selecciona un proyecto.
   * Ve a **APIs y servicios -> Biblioteca** y habilita **Google Ads API**.
   * Configura la **Pantalla de consentimiento de OAuth** (tipo Externo, agrega tu correo como usuario de prueba si está en pruebas).
   * En **Credenciales -> Crear credenciales -> ID de cliente de OAuth** elige **Aplicación de escritorio** y guarda `GOOGLE_ADS_CLIENT_ID` y `GOOGLE_ADS_CLIENT_SECRET`.
3. **Generar Refresh Token:**
   * Autoriza el scope `https://www.googleapis.com/auth/adwords` usando OAuth2 Playground o un flujo local con tu `CLIENT_ID` y `CLIENT_SECRET` y guarda el `refresh_token` en `GOOGLE_ADS_REFRESH_TOKEN`.
4. **Customer ID:**
   * Copia el ID de tu cuenta de Google Ads **sin guiones** (ej. `1234567890`) en `GOOGLE_ADS_CUSTOMER_ID`.
   * Si accedes mediante una cuenta administradora (MCC), coloca también el ID del MCC sin guiones en `GOOGLE_ADS_LOGIN_CUSTOMER_ID`.

## 3. Notas operativas

* Toda campaña creada con `google_ads_create_search_campaign` se guarda en estado `PAUSED` y aplica radio geográfico exacto (`proximity` en kilómetros) con `positiveGeoTargetType: PRESENCE`.
* Los anuncios adaptables de búsqueda (`google_ads_create_ad_group_with_keywords`) requieren al menos 3 titulares (máximo 30 caracteres) y 2 descripciones (máximo 90 caracteres).

## 4. Operación Multi-Cliente, Assets de Imagen e Integración con `delivery_manifest.json`

* **Multi-cliente:** crea `.env.<client_id>` junto a `.env` (bloqueado por `.gitignore`) y pasa `client_id` en las herramientas; la caché OAuth2 se mantiene estrictamente aislada por cliente. Usa `google_ads_list_profiles()` para listar perfiles disponibles.
* **Creatividades de imagen:** `google_ads_upload_image_asset` y `google_ads_upload_from_manifest` suben assets `IMAGE_PNG`/`IMAGE_JPEG` (Display / Performance Max) validando `client_id`, plataforma `google` y `sha256`.

## 5. Registro en `mcp_config.json`

```json
"google_ads": {
  "command": "<RUTA>/MCPs/marketing/mcp_google_ads/.venv/Scripts/python.exe",
  "args": ["<RUTA>/MCPs/marketing/mcp_google_ads/server.py"]
}
```
