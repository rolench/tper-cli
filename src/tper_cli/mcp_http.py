"""``tper mcp --http``: the MCP tools over HTTP, for a server used from claude.ai or a phone.

What it serves is public, so authentication is optional, but an open server must be asked for
explicitly (``--public``). In both cases the number of calls is limited: they all reach TPER
from the address of this server. Who may enter is decided
by whoever runs the server: a shared token, or Google or GitHub accounts from a list. Import
this module lazily: ``fastmcp`` is an optional extra.
"""

from __future__ import annotations

import hmac
import ipaddress
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from fastmcp import FastMCP
from fastmcp.server.auth import AccessToken, AuthProvider, MultiAuth, TokenVerifier
from fastmcp.server.auth.providers.github import GitHubProvider
from fastmcp.server.auth.providers.google import GoogleProvider
from fastmcp.tools.base import Tool as FastMCPTool
from fastmcp.tools.base import ToolResult
from mcp.types import TextContent, ToolAnnotations
from pydantic import PrivateAttr
from starlette.requests import Request
from starlette.responses import JSONResponse

from tper_cli.mcp_server import Dispatcher

PATH = "/mcp"
MIN_TOKEN_LENGTH = 32
MAX_BODY_BYTES = 64 * 1024  # tool calls are a few hundred bytes
TOKEN_CACHE_SECONDS = 300
PROVIDERS = ("google", "github")


class RemoteConfigError(ValueError):
    """The server would be unsafe, or cannot work, with these settings."""


@dataclass(frozen=True)
class OAuthSettings:
    provider: str
    client_id: str
    client_secret: str
    users: frozenset[str]


@dataclass(frozen=True)
class RemoteSettings:
    """Read from ``TPER_MCP_*`` variables; never from flags, which other users can see."""

    token: str | None = None
    public_url: str | None = None
    oauth: OAuthSettings | None = None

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
        return cls(token or None, url or None, _oauth_from_env(env))

    @property
    def authenticated(self) -> bool:
        return bool(self.token or self.oauth)


def _oauth_from_env(env: Mapping[str, str]) -> OAuthSettings | None:
    def get(name: str) -> str:
        return env.get(f"TPER_MCP_{name}", "").strip()

    provider = get("OAUTH").lower()
    if not provider:
        return None
    if provider not in PROVIDERS:
        raise RemoteConfigError(f"TPER_MCP_OAUTH must be one of: {', '.join(PROVIDERS)}")
    users = frozenset(u for name in get("ALLOWED_USERS").split(",") if (u := name.strip().lower()))
    needed = ("OAUTH_CLIENT_ID", "OAUTH_CLIENT_SECRET", "PUBLIC_URL")
    missing = [f"TPER_MCP_{name}" for name in needed if not get(name)]
    if not users:
        missing.append("TPER_MCP_ALLOWED_USERS")
    if missing:
        raise RemoteConfigError(f"Signing in also needs {', '.join(missing)}")
    return OAuthSettings(provider, get("OAUTH_CLIENT_ID"), get("OAUTH_CLIENT_SECRET"), users)


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_exposure(settings: RemoteSettings, host: str, *, public: bool) -> None:
    """An open server beyond this computer must be a choice, not an oversight."""
    if public and settings.authenticated:
        raise RemoteConfigError(
            "--public lets anybody in: remove it, or remove TPER_MCP_TOKEN and TPER_MCP_OAUTH"
        )
    # A public address means that a proxy or a tunnel stands in front of localhost.
    if settings.authenticated or public or (is_loopback(host) and not settings.public_url):
        return
    raise RemoteConfigError(
        "Anybody could use this server: set TPER_MCP_TOKEN or TPER_MCP_OAUTH, or pass "
        "--public if that is intended"
    )


# ------------------------------------------------------------------------ authentication


class SecretVerifier(TokenVerifier):
    """Accepts one long-lived bearer token, which grants the given scopes."""

    def __init__(self, secret: str, scopes: list[str]) -> None:
        super().__init__()
        self._secret = secret.encode()
        self._scopes = scopes

    async def verify_token(self, token: str) -> AccessToken | None:
        if not hmac.compare_digest(token.encode("utf-8", "replace"), self._secret):
            return None
        return AccessToken(token=token, client_id="static-token", scopes=self._scopes)


