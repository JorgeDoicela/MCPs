"""Pruebas de gobernanza arquitectónica, `shared/http_utils.py` y `mcp_packet_tracer`."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

MCPS_ROOT = Path(__file__).resolve().parent.parent
if str(MCPS_ROOT) not in sys.path:
    sys.path.insert(0, str(MCPS_ROOT))

from shared.http_utils import (  # noqa: E402
    GoogleOAuthTokenCache,
    build_profiles_summary,
    parse_json_response,
    require_env_value,
)

DOMAINS = ("marketing", "crm", "networking")


def _iter_mcp_dirs() -> list[Path]:
    dirs: list[Path] = []
    for dom in DOMAINS:
        dom_dir = MCPS_ROOT / dom
        if not dom_dir.is_dir():
            continue
        for child in sorted(dom_dir.iterdir()):
            if child.is_dir() and child.name.startswith("mcp_"):
                dirs.append(child)
    return dirs


def _load_module(rel_path: str, module_name: str) -> Any:
    spec = importlib.util.spec_from_file_location(module_name, MCPS_ROOT / rel_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_mcp_follows_standard_structure_and_security_rules() -> None:
    mcp_dirs = _iter_mcp_dirs()
    assert len(mcp_dirs) >= 9

    for mcp_dir in mcp_dirs:
        assert (mcp_dir / "pyproject.toml").is_file(), f"Falta pyproject.toml en {mcp_dir}"
        assert (mcp_dir / ".gitignore").is_file(), f"Falta .gitignore en {mcp_dir}"
        assert (mcp_dir / ".env.example").is_file(), f"Falta .env.example en {mcp_dir}"
        assert (mcp_dir / "SETUP.md").is_file(), f"Falta SETUP.md en {mcp_dir}"

        server_candidates = [mcp_dir / "server.py", mcp_dir / "mcp_server" / "server.py"]
        server_file = next((p for p in server_candidates if p.is_file()), None)
        assert server_file is not None, f"Falta server.py en {mcp_dir}"

        src = server_file.read_text(encoding="utf-8")
        assert "load_dotenv(" not in src, f"Prohibido load_dotenv() en {server_file}"
        assert "os.environ[" not in src, f"Prohibido mutar os.environ en {server_file}"

        # Servidores REST (marketing/ y crm/) deben usar shared/ y no tener except Exception ciego
        if mcp_dir.parent.name in {"marketing", "crm"}:
            assert (mcp_dir / "uv.lock").is_file(), f"Falta uv.lock en {mcp_dir}"
            assert "shared.mcp_common" in src
            assert "shared.http_utils" in src
            assert "list_profiles" in src
            assert not re.search(r"except\s+Exception\b", src), (
                f"Captura ciega `except Exception` prohibida en {server_file}"
            )


def test_http_utils_parse_profiles_and_require_env(tmp_path: Path) -> None:
    ok_resp = httpx.Response(200, json={"ok": True, "id": "123"})
    assert parse_json_response(ok_resp) == {"ok": True, "id": "123"}

    html_resp = httpx.Response(502, text="<html>Bad Gateway</html>")
    assert parse_json_response(html_resp) == {
        "status_code": 502,
        "text": "<html>Bad Gateway</html>",
    }

    (tmp_path / ".env").write_text("TOKEN=default\n", encoding="utf-8")
    (tmp_path / ".env.acme").write_text("TOKEN=acme\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text("TOKEN=placeholder\n", encoding="utf-8")
    summary = build_profiles_summary(tmp_path)
    assert summary == {"has_default_env": True, "client_profiles": ["acme"]}

    assert (
        require_env_value({"MY_KEY": "val"}, "MY_KEY", base_dir=tmp_path, client_id="acme") == "val"
    )
    assert (
        require_env_value(
            {"MY_KEY": "val"}, "MY_KEY", base_dir=tmp_path, override="explicit", param_name="id"
        )
        == "explicit"
    )
    with pytest.raises(ValueError, match=r"\.env\.acme"):
        require_env_value({}, "MY_KEY", base_dir=tmp_path, client_id="acme")


def test_google_oauth_token_cache_isolation_and_non_json_error(tmp_path: Path) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode("utf-8")
        calls.append(body)
        if "ref_bad" in body:
            return httpx.Response(502, text="upstream down")
        token = "tok_a" if "ref_a" in body else "tok_b"
        return httpx.Response(200, json={"access_token": token, "expires_in": 3600})

    transport = httpx.MockTransport(handler)
    cache = GoogleOAuthTokenCache(
        service_name="TestGoogle",
        client_id_key="CID",
        client_secret_key="CSEC",
        refresh_token_key="RTOK",
    )

    env_a = {"CID": "ca", "CSEC": "sa", "RTOK": "ref_a"}
    env_b = {"CID": "cb", "CSEC": "sb", "RTOK": "ref_b"}

    tok_a1 = asyncio.run(
        cache.get_access_token(env_a, base_dir=tmp_path, client_id="client_a", transport=transport)
    )
    tok_a2 = asyncio.run(
        cache.get_access_token(env_a, base_dir=tmp_path, client_id="client_a", transport=transport)
    )
    tok_b = asyncio.run(
        cache.get_access_token(env_b, base_dir=tmp_path, client_id="client_b", transport=transport)
    )
    assert tok_a1 == tok_a2 == "tok_a"
    assert tok_b == "tok_b"
    assert len(calls) == 2  # client_a hit cache en la segunda llamada

    with pytest.raises(RuntimeError, match="Error OAuth2 TestGoogle"):
        asyncio.run(
            cache.get_access_token(
                {"CID": "cx", "CSEC": "sx", "RTOK": "ref_bad"},
                base_dir=tmp_path,
                client_id="bad",
                transport=transport,
            )
        )


def test_packet_tracer_mcp_protocol_and_cross_platform_classpath(monkeypatch) -> None:
    pt_mod = _load_module("networking/mcp_packet_tracer/mcp_server/server.py", "test_pt_srv")

    assert os.pathsep in pt_mod.CLASSPATH
    assert len(pt_mod.TOOLS) == 12

    captured: list[dict[str, Any]] = []
    monkeypatch.setattr(
        pt_mod,
        "send_response",
        lambda msg_id, result=None, error=None: captured.append(
            {"id": msg_id, "result": result, "error": error}
        ),
    )

    pt_mod.handle_message({"id": 1, "method": "initialize"})
    assert captured[-1]["result"]["serverInfo"]["name"] == "packet-tracer-mcp"

    pt_mod.handle_message({"id": 2, "method": "tools/list"})
    assert len(captured[-1]["result"]["tools"]) == 12

    monkeypatch.setattr(
        pt_mod, "run_bridge", lambda b_args: {"ok": True, "bridge_args": b_args, "devices": 2}
    )
    pt_mod.handle_message({"id": 3, "method": "tools/call", "params": {"name": "pt_ping"}})
    tool_payload = json.loads(captured[-1]["result"]["content"][0]["text"])
    assert tool_payload == {"ok": True, "bridge_args": ["ping"], "devices": 2}
    assert captured[-1]["result"]["isError"] is False

    pt_mod.handle_message({"id": 4, "method": "tools/call", "params": {"name": "pt_inexistente"}})
    assert captured[-1]["result"]["isError"] is True
