"""Preflight 02: Verify MCP SDK v2.3.0 mounted FastAPI lifespan, TransportSecuritySettings,
Host/Origin guards, and Dual-Era (2026-07-28 + 2025-11-25) Streamable HTTP compatibility.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import socket
import subprocess
import threading
from collections.abc import AsyncIterator

import httpx
import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from mcp import Client
from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def build_test_app(port: int) -> FastAPI:
    mcp_srv = MCPServer(
        name="contextbridge-preflight",
        version="0.1.0",
        instructions="Preflight verification server.",
    )

    @mcp_srv.tool()
    def ping_broker(name: str = "orion-ld") -> dict[str, str]:
        """Return deterministic broker probe payload."""
        return {"broker": name, "status": "preflight_ok"}

    mcp_asgi = mcp_srv.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=False,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[f"127.0.0.1:{port}", f"localhost:{port}"],
            allowed_origins=[f"http://127.0.0.1:{port}", f"http://localhost:{port}"],
        ),
    )

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        async with mcp_srv.session_manager.run():
            yield

    app = FastAPI(lifespan=lifespan)

    @app.get("/healthz")
    async def healthz() -> JSONResponse:
        return JSONResponse({"status": "ok"})

    app.mount("/", mcp_asgi)
    return app


async def run_checks() -> None:
    port = _free_port()
    app = build_test_app(port)
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{port}"
    async with httpx.AsyncClient(timeout=5.0) as client:
        for _ in range(40):
            try:
                r = await client.get(f"{base}/healthz")
                if r.status_code == 200:
                    break
            except httpx.HTTPError:
                await asyncio.sleep(0.1)
        else:
            raise RuntimeError("Preflight ASGI server did not start")

        # 1. Host allowlist / DNS-rebinding check -> 421 Misdirected Request
        r_host = await client.post(
            f"{base}/mcp",
            headers={"Host": "evil.example.com", "Content-Type": "application/json"},
            content=b"{}",
        )
        print("Host spoofing check:", r_host.status_code)
        assert r_host.status_code == 421, f"Expected 421, got {r_host.status_code}"

        # 2. Origin allowlist check -> 403 Forbidden
        r_origin = await client.post(
            f"{base}/mcp",
            headers={"Origin": "https://evil.example.com", "Content-Type": "application/json"},
            content=b"{}",
        )
        print("Origin spoofing check:", r_origin.status_code)
        assert r_origin.status_code == 403, f"Expected 403, got {r_origin.status_code}"

    # 3. Official MCP Python SDK Client (auto / 2026-07-28 stateless discover + tool call)
    async with Client(f"{base}/mcp") as mcp_client:
        tools = await mcp_client.list_tools()
        result = await mcp_client.call_tool("ping_broker", {"name": "stellio"})
        print(
            "MCP Client protocol_version:",
            mcp_client.protocol_version,
            "tools:",
            [t.name for t in tools.tools],
            "call_result:",
            result.structured_content or [c.text for c in result.content if hasattr(c, "text")],
        )

    # 4. Legacy 2025-11-25 initialize handshake over POST /mcp
    async with httpx.AsyncClient(timeout=5.0) as client:
        init_payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "legacy-probe", "version": "1.0.0"},
            },
        }
        r_leg = await client.post(
            f"{base}/mcp",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
            json=init_payload,
        )
        print(
            "Legacy 2025-11-25 initialize status:",
            r_leg.status_code,
            "session_header:",
            bool(r_leg.headers.get("mcp-session-id")),
        )
        assert r_leg.status_code == 200

    # 5. Official @modelcontextprotocol/inspector CLI smoke test
    proc = subprocess.run(  # noqa: ASYNC221, S603 - fixed argv, one-off preflight smoke test
        [  # noqa: S607 - npx is resolved from PATH on purpose
            "npx",
            "--yes",
            "@modelcontextprotocol/inspector@2.17.0",
            "--cli",
            f"{base}/mcp",
            "--transport",
            "http",
            "--method",
            "tools/list",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    print("MCP Inspector CLI exit:", proc.returncode)
    if proc.returncode != 0:
        print("Inspector stderr:", proc.stderr[:400])
        raise RuntimeError("Inspector CLI failed")
    parsed = json.loads(proc.stdout)
    print("Inspector tools/list count:", len(parsed.get("tools", [])))

    server.should_exit = True
    thread.join(timeout=5)


if __name__ == "__main__":
    asyncio.run(run_checks())
