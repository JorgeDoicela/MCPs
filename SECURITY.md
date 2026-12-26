# Estándar de Seguridad y Contribución — `MCPs`

Todo servidor MCP agregado a este repositorio debe cumplir obligatoriamente estas reglas antes de realizar cualquier commit o `push`.

## 1. Aislamiento de Secretos
* **Archivos `.env` excluidos:** Todos los secretos residen exclusivamente en `<categoria>/<mcp>/.env`, bloqueados por el `.gitignore` raíz (`.env`, `.env.*`, `!.env.example`, `*client_secret*.json`, `*credentials*.json`, `*.pem`, `*.key`).
* **Solo plantillas versionadas:** Cada servidor incluye un `.env.example` con placeholders genéricos (nunca IDs de cuentas reales, tokens ni correos personales).
* **Auditoría obligatoria previa a push:**
  ```powershell
  git ls-tree -r --name-only HEAD | Select-String "(^|/)\.env($|\.(?!example))"
  git grep -n -E "EAAV|EAAG|AIza|GOCSPX-|ghp_|github_pat_|sk-" HEAD -- ":!*.jar" ":!*.class" ":!*.pta" ":!uv.lock"
  ```
  Si un token llega a registrarse en el historial de Git, debe **revocarse inmediatamente** en la plataforma emisora.

## 2. Transporte Seguro de Credenciales
* Los tokens deben enviarse únicamente mediante encabezados HTTP (`Authorization: Bearer <token>`, `Access-Token`, `developer-token`), nunca como parámetros en la URL (`?access_token=...`) para evitar exposición en logs de clientes HTTP.

## 3. Operaciones con Impacto Financiero o Destructivo
* Toda herramienta que cree campañas, conjuntos, anuncios, cargos o envíos masivos debe inicializar los recursos en estado seguro por defecto (`PAUSED`, `DISABLE` o `dry_run=True`).
* La activación real (`ACTIVE` / `ENABLE`) debe quedar aislada en una herramienta explícita de cambio de estado que requiera confirmación humana previa.

## 4. Convención de Estructura para Nuevos MCPs
* Nombres de carpeta en `snake_case` con prefijo `mcp_` dentro de su dominio (`marketing/`, `networking/`, `payments/`, `crm/`, `ops/`).
* Entorno aislado por servidor (`pyproject.toml`, `uv.lock`, `.env.example`, `.gitignore`, `SETUP.md`, `server.py`).
* Sin coordenadas geográficas, IDs de cliente ni rutas absolutas del equipo del desarrollador dentro del código fuente.