def google_user(claims: Mapping[str, Any]) -> set[str]:
    if str(claims.get("email_verified")).lower() != "true" or not claims.get("email"):
        return set()
    return {str(claims["email"]).lower()}


def github_user(claims: Mapping[str, Any]) -> set[str]:
    """The user name and the numeric id, which (unlike the name) never changes hands.

    A name made only of digits is left out: it could be the id of somebody else.
    """
    login, user_id = str(claims.get("login") or "").lower(), str(claims.get("sub") or "")
    return {value for value in (user_id, "" if login.isdigit() else login) if value}


class ListedGoogle(GoogleProvider):
    """Google sign-in, for the listed e-mail addresses only."""

    allowed_users: frozenset[str] = frozenset()

    async def load_access_token(self, token: str) -> Any:
        access = await super().load_access_token(token)
        return access if access and google_user(access.claims or {}) & self.allowed_users else None


class ListedGitHub(GitHubProvider):
    """GitHub sign-in, for the listed user names or numeric ids only."""

    allowed_users: frozenset[str] = frozenset()

    async def load_access_token(self, token: str) -> Any:
        access = await super().load_access_token(token)
        return access if access and github_user(access.claims or {}) & self.allowed_users else None


def build_auth(settings: RemoteSettings) -> AuthProvider | None:
    oauth = settings.oauth
    if oauth is None:
        return SecretVerifier(settings.token, []) if settings.token else None
    common: dict[str, Any] = {
        "client_id": oauth.client_id,
        "client_secret": oauth.client_secret,
        "base_url": settings.public_url,
        "cache_ttl_seconds": TOKEN_CACHE_SECONDS,
    }
    # Only the identity is asked for: nothing of the account is read.
    provider: ListedGoogle | ListedGitHub
    if oauth.provider == "google":
        email = "https://www.googleapis.com/auth/userinfo.email"
        provider = ListedGoogle(required_scopes=["openid", email], **common)
    else:
        provider = ListedGitHub(required_scopes=["read:user"], **common)
    provider.allowed_users = oauth.users
    if not settings.token:
        return provider
    verifier = SecretVerifier(settings.token, provider.required_scopes)
    return MultiAuth(server=provider, verifiers={"static-token": verifier})


# -------------------------------------------------------------------------------- server


class CliTool(FastMCPTool):
    """A FastMCP tool that hands its arguments to the dispatcher, which validates them."""

    _dispatcher: Dispatcher = PrivateAttr()

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        outcome = await self._dispatcher.call(self.name, arguments)
        return ToolResult(
            content=[TextContent(type="text", text=t) for t in outcome.texts],
            is_error=outcome.is_error,
        )


def build_http_server(
    dispatcher: Dispatcher, settings: RemoteSettings, *, version: str, instructions: str
) -> FastMCP:
    server = FastMCP("tper", version=version, instructions=instructions, auth=build_auth(settings))
    for entry in dispatcher.catalog:
        tool = CliTool(
            name=entry["name"],
            description=entry["description"],
            parameters=entry["inputSchema"],
            annotations=ToolAnnotations.model_validate(entry["annotations"]),
        )
        tool._dispatcher = dispatcher
        server.add_tool(tool)

    @server.custom_route("/health", methods=["GET"])
    async def health(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    return server


def build_app(server: FastMCP, settings: RemoteSettings) -> Any:
    """Stateless: no session to lose when the server restarts. The Host check stops web pages
    from reaching a server on localhost (DNS rebinding)."""
    options: dict[str, Any] = {}
    if settings.public_url:
        options["allowed_hosts"] = [urlsplit(settings.public_url).hostname]
        # Behind a TLS proxy this server sees http://, so its own https:// origin must be listed.
        options["allowed_origins"] = [settings.public_url]
    return server.http_app(
        path=PATH,
        json_response=True,
        stateless_http=True,
        max_request_body_size=MAX_BODY_BYTES,
        host_origin_protection="auto",
        **options,
    )


def serve_http(server: FastMCP, settings: RemoteSettings, *, host: str, port: int) -> None:
    import uvicorn

    app = build_app(server, settings)
    uvicorn.run(app, host=host, port=port, access_log=False, server_header=False)
