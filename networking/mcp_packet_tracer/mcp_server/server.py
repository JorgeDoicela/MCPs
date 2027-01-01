import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
BRIDGE_OUT = BASE_DIR / "bridge" / "out"
LIB_DIR = BASE_DIR / "lib"
CLASSPATH = f"{BRIDGE_OUT}{os.pathsep}{LIB_DIR}/*"
PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "pt_ping",
        "description": "Verifica la conexión IPC con Cisco Packet Tracer y devuelve el número de dispositivos y enlaces.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "pt_list_devices",
        "description": "Lista todos los dispositivos presentes en la topología abierta de Packet Tracer.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "pt_get_device_ports",
        "description": "Obtiene los puertos de un dispositivo (nombre, MAC, estado up/down, IP, máscara y si tiene enlace).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "device_name": {
                    "type": "string",
                    "description": "Nombre del dispositivo en Packet Tracer (ej. Router0, R1, PC0).",
                }
            },
            "required": ["device_name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "pt_list_links",
        "description": "Lista los enlaces creados actualmente en la topología.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "pt_add_device",
        "description": "Agrega un dispositivo al espacio de trabajo lógico de Packet Tracer.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "device_type": {
                    "type": "string",
                    "description": "Tipo de dispositivo: ROUTER, SWITCH, MULTI_LAYER_SWITCH, PC, SERVER, LAPTOP, ACCESS_POINT, HUB, CLOUD, ASA.",
                },
                "model": {
                    "type": "string",
                    "description": "Modelo exacto en Packet Tracer (ej. 2911, 1941, 2960-24TT, 3560-24PS, PC-PT, Server-PT, Laptop-PT).",
                },
                "x": {
                    "type": "number",
                    "description": "Coordenada X en el canvas lógico.",
                    "default": 150,
                },
                "y": {
                    "type": "number",
                    "description": "Coordenada Y en el canvas lógico.",
                    "default": 150,
                },
                "name": {
                    "type": "string",
                    "description": "Nombre opcional para renombrar el dispositivo tras crearlo.",
                },
            },
            "required": ["device_type", "model"],
            "additionalProperties": False,
        },
    },
    {
        "name": "pt_remove_device",
        "description": "Elimina un dispositivo de la topología por su nombre.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "device_name": {
                    "type": "string",
                    "description": "Nombre del dispositivo a eliminar.",
                }
            },
            "required": ["device_name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "pt_add_link",
        "description": "Conecta dos puertos específicos de dos dispositivos con un tipo de cable.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "dev1": {"type": "string", "description": "Nombre del primer dispositivo."},
                "port1": {
                    "type": "string",
                    "description": "Puerto del primer dispositivo (ej. GigabitEthernet0/0, FastEthernet0).",
                },
                "dev2": {"type": "string", "description": "Nombre del segundo dispositivo."},
                "port2": {"type": "string", "description": "Puerto del segundo dispositivo."},
                "connect_type": {
                    "type": "string",
                    "description": "Tipo de conexión: ETHERNET_STRAIGHT, ETHERNET_CROSS, SERIAL, FIBER_SINGLEMODE, FIBER_MULTIMODE, CONSOLE, AUTO.",
                    "default": "AUTO",
                },
            },
            "required": ["dev1", "port1", "dev2", "port2"],
            "additionalProperties": False,
        },
    },
    {
        "name": "pt_auto_connect",
        "description": "Conecta automáticamente dos dispositivos usando el cable y puertos libres adecuados.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "dev1": {"type": "string", "description": "Nombre del primer dispositivo."},
                "dev2": {"type": "string", "description": "Nombre del segundo dispositivo."},
            },
            "required": ["dev1", "dev2"],
            "additionalProperties": False,
        },
    },
    {
        "name": "pt_remove_link",
        "description": "Elimina el enlace conectado a un puerto específico de un dispositivo.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "device_name": {"type": "string", "description": "Nombre del dispositivo."},
                "port_name": {"type": "string", "description": "Nombre del puerto a desconectar."},
            },
            "required": ["device_name", "port_name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "pt_send_cli",
        "description": "Envía uno o más comandos a la consola CLI IOS de un dispositivo y captura la salida.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "device_name": {
                    "type": "string",
                    "description": "Nombre del dispositivo (router o switch).",
                },
                "commands": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                    "description": "Lista ordenada de comandos a ejecutar en la CLI.",
                },
            },
            "required": ["device_name", "commands"],
            "additionalProperties": False,
        },
    },
    {
        "name": "pt_set_port_ip",
        "description": "Configura dirección IPv4 y máscara de subred directamente en un puerto de router o host.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "device_name": {"type": "string", "description": "Nombre del dispositivo."},
                "port_name": {
                    "type": "string",
                    "description": "Nombre del puerto (ej. FastEthernet0, GigabitEthernet0/0).",
                },
                "ip": {"type": "string", "description": "Dirección IPv4."},
                "mask": {"type": "string", "description": "Máscara de subred (ej. 255.255.255.0)."},
            },
            "required": ["device_name", "port_name", "ip", "mask"],
            "additionalProperties": False,
        },
    },
    {
        "name": "pt_save_file",
        "description": "Guarda la topología actual de Packet Tracer (opcionalmente en una ruta .pkt nueva).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Ruta absoluta opcional para guardar como .pkt.",
                }
            },
            "additionalProperties": False,
        },
    },
]


