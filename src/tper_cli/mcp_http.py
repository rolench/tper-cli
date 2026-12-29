"""``tper mcp --http``: the MCP tools over HTTP, for a server used from claude.ai or a phone.

What it serves is public, so authentication is optional, but an open server must be asked for
explicitly (``--public``). In both cases the number of calls is limited: they all reach TPER
from the address of this server. Import this module lazily: ``mcp`` is an optional extra.
"""

from __future__ import annotations

import hmac
import ipaddress
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

if TYPE_CHECKING:
    from mcp.server.lowlevel import Server
    from starlette.types import ASGIApp, Receive, Scope, Send

PATH = "/mcp"
MIN_TOKEN_LENGTH = 32
MAX_BODY_BYTES = 64 * 1024  # tool calls are a few hundred bytes
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")


class RemoteConfigError(ValueError):
    """The server would be unsafe, or cannot work, with these settings."""


@dataclass(frozen=True)
class RemoteSettings:
    """Read from ``TPER_MCP_*`` variables; never from flags, which other users can see."""

    token: str | None = None
    public_url: str | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> RemoteSettings:
        token = env.get("TPER_MCP_TOKEN", "").strip()
        if token and (len(token) < MIN_TOKEN_LENGTH or not token.isascii()):
            raise RemoteConfigError(
                f"TPER_MCP_TOKEN must be at least {MIN_TOKEN_LENGTH} random ASCII characters, "
                "e.g. from `openssl rand -hex 32`"
            )
        url = env.get("TPER_MCP_PUBLIC_URL", "").strip().rstrip("/")
        if url:
            parts = urlsplit(url)
            if parts.scheme != "https" or not parts.hostname or parts.path or parts.query:
                raise RemoteConfigError(
                    "TPER_MCP_PUBLIC_URL must look like https://tper.example.com, without a path"
                )
        return cls(token or None, url or None)


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_exposure(settings: RemoteSettings, host: str, *, public: bool) -> None:
    """An open server beyond this computer must be a choice, not an oversight."""
    if public and settings.token:
        raise RemoteConfigError("--public and TPER_MCP_TOKEN exclude each other: choose one")
    # A public address means that a proxy or a tunnel stands in front of localhost.
    if settings.token or public or (is_loopback(host) and not settings.public_url):
        return
    raise RemoteConfigError(
        "Anybody could use this server: set TPER_MCP_TOKEN, or pass --public if that is intended"
    )


class BearerToken:
    """Lets in only the requests that carry the token. ``/health`` stays open."""

    def __init__(self, app: ASGIApp, token: str) -> None:
        self.app = app
        self.expected = f"Bearer {token}".encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"] != "/health":
            given = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(given, self.expected):
                refused = JSONResponse(
                    {"error": "unauthorized"}, 401, headers={"WWW-Authenticate": "Bearer"}
                )
                await refused(scope, receive, send)
                return
        await self.app(scope, receive, send)


def transport_security(settings: RemoteSettings, host: str) -> TransportSecuritySettings:
    """The Host check stops web pages from reaching a server on localhost (DNS rebinding)."""
    if not settings.public_url and not is_loopback(host):
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    hosts = [h for name in LOCAL_HOSTS for h in (name, f"{name}:*")]
    origins = [f"http://{name}:*" for name in LOCAL_HOSTS]
    if settings.public_url:
        name = str(urlsplit(settings.public_url).hostname)
        hosts += [name, f"{name}:*"]
        origins.append(settings.public_url)
    return TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=origins)


async def health(_request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def build_app(server: Server[Any], settings: RemoteSettings, host: str) -> ASGIApp:
    app = server.streamable_http_app(
        streamable_http_path=PATH,
        json_response=True,
        stateless_http=True,  # no session to lose when the server restarts
        max_request_body_size=MAX_BODY_BYTES,
        transport_security=transport_security(settings, host),
        custom_starlette_routes=[Route("/health", health)],
    )
    return BearerToken(app, settings.token) if settings.token else app


def serve_http(server: Server[Any], settings: RemoteSettings, *, host: str, port: int) -> None:
    import uvicorn

    app = build_app(server, settings, host)
    uvicorn.run(app, host=host, port=port, access_log=False, server_header=False)
