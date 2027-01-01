# 02 — Contrato `delivery_manifest.json` v1.0

Este documento define las reglas de validación aplicadas por [`shared/mcp_common.py`](../../shared/mcp_common.py) cuando los servidores MCP consumen paquetes generados por `video_pipeline deliver`.

---

## 1. Propósito del Contrato

El manifiesto `delivery_manifest.json` actúa como frontera verificable entre la capa de producción (`video_pipeline`) y la capa de distribución (`MCPs`):

* Garantiza que un archivo producido para un cliente no pueda subirse por error a la cuenta de otro cliente.
* Evita subidas de archivos corruptos, truncados o modificados tras el empaquetado.
* Confinamiento estricto de rutas: todas las referencias de medios son relativas al directorio que contiene el manifiesto.

---

## 2. Reglas de Validación Obligatorias

| Comprobación | Implementación | Comportamiento ante Fallo |
| :--- | :--- | :--- |
| **Versión de esquema** | `schema_version == "1.0"` | `ValueError` (versión no soportada). |
| **Coincidencia de cliente** | `manifest.client_id == expected_client_id` (cuando ambos están presentes) | `ValueError` (bloqueo de seguridad multi-cliente). |
| **Plataforma permitida** | `item.platform in allowed_platforms` | Excluido de candidatos; `ValueError` si no hay coincidencia. |
| **Desambiguación** | Si coinciden >1 entregables y no se pasa `deliverable_id` | `ValueError` solicitando `deliverable_id` o `target_id` exacto. |
| **Preflight técnico** | `item.preflight_passed is True` | `ValueError` reportando `item.errors`. |
| **Confinamiento de rutas** | Sin rutas absolutas ni `..` (`is_relative_to(base_dir)`) | `ValueError` (bloqueo de *path traversal*). |
| **Integridad de bytes y hash** | `size_bytes` exacto + `compute_file_sha256(file_path) == specs.sha256` | `ValueError` (integridad fallida). |

---

## 3. Estructura Mínima Esperada

```json
{
  "schema_version": "1.0",
  "client_id": "cliente_acme",
  "project_slug": "lanzamiento-q1",
  "brand": "Acme",
  "deliverables": [
    {
      "id": "instagram_reels_main",
      "target_id": "instagram_reels",
      "platform": "instagram",
      "path": "instagram_reels/video.mp4",
      "thumbnail_path": "instagram_reels/thumb.jpg",
      "subtitles_path": "instagram_reels/subtitles.srt",
      "preflight_passed": true,
      "specs": {
        "size_bytes": 4194304,
        "sha256": "<hex-sha256-64-chars>"
      },
      "copy": {
        "title": "Lanzamiento Q1",
        "caption": "Descripción breve del lanzamiento.",
        "hashtags": ["#producto", "#lanzamiento"]
      }
    }
  ]
}
```

---

## 4. Carruseles (`load_and_verify_manifest_carousel`)

Para publicaciones multi-imagen (`mcp_meta_organic`), `load_and_verify_manifest_carousel()` valida:

1. Versión `1.0` y coincidencia de `client_id`.
2. Filtrado por `target_id` (por defecto `instagram_feed`).
3. Entre **2 y 10 diapositivas** con `preflight_passed: true`, tamaño exacto y SHA-256 válido en cada archivo.
4. Extracción del bloque `copy` desde la primera diapositiva.

---

## 5. Enlaces Relacionados

* [01 — Arquitectura y Seguridad](../01-arquitectura/01-arquitectura-y-seguridad.md)
* [03 — Guía para crear un nuevo servidor MCP](../03-guia-desarrollo/01-crear-nuevo-mcp.md)
* [Volver al Índice General](../00-indice-general.md)
