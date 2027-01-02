"""``tper mcp``: serve the read-only commands as an MCP server, over stdio or HTTP."""

from __future__ import annotations

import sys

import click

from tper_cli import __version__, mcp_server, mcp_tools
from tper_cli.commands._common import pass_app
from tper_cli.context import AppContext
from tper_cli.errors import SetupError, ValidationError
from tper_cli.output import info

REMOTE_PARALLEL = 4


@click.command("mcp")
@click.option(
    "--timeout",
    type=click.IntRange(min=1),
    default=120,
    show_default=True,
    help="Seconds before a tool call is stopped.",
)
@click.option("--http", "over_http", is_flag=True, help="Serve over HTTP instead of stdio.")
@click.option(
    "--host", default="127.0.0.1", show_default=True, help="With --http: address to listen on."
)
@click.option(
    "--port",
    type=click.IntRange(1, 65535),
    default=8000,
    show_default=True,
    help="With --http: port to listen on.",
)
@click.option(
    "--public",
    is_flag=True,
    help="With --http: let anybody in, with no token or login. Serves only open data.",
)
@click.option(
    "--max-per-minute",
    type=click.IntRange(min=1),
    default=60,
    show_default=True,
    help="With --http: tool calls accepted in a minute, from all users together.",
)
@click.option("--list-tools", is_flag=True, help="Print the tools as JSON and exit.")
@pass_app
@click.pass_context
def group(
    ctx: click.Context,
    app: AppContext,
    timeout: int,
    over_http: bool,
    host: str,
    port: int,
    public: bool,
    max_per_minute: int,
    list_tools: bool,
) -> None:
    """Run as an MCP server, for Claude Desktop and other MCP clients.

    The client starts this command by itself and talks to it over stdio. The tools only read:
    complaints stay on the command line. Needs the `mcp` extra: pipx install
    "tper-cli[mcp] @ git+https://github.com/rolench/tper-cli@mcp".

    With --http it serves http://HOST:PORT/mcp, for a server used from claude.ai or a phone: see
    "Remote server" in the README. Needs the `remote` extra, and TPER_MCP_* variables that say
    who may enter. Train boards are left out, because their terms forbid redistribution.
    With --public only the open data are served: TPER lets you use arrivals, zone counts, prices
    and news for yourself, not republish them to anybody.
    """
    root = ctx.find_root().command
    tools = (
        mcp_server.remote_tools(mcp_tools.TOOLS, public=public)
        if over_http
        else list(mcp_tools.TOOLS)
    )
    if list_tools:
        app.printer.item({"tools": mcp_server.tool_catalog(root, tools)})
        return
    note = ""
    if over_http:
        note = mcp_tools.PUBLIC_NOTE if public else mcp_tools.REMOTE_NOTE
    instructions = note + mcp_tools.INSTRUCTIONS
    try:
        dispatcher = mcp_server.Dispatcher(
            root,
            tools,
            env=app.env,
            timeout=timeout,
            parallel=REMOTE_PARALLEL if over_http else 1,
            per_minute=max_per_minute if over_http else None,
        )
        if over_http:
            from tper_cli import mcp_http
        else:
            server = mcp_server.build_server(
                dispatcher, version=__version__, instructions=instructions
            )
    except ImportError as exc:
        extra = "remote" if over_http else "mcp"
        raise SetupError(
            f"This mode needs the optional '{extra}' dependency",
            hint=f"Install it with: pipx install --force 'tper-cli[{extra}] @ git+https://github.com/rolench/tper-cli@mcp'",
            reason="missingDependency",
        ) from exc
    if over_http:
        try:
            settings = mcp_http.RemoteSettings.from_env(app.env)
            mcp_http.check_exposure(settings, host, public=public)
        except mcp_http.RemoteConfigError as exc:
            raise ValidationError(
                str(exc), hint='See "Remote server" in the README.', reason="unsafeOrInvalidSetup"
            ) from exc
        remote = mcp_http.build_http_server(
            dispatcher, settings, version=__version__, instructions=instructions
        )
        mcp_http.serve_http(remote, settings, host=host, port=port)
        return
    if sys.stdin.isatty():
        info("Waiting for an MCP client on stdin (Ctrl-C to stop). See the README.")
    mcp_server.serve(server)
