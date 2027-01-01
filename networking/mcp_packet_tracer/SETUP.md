# Configuración — `mcp_packet_tracer`

Servidor MCP local por `stdio` que automatiza topologías, enlaces y comandos CLI IOS en **Cisco Packet Tracer** mediante un bridge IPC en Java (`PtBridge`).

## Requisitos Previos

* **Cisco Packet Tracer** instalado con soporte ExApp / IPC habilitado.
* **Java (JDK/JRE 11+)** disponible en `PATH` (`java -version`).
* **Python 3.11+** (sin dependencias externas; utiliza exclusivamente biblioteca estándar).

## Instalación de la ExApp en Packet Tracer

1. Abre Cisco Packet Tracer.
2. En el menú superior, ve a `Extensions -> IPC -> Configure Apps -> Add`.
3. Selecciona el archivo `exapp/pt-mcp-exapp.pta` (o `exapp/pt-mcp-exapp.xml`) dentro de esta carpeta.
4. Habilita la aplicación y verifica que el puerto IPC local esté activo.

## Registro en Cliente MCP

```json
{
  "mcpServers": {
    "packet_tracer": {
      "command": "python",
      "args": ["<ruta-al-repo>/networking/mcp_packet_tracer/mcp_server/server.py"]
    }
  }
}
```

## Variables de Entorno Opcionales

Consulta [`.env.example`](./.env.example). El bridge IPC (`PtBridge`) acepta:

* `PT_HOST` (defecto: `127.0.0.1`): host donde escucha Packet Tracer.
* `PT_PORT` (opcional): puerto IPC fijo (si se omite, sondea desde `39000`).
* `PT_APP_SECRET` (opcional): clave de autenticación IPC si se personaliza en la ExApp.

## Herramientas Expuestas

| Herramienta | Propósito |
| :--- | :--- |
| `pt_ping` | Verifica conectividad IPC y devuelve conteo de dispositivos y enlaces. |
| `pt_list_devices` | Lista dispositivos presentes en la topología activa. |
| `pt_get_device_ports` | Inspecciona puertos, MAC, estado `up/down`, IP y máscara de un dispositivo. |
| `pt_list_links` | Lista enlaces físicos/lógicos actuales. |
| `pt_add_device` / `pt_remove_device` | Crea o elimina dispositivos en el canvas lógico. |
| `pt_add_link` / `pt_auto_connect` / `pt_remove_link` | Conecta o desconecta puertos entre dispositivos. |
| `pt_send_cli` | Ejecuta comandos secuenciales en la consola CLI IOS de un router o switch. |
| `pt_set_port_ip` | Configura IPv4 y máscara de subred en un puerto. |
| `pt_save_file` | Guarda la topología actual (opcionalmente en una ruta `.pkt`). |
