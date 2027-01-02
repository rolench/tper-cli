"""MCP mode: the tool list, the translation to CLI arguments, and a real stdio session."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from typing import Any

import anyio
import click
import pytest
from mcp import Client, StdioServerParameters, types

from tper_cli import mcp_server, mcp_tools
from tper_cli.cli import cli
from tper_cli.commands.schema import describe
from tper_cli.mcp_server import ArgumentError, Tool, build_argv, find_command

BY_COMMAND = {t.command: t for t in mcp_tools.TOOLS}


def argv(command: str, **arguments: Any) -> list[str]:
    return build_argv(BY_COMMAND[command], find_command(cli, command), arguments)


def test_every_command_is_exposed_or_excluded_on_purpose() -> None:
    commands = {c["command"].split(" ", 1)[1] for c in describe(cli, ["tper"])}
    assert set(BY_COMMAND) | set(mcp_tools.EXCLUDED) == commands
    assert not set(BY_COMMAND) & set(mcp_tools.EXCLUDED)


@pytest.mark.parametrize("tool", mcp_tools.TOOLS, ids=lambda t: t.name)
def test_tools_only_read_and_match_the_cli(tool: Tool) -> None:
    command = find_command(cli, tool.command)
    params = mcp_server.parameters(tool, command)
    assert len(params) == len(command.params)
    assert set(tool.help) <= set(params)
    assert "yes" not in params  # every command that sends data has --yes
    assert not any(isinstance(p.type, click.Path | click.File) for p in params.values())
    properties = mcp_server.input_schema(tool, command)["properties"]
    assert [n for n, p in properties.items() if not p.get("description")] == []


def test_instructions_fit_the_limit_of_the_clients() -> None:
    assert 0 < len(mcp_tools.INSTRUCTIONS) <= 2048


def test_list_tools_prints_the_catalog(run: Callable[..., Any]) -> None:
    tools = run("mcp", "--list-tools").json["tools"]
    assert [t["name"] for t in tools] == [t.name for t in mcp_tools.TOOLS]


def test_missing_extra_is_explained(
    run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    for module in ("mcp", "mcp.server.lowlevel", "fastmcp"):
        monkeypatch.setitem(sys.modules, module, None)
    monkeypatch.delitem(sys.modules, "tper_cli.mcp_http", raising=False)
    monkeypatch.delattr("tper_cli.mcp_http", raising=False)
    for flags, extra in (((), "mcp"), (("--http",), "remote")):
        result = run("mcp", *flags)
        assert result.code == 2 and result.error["reason"] == "missingDependency"
        assert f"tper-cli[{extra}]" in result.error["hint"]


def test_arguments_become_flags() -> None:
    assert argv("rail train", number=70001, station=["Bologna Centrale", "Ferrara"]) == [
        *("--format=json", "rail", "train", "--station=Bologna Centrale", "--station=Ferrara"),
        *("--", "70001"),
    ]
    assert argv("zones list", all=True, fields="zone") == [
        *("--format=json", "--fields=zone", "zones", "list", "--all"),
    ]
    assert argv("zones list", all=False, city=None) == ["--format=json", "zones", "list"]
    assert "--from=Bologna" in argv("fare quote", **{"from": "Bologna", "to": "Imola"})


def test_values_cannot_become_options() -> None:
    assert argv("bus stops search", query="--help", municipality="--all")[4:] == [
        "--municipality=--all",
        "--",
        "--help",
    ]


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"stop": "1", "nope": 1}, "Unknown"),
        ({}, "Missing"),
        ({"stop": ["1", "2"]}, "single value"),
        ({"stop": "a\0b"}, "NUL"),
        ({"stop": "1", "retailer": "yes"}, "true or false"),
    ],
)
def test_bad_arguments_are_rejected(arguments: dict[str, Any], message: str) -> None:
    with pytest.raises(ArgumentError, match=message):
        argv("bus stops get", **arguments)


def test_calls_beyond_the_limit_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    async def done(_argv: Any, **_: Any) -> mcp_server.Outcome:
        return mcp_server.Outcome(["{}"], False)

    monkeypatch.setattr(mcp_server, "run_cli", done)
    now = [0.0]

    async def main() -> list[bool]:
        dispatcher = mcp_server.Dispatcher(
            cli, mcp_tools.TOOLS, env={}, timeout=1, per_minute=2, clock=lambda: now[0]
        )
        errors = [(await dispatcher.call("tper_news", {})).is_error for _ in range(3)]
        now[0] = 60.0
        return [*errors, (await dispatcher.call("tper_news", {})).is_error]

    assert anyio.run(main) == [False, False, True, False]


def test_timeout_is_reported() -> None:
    async def main() -> mcp_server.Outcome:
        return await mcp_server.run_cli(["schema"], env=os.environ, timeout=0.001)

    outcome = anyio.run(main)
    assert outcome.is_error and "--timeout" in outcome.texts[0]


def test_session_over_stdio(env: dict[str, str]) -> None:
    """A real client and server. Only calls that need no network."""

    async def main() -> tuple[list[types.Tool], list[types.CallToolResult], str | None]:
        server = StdioServerParameters(
            command=sys.executable, args=["-m", "tper_cli", "mcp"], env=dict(os.environ)
        )
        with anyio.fail_after(60):
            async with Client(server) as client:
                tools = (await client.list_tools()).tools
                results = [
                    await client.call_tool(name, args)
                    for name, args in (
                        ("tper_fare_quote", {"urban": "ferrara"}),
                        ("tper_bus_arrivals", {"stop": "4476", "at": "99:99"}),
                        ("tper_bus_line", {}),
                        ("tper_claim_file", {}),
                    )
                ]
                return tools, results, client.instructions

    tools, (quote, *failures), instructions = anyio.run(main)
    assert instructions == mcp_tools.INSTRUCTIONS
    assert [t.name for t in tools] == [t.name for t in mcp_tools.TOOLS]
    assert all(t.annotations and t.annotations.read_only_hint for t in tools)

    def text(result: types.CallToolResult) -> Any:
        block = result.content[0]
        assert isinstance(block, types.TextContent)
        return json.loads(block.text)

    assert not quote.is_error and text(quote)["network"] == "ferrara"
    assert all(r.is_error for r in failures)
    reasons = [text(r)["error"]["reason"] for r in failures]
    assert reasons == ["invalidArgument", "invalidArgument", "unknownTool"]
