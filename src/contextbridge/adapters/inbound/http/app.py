"""FastAPI ASGI composition mounting MCP SDK v2 streamable HTTP app & parent lifespan."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from contextbridge.domain import DomainError
from contextbridge.infrastructure.telemetry import traced_span


def _bounded_route_bucket(path: str) -> str:
    if path.startswith("/mcp"):
        return "/mcp"
    if path.startswith("/webhooks/brokers/"):
        return "/webhooks/brokers/{broker_id}"
    if path.startswith("/api/v1/"):
        parts = path.split("/", 4)
        return "/".join(parts[:4])
    if path in ("/healthz", "/readyz", "/metrics"):
        return path
    return "static_or_ui"


def create_asgi_app(
    *,
    mcp_server: MCPServer,
    http_router: Any,
    webhook_router: Any,
    allowed_hosts: list[str],
    allowed_origins: list[str],
    web_dist_dir: str | None = None,
    extra_lifespan_hooks: tuple[Any, Any] | None = None,
) -> FastAPI:
    """Build the unified ASGI application.

    Critically starts ``mcp_server.session_manager.run()`` inside the parent FastAPI
    lifespan because mounted Starlette sub-apps do not auto-run their own lifespans.
    """
    mcp_asgi = mcp_server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=False,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=allowed_hosts,
            allowed_origins=allowed_origins,
        ),
    )

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if extra_lifespan_hooks and extra_lifespan_hooks[0] is not None:
            await extra_lifespan_hooks[0]()
        async with mcp_server.session_manager.run():
            yield
        if extra_lifespan_hooks and extra_lifespan_hooks[1] is not None:
            await extra_lifespan_hooks[1]()

    app = FastAPI(
        title="Sensifai NGSI MCP",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next: Any) -> Any:
        bucket = _bounded_route_bucket(request.url.path)
        with traced_span(
            f"http.{request.method} {bucket}",
            attributes={"http.method": request.method, "http.route": bucket},
        ):
            response = await call_next(request)
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
            return response

    @app.exception_handler(DomainError)
    async def domain_error_handler(_request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content={
                "error": {
                    "code": exc.code.value,
                    "message": exc.message,
                    "retryable": exc.retryable,
                }
            },
        )

    # Register HTTP API and Webhook routes BEFORE mounting MCP sub-app at "/"
    app.include_router(webhook_router)
    app.include_router(http_router)

    # Serve built Vite SPA if present (registered before "/" MCP mount)
    if web_dist_dir:
        dist_path = Path(web_dist_dir)
        index_html = dist_path / "index.html"
        assets_dir = dist_path / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="web-assets")
        media_dir = dist_path / "media"
        if media_dir.is_dir():
            app.mount("/media", StaticFiles(directory=str(media_dir)), name="web-media")
        for static_name in ("logo.svg", "cover.svg"):
            static_file = dist_path / static_name
            if static_file.is_file():

                def _make_static_handler(file_path: Path) -> Any:
                    async def _serve_static() -> FileResponse:
                        return FileResponse(file_path)

                    return _serve_static

                app.get(f"/{static_name}", include_in_schema=False)(
                    _make_static_handler(static_file)
                )
        if index_html.is_file():
            for ui_route in (
                "/",
                "/landing",
                "/how-it-works",
                "/connections",
                "/connections/{subpath:path}",
                "/tools",
                "/access",
                "/team",
                "/invite/{subpath:path}",
                "/usage",
                "/audit",
                "/settings",
                "/docs",
            ):

                @app.get(ui_route, include_in_schema=False)
                async def serve_spa() -> FileResponse:
                    return FileResponse(
                        index_html,
                        headers={"Cache-Control": "no-cache"},
                    )

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    async def api_not_found(rest: str) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"error": {"code": "NOT_FOUND", "message": f"Unknown API route: /api/{rest}"}},
        )

    # Mount MCP ASGI app at "/" so "/mcp" and "/.well-known/oauth-protected-resource/mcp" are served
    app.mount("/", mcp_asgi)
    return app
