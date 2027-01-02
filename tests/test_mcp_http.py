"""MCP over HTTP: who may connect, and what is served."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anyio
import httpx2
import pytest

from tper_cli import mcp_http, mcp_server, mcp_tools
from tper_cli.cli import cli
from tper_cli.mcp_http import RemoteConfigError, RemoteSettings, check_exposure

TOKEN = "t" * 40
URL = "https://tper.example.com"
ANYWHERE = "0.0.0.0"  # noqa: S104
REMOTE = mcp_server.remote_tools(mcp_tools.TOOLS)
OAUTH = {
    "TPER_MCP_OAUTH": "google",
    "TPER_MCP_OAUTH_CLIENT_ID": "client",
    "TPER_MCP_OAUTH_CLIENT_SECRET": "s" * 32,
    "TPER_MCP_ALLOWED_USERS": "Me@example.com, other@example.com",
    "TPER_MCP_PUBLIC_URL": URL,
}


@pytest.fixture(autouse=True)
def oauth_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("fastmcp.settings.home", tmp_path / "fastmcp")


def rpc(
    settings: RemoteSettings, method: str, params: dict[str, Any], base: str = URL, **headers: str
) -> httpx2.Response:
    """Post one JSON-RPC request to the real HTTP application, in memory."""

    async def main() -> httpx2.Response:
        dispatcher = mcp_server.Dispatcher(cli, REMOTE, env={}, timeout=5)
        server = mcp_http.build_http_server(dispatcher, settings, version="1", instructions="")
        app = mcp_http.build_app(server, settings)
        async with (
            app.router.lifespan_context(app),
            httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url=base) as client,
        ):
            if method == "health":
                return await client.get("/health")
            return await client.post(
                "/mcp",
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                headers={"Accept": "application/json, text/event-stream", **headers},
            )

    return anyio.run(main)


def test_an_open_server_must_be_asked_for() -> None:
    nothing, behind_proxy = RemoteSettings(), RemoteSettings(public_url=URL)
    for host in ("127.0.0.1", "::1", "localhost"):
        check_exposure(nothing, host, public=False)
    for settings, host in ((nothing, ANYWHERE), (nothing, "example.com"), (behind_proxy, "::1")):
        with pytest.raises(RemoteConfigError, match="Anybody"):
            check_exposure(settings, host, public=False)
        check_exposure(settings, host, public=True)
    check_exposure(RemoteSettings(token=TOKEN), ANYWHERE, public=False)
    with pytest.raises(RemoteConfigError, match="lets anybody in"):
        check_exposure(RemoteSettings(token=TOKEN), ANYWHERE, public=True)


@pytest.mark.parametrize(
    ("name", "value"),
    [("TOKEN", "short"), ("PUBLIC_URL", "http://tper.example.com"), ("PUBLIC_URL", f"{URL}/mcp")],
)
def test_bad_settings(name: str, value: str) -> None:
    with pytest.raises(RemoteConfigError, match=name):
        RemoteSettings.from_env({f"TPER_MCP_{name}": value})


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"TPER_MCP_OAUTH": "facebook"}, "must be one of"),
        ({"TPER_MCP_ALLOWED_USERS": " , "}, "ALLOWED_USERS"),
        ({"TPER_MCP_PUBLIC_URL": ""}, "PUBLIC_URL"),
        ({"TPER_MCP_OAUTH_CLIENT_SECRET": ""}, "CLIENT_SECRET"),
    ],
)
def test_incomplete_sign_in_is_refused(change: dict[str, str], message: str) -> None:
    with pytest.raises(RemoteConfigError, match=message):
        RemoteSettings.from_env({**OAUTH, **change})


@pytest.mark.parametrize("provider", ["google", "github"])
def test_sign_in_alone_and_with_a_token(provider: str) -> None:
    env = {**OAUTH, "TPER_MCP_OAUTH": provider}
    check_exposure(RemoteSettings.from_env(env), ANYWHERE, public=False)
    bearer = {"Authorization": f"Bearer {TOKEN}"}
    for extra, status in (({}, 401), ({"TPER_MCP_TOKEN": TOKEN}, 200)):
        settings = RemoteSettings.from_env({**env, **extra})
        refused = rpc(settings, "tools/list", {})
        assert refused.status_code == 401
        assert "resource_metadata" in refused.headers["www-authenticate"]
        assert rpc(settings, "tools/list", {}, **bearer).status_code == status


@pytest.mark.parametrize(
    ("provider", "claims", "allowed"),
    [
        ("google", {"email": "ME@example.com", "email_verified": True}, True),
        ("google", {"email": "me@example.com", "email_verified": "false"}, False),
        ("google", {"email": "me@example.com"}, False),
        ("google", {"email": "you@example.com", "email_verified": "true"}, False),
        ("github", {"login": "Octocat", "sub": "1"}, True),
        ("github", {"login": "renamed", "sub": "583231"}, True),
        ("github", {"login": "someone", "sub": "2", "email": "octocat"}, False),
        ("github", {"login": "583231", "sub": "2"}, False),  # a name that looks like an id
        ("github", {}, False),
    ],
)
def test_only_listed_accounts_get_in(
    provider: str, claims: dict[str, Any], allowed: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def signed_in(_self: Any, token: str) -> mcp_http.AccessToken:
        return mcp_http.AccessToken(token=token, client_id="c", scopes=[], claims=claims)

    monkeypatch.setattr("fastmcp.server.auth.OAuthProxy.load_access_token", signed_in)
    users = "me@example.com" if provider == "google" else "octocat,583231"
    env = {**OAUTH, "TPER_MCP_OAUTH": provider, "TPER_MCP_ALLOWED_USERS": users}

    async def main() -> Any:
        auth = mcp_http.build_auth(RemoteSettings.from_env(env))
        assert auth is not None
        return await auth.verify_token("anything")

    assert (anyio.run(main) is not None) == allowed


def test_command_refuses_or_serves(
    run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    served: list[tuple[RemoteSettings, dict[str, Any]]] = []
    monkeypatch.setattr(mcp_http, "serve_http", lambda _s, cfg, **kw: served.append((cfg, kw)))
    assert run("mcp", "--http", "--host", ANYWHERE).error["reason"] == "unsafeOrInvalidSetup"
    assert run("mcp", "--http", "--host", ANYWHERE, "--public", "--port", "9000").code == 0
    monkeypatch.setenv("TPER_MCP_TOKEN", TOKEN)
    assert run("mcp", "--http", "--host", ANYWHERE).code == 0
    assert served == [
        (RemoteSettings(), {"host": ANYWHERE, "port": 9000}),
        (RemoteSettings(token=TOKEN), {"host": ANYWHERE, "port": 8000}),
    ]


def test_the_token_is_required_when_set() -> None:
    settings = RemoteSettings(token=TOKEN)
    for value in ("", "Bearer " + "x" * 40, f"Basic {TOKEN}", TOKEN):
        assert rpc(settings, "tools/list", {}, Authorization=value).status_code == 401
    assert rpc(settings, "tools/list", {}, Authorization=f"Bearer {TOKEN}").status_code == 200
    assert rpc(settings, "health", {}).json() == {"status": "ok"}


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, 200),
        ({"Host": "evil.example"}, 421),
        ({"Origin": "https://evil.example"}, 403),
        ({"Origin": URL}, 200),
    ],
)
def test_host_and_origin_are_checked(headers: dict[str, str], status: int) -> None:
    settings = RemoteSettings(public_url=URL)
    assert rpc(settings, "tools/list", {}, **headers).status_code == status


def test_localhost_is_protected_without_settings() -> None:
    local = "http://127.0.0.1:8000"
    for headers, status in (
        ({}, 200),
        ({"Host": "evil.example"}, 421),
        ({"Origin": "https://evil.example"}, 403),
    ):
        response = rpc(RemoteSettings(), "tools/list", {}, base=local, **headers)
        assert response.status_code == status


def test_sources_that_forbid_redistribution_are_left_out() -> None:
    listed = rpc(RemoteSettings(), "tools/list", {}).json()["result"]["tools"]
    tools = {t["name"]: t for t in listed}
    assert len(tools) == 16
    assert not {"tper_rail_board", "tper_rail_train"} & set(tools)
    assert "rfi" not in tools["tper_rail_stations"]["inputSchema"]["properties"]
    board = {"name": "tper_rail_board", "arguments": {"station": "Ferrara"}}
    refused = rpc(RemoteSettings(), "tools/call", board).json()
    assert "result" not in refused or refused["result"]["isError"]
    names = {"name": "tper_rail_stations", "arguments": {"rfi": True}}
    result = rpc(RemoteSettings(), "tools/call", names).json()["result"]
    assert result["isError"]
    assert json.loads(result["content"][0]["text"])["error"]["reason"] == "invalidArgument"


def test_secrets_of_the_server_do_not_reach_the_commands() -> None:
    async def main() -> dict[str, str]:
        env = {"TPER_MCP_TOKEN": TOKEN, "TPER_BASIN": "bologna"}
        return mcp_server.Dispatcher(cli, REMOTE, env=env, timeout=1).env

    assert anyio.run(main) == {"TPER_BASIN": "bologna", "TPER_READ_ONLY": "1"}


def test_remote_instructions_fit_the_limit_of_the_clients() -> None:
    assert len(mcp_tools.REMOTE_NOTE + mcp_tools.INSTRUCTIONS) <= 2048


def test_a_server_open_to_anybody_leaves_out_what_tper_does_not_let_republish() -> None:
    private = {t.command for t in REMOTE}
    public = {t.command for t in mcp_server.remote_tools(mcp_tools.TOOLS, public=True)}
    assert public == {
        *("bus stops search", "bus stops near", "bus stops get", "bus lines", "bus line"),
        *("rail lines", "rail stations", "zones list", "zones get"),
    }
    assert {"bus arrivals", "fare zones", "fare quote", "news"} <= private
    assert len(mcp_tools.PUBLIC_NOTE + mcp_tools.INSTRUCTIONS) <= 2048


def test_the_public_option_selects_the_reduced_list(run: Callable[..., Any]) -> None:
    def names(*args: str) -> set[str]:
        return {t["name"] for t in run("mcp", "--http", *args, "--list-tools").json["tools"]}

    assert "tper_news" in names() and "tper_fare_quote" in names()
    assert not {"tper_news", "tper_fare_quote"} & names("--public")
    assert len(names("--public")) == 9
