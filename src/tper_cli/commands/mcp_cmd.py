"""``tper mcp``: serve the read-only commands as an MCP server over stdio."""

from __future__ import annotations

import sys

import click

from tper_cli import __version__, mcp_server, mcp_tools
from tper_cli.commands._common import pass_app
from tper_cli.context import AppContext
from tper_cli.errors import SetupError
from tper_cli.output import info


@click.command("mcp")
@click.option(
    "--timeout",
    type=click.IntRange(min=1),
    default=120,
    show_default=True,
    help="Seconds before a tool call is stopped.",
)
@click.option("--list-tools", is_flag=True, help="Print the tools as JSON and exit.")
@pass_app
@click.pass_context
def group(ctx: click.Context, app: AppContext, timeout: int, list_tools: bool) -> None:
    """Run as a local MCP server, for Claude Desktop and other MCP clients.

    The client starts this command by itself and talks to it over stdio. The tools only read:
    complaints stay on the command line. Needs the `mcp` extra: pipx install "tper-cli[mcp]".
    """
    root = ctx.find_root().command
    if list_tools:
        app.printer.item({"tools": mcp_server.tool_catalog(root, mcp_tools.TOOLS)})
        return
    try:
        dispatcher = mcp_server.Dispatcher(root, mcp_tools.TOOLS, env=app.env, timeout=timeout)
        server = mcp_server.build_server(
            dispatcher, version=__version__, instructions=mcp_tools.INSTRUCTIONS
        )
    except ImportError as exc:
        raise SetupError(
            "The MCP server needs the optional 'mcp' dependency",
            hint="Install it with: pipx install --force 'tper-cli[mcp]'",
            reason="missingDependency",
        ) from exc
    if sys.stdin.isatty():
        info("Waiting for an MCP client on stdin (Ctrl-C to stop). See the README.")
    mcp_server.serve(server)
