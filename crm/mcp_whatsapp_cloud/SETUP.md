# Configuración — `mcp_whatsapp_cloud`

Servidor MCP local para **WhatsApp Cloud API oficial** de Meta, con perfiles multi-cliente (`.env.<client_id>`), validación de límites de medios (`<= 16 MB` video, `<= 5 MB` imagen) y consumo de `delivery_manifest.json` v1.0.

## 1. Instalación local
```bash
cd crm/mcp_whatsapp_cloud
cp .env.example .env
# Para un cliente: cp .env.example .env.cliente_acme
uv sync
```

## 2. Política de Seguridad
* `whatsapp_send_template_message` opera con **`dry_run=True` por defecto**: previsualiza el payload exacto sin enviar mensajes reales hasta recibir confirmación explícita (`dry_run=False`).
* Nota: Meta no ofrece API oficial para publicar en *Estados personales de WhatsApp*; para Estados utiliza los archivos optimizados `<= 15 MB` generados por `video_pipeline deliver --targets whatsapp_status`.
