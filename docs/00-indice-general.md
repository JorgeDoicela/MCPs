# Índice General de Documentación Técnica — `MCPs`

Este documento constituye el catálogo maestro de la biblioteca documental Docs-as-Code del repositorio de servidores Model Context Protocol (MCP) locales.

---

## 1. Mapeo de Módulos Documentales

| Módulo | Ruta | Descripción Técnica |
| :--- | :--- | :--- |
| **01** | [01-arquitectura/01-arquitectura-y-seguridad.md](./01-arquitectura/01-arquitectura-y-seguridad.md) | Organización por dominios, núcleo compartido (`shared/mcp_common.py`), aislamiento multi-cliente (`.env.<client_id>`), compactación de respuestas, estándares de seguridad y CI. |
| **02** | [02-contratos/01-contrato-delivery-manifest.md](./02-contratos/01-contrato-delivery-manifest.md) | Especificación del contrato `delivery_manifest.json` v1.0 consumido desde `video_pipeline`, validaciones de integridad SHA-256, bloqueo multi-cliente y soporte de carruseles. |
| **03** | [03-guia-desarrollo/01-crear-nuevo-mcp.md](./03-guia-desarrollo/01-crear-nuevo-mcp.md) | Plantilla estándar para agregar un nuevo servidor MCP, convenciones de dominio, pruebas unitarias offline con `httpx.MockTransport` y checklist obligatorio de seguridad. |

---

## 2. Guías de Configuración por Servidor (`SETUP.md`)

| Dominio | Servidor MCP | Guía de Configuración |
| :--- | :--- | :--- |
| **marketing** | `mcp_meta_ads` | [marketing/mcp_meta_ads/SETUP.md](../marketing/mcp_meta_ads/SETUP.md) |
| **marketing** | `mcp_meta_organic` | [marketing/mcp_meta_organic/SETUP.md](../marketing/mcp_meta_organic/SETUP.md) |
| **marketing** | `mcp_google_ads` | [marketing/mcp_google_ads/SETUP.md](../marketing/mcp_google_ads/SETUP.md) |
| **marketing** | `mcp_google_business_profile` | [marketing/mcp_google_business_profile/SETUP.md](../marketing/mcp_google_business_profile/SETUP.md) |
| **marketing** | `mcp_tiktok_ads` | [marketing/mcp_tiktok_ads/SETUP.md](../marketing/mcp_tiktok_ads/SETUP.md) |
| **marketing** | `mcp_tiktok_organic` | [marketing/mcp_tiktok_organic/SETUP.md](../marketing/mcp_tiktok_organic/SETUP.md) |
| **marketing** | `mcp_youtube` | [marketing/mcp_youtube/SETUP.md](../marketing/mcp_youtube/SETUP.md) |
| **crm** | `mcp_whatsapp_cloud` | [crm/mcp_whatsapp_cloud/SETUP.md](../crm/mcp_whatsapp_cloud/SETUP.md) |
| **networking** | `mcp_packet_tracer` | [networking/mcp_packet_tracer/SETUP.md](../networking/mcp_packet_tracer/SETUP.md) |

---

## 3. Navegación

* [Volver al README principal](../README.md)
* [Estándar de Seguridad (SECURITY.md)](../SECURITY.md)