def run_bridge(bridge_args: list[str]) -> dict[str, Any]:
    cmd = ["java", "-cp", CLASSPATH, "PtBridge", *bridge_args]
    proc = subprocess.run(
        cmd,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    json_line = None
    for line in reversed(proc.stdout.splitlines()):
        stripped = line.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            json_line = stripped
            break

    if not json_line:
        err = proc.stderr.strip() or proc.stdout.strip() or f"Codigo de salida {proc.returncode}"
        return {"ok": False, "error": err}

    try:
        return json.loads(json_line)
    except json.JSONDecodeError as exc:
        return {"ok": False, "error": f"Respuesta JSON invalida: {exc}", "raw": json_line}


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "pt_ping":
        return run_bridge(["ping"])
    if name == "pt_list_devices":
        return run_bridge(["list-devices"])
    if name == "pt_get_device_ports":
        return run_bridge(["get-device-ports", args["device_name"]])
    if name == "pt_list_links":
        return run_bridge(["list-links"])
    if name == "pt_add_device":
        b_args = [
            "add-device",
            args["device_type"],
            args["model"],
            str(args.get("x", 150)),
            str(args.get("y", 150)),
        ]
        if args.get("name"):
            b_args.append(args["name"])
        return run_bridge(b_args)
    if name == "pt_remove_device":
        return run_bridge(["remove-device", args["device_name"]])
    if name == "pt_add_link":
        return run_bridge(
            [
                "add-link",
                args["dev1"],
                args["port1"],
                args["dev2"],
                args["port2"],
                args.get("connect_type", "AUTO"),
            ]
        )
    if name == "pt_auto_connect":
        return run_bridge(["auto-connect", args["dev1"], args["dev2"]])
    if name == "pt_remove_link":
        return run_bridge(["remove-link", args["device_name"], args["port_name"]])
    if name == "pt_send_cli":
        return run_bridge(["send-cli", args["device_name"], *args["commands"]])
    if name == "pt_set_port_ip":
        return run_bridge(
            ["set-port-ip", args["device_name"], args["port_name"], args["ip"], args["mask"]]
        )
    if name == "pt_save_file":
        b_args = ["save-file"]
        if args.get("path"):
            b_args.append(args["path"])
        return run_bridge(b_args)
    return {"ok": False, "error": f"Herramienta desconocida: {name}"}


def send_response(msg_id: Any, result: Any = None, error: dict[str, Any] | None = None) -> None:
    payload: dict[str, Any] = {"jsonrpc": "2.0", "id": msg_id}
    if error is not None:
        payload["error"] = error
    else:
        payload["result"] = result
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle_message(msg: dict[str, Any]) -> None:
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    if method == "notifications/initialized" or msg_id is None:
        return

    if method == "initialize":
        send_response(
            msg_id,
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "packet-tracer-mcp", "version": "1.0.0"},
            },
        )
        return

    if method == "ping":
        send_response(msg_id, {})
        return

    if method == "tools/list":
        send_response(msg_id, {"tools": TOOLS})
        return

    if method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments") or {}
        try:
            res = call_tool(tool_name, tool_args)
            is_err = not bool(res.get("ok", False))
            send_response(
                msg_id,
                {
                    "content": [
                        {"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=2)}
                    ],
                    "isError": is_err,
                },
            )
        except Exception as exc:
            send_response(
                msg_id,
                {
                    "content": [
                        {"type": "text", "text": json.dumps({"ok": False, "error": str(exc)})}
                    ],
                    "isError": True,
                },
            )
        return

    send_response(msg_id, error={"code": -32601, "message": f"Method not found: {method}"})


def main() -> None:
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        handle_message(msg)


if __name__ == "__main__":
    main()
