# Guía de Configuración — `mcp_meta_ads`

Conector MCP local para Meta Marketing API (`Graph API v22.0`).

## 1. Instalación del entorno

```bash
cd marketing/mcp_meta_ads
cp .env.example .env
uv sync
```

## 2. Obtención de credenciales en Meta Business Suite

1. **Crear Usuario del Sistema:**
   * Ingresa a `https://business.facebook.com/settings` -> **Usuarios -> Usuarios del sistema** -> **Agregar**.
   * Asigna un nombre (ej. `MCP_Meta_Ads`) y rol **Empleado** (o **Administrador** si el límite del portfolio lo permite).
2. **Asignar activos con Control Total:**
   * En el usuario recién creado, selecciona **Asignar activos** y otorga acceso total sobre:
     * **Cuentas publicitarias:** tu cuenta (`act_...`)
     * **Páginas de Facebook:** la página del negocio (incluye su cuenta de Instagram vinculada)
     * **Apps:** la app de Meta Developers que emitiría el token
3. **Habilitar casos de uso en la App (`developers.facebook.com/apps`):**
   * Abre tu app -> **Casos de uso** -> agrega:
     * *Crear y administrar anuncios con la API de marketing*
     * *Medir datos de rendimiento de los anuncios con la API de marketing*
     * *Administrar todos los aspectos de tu página*
   * En **Configuración de la app -> Básica**, completa **Dominios de la app**, **URL de la política de privacidad**, **URL de Condiciones del servicio** y **Categoría**.
   * En el menú izquierdo ve a **Publicar** y cambia la app a estado **Publicada** (*Live*).
4. **Generar token permanente:**
   * Vuelve a **Usuarios del sistema** -> **Generar token** -> elige tu app -> vencimiento **Nunca** -> marca:
     * `ads_management`
     * `ads_read`
     * `pages_read_engagement`
     * `pages_show_list`
   * Copia el token en `.env` (`META_ACCESS_TOKEN=...`) junto con `META_AD_ACCOUNT_ID=act_...`.

## 3. Errores frecuentes y solución

| Código / Error | Causa | Solución |
|---|---|---|
| `subcode 1885183` (*app en modo de desarrollo*) | La app de Meta Developers sigue en modo *Desarrollo* al intentar crear creatividades (`adcreatives`). | Completa la URL de política de privacidad y publica la app en **Publicar** dentro de `developers.facebook.com/apps`. |
| `subcode 1870227` (*advantage_audience requerido*) | Graph API v22.0 exige declarar `targeting_automation.advantage_audience` (`0` o `1`) al crear conjuntos de anuncios. | Ya gestionado automáticamente por `meta_create_adset` (`advantage_audience=False` por defecto). |
| `(#100) Param instagram_actor_id must be a valid Instagram account id` | En v22.0 las cuentas profesionales de Instagram usan `instagram_user_id` dentro de `object_story_spec`. | Ya gestionado automáticamente por `meta_create_video_ad`. |
| `(#2923012)` (*Cuenta de WhatsApp Business obligatoria*) | El destino es chat de WhatsApp, pero el número seleccionado es personal o de prueba. | Usa un número verificado en WhatsApp Business o dirige el anuncio a sitio web (`LANDING_PAGE_VIEWS`). |

## 4. Operación Multi-Cliente e Integración con `delivery_manifest.json`

* **Multi-cliente:** crea `.env.<client_id>` junto a `.env` (ej. `.env.cliente_acme`, bloqueado por `.gitignore`) y pasa `client_id="cliente_acme"` en cualquier herramienta. Usa `meta_list_profiles()` para listar perfiles locales sin exponer secretos.
* **Subida desde `video_pipeline`:** `meta_upload_from_manifest(manifest_path, target_id="instagram_reels", client_id="cliente_acme")` valida versión `1.0`, coincidencia de `client_id`, `allowed_platforms=("instagram", "facebook")` y `sha256` antes de subir video/imagen y portada.

## 5. Registro en `mcp_config.json`

```json
"meta_ads": {
  "command": "<RUTA>/MCPs/marketing/mcp_meta_ads/.venv/Scripts/python.exe",
  "args": ["<RUTA>/MCPs/marketing/mcp_meta_ads/server.py"]
}
```
