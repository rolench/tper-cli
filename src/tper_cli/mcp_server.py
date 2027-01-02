"""MCP bridge: exposes the read-only ``tper`` commands as tools of an MCP server.

Tool schemas are derived from the click commands, so they cannot drift from the CLI. Every
call runs the CLI itself in a child process (``python -m tper_cli --format=json ...``):
validation and errors are exactly those of the command line, and nothing a command prints can
corrupt the protocol stream.

Which commands are exposed is an explicit list in ``mcp_tools.py``. The ``mcp`` package is an
optional extra: it is imported only when the server starts. This module serves over stdio;
``mcp_http.py`` serves the public part of the same tools over HTTP.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

import click

if TYPE_CHECKING:
    from mcp.server.lowlevel import Server

FIELDS_HELP = "Comma-separated output fields to keep (dotted paths allowed), to save tokens."


@dataclass(frozen=True)
class Tool:
    """How one CLI command is exposed. ``help`` replaces the help of a parameter.

    ``local_only`` tools and ``local_params`` read sources whose terms forbid redistribution:
    they are for the person at this computer, and the HTTP server leaves them out.

    ``personal_only`` tools read services of tper.it that TPER lets people use for themselves but
    not redistribute. Whoever installs this may have them on a server of their own; a server open to
    anybody (``--public``) would republish them, so it leaves them out.
    """

    command: str
    help: Mapping[str, str] = field(default_factory=dict)
    local_only: bool = False
    personal_only: bool = False
    local_params: tuple[str, ...] = ()
    hide: tuple[str, ...] = ()

    @property
    def name(self) -> str:
        return f"tper_{self.command}".replace(" ", "_").replace("-", "_")


@dataclass(frozen=True)
class Outcome:
    """The result of one CLI run, as text for the model."""

    texts: list[str]
    is_error: bool


def remote_tools(tools: Sequence[Tool], *, public: bool = False) -> list[Tool]:
    """The tools of an HTTP server; ``public`` when anybody may use it."""
    return [
        replace(t, hide=(*t.hide, *t.local_params))
        for t in tools
        if not t.local_only and not (public and t.personal_only)
    ]


class ArgumentError(ValueError):
    """The arguments of a tool call do not fit its schema."""


# ------------------------------------------------------------------------------ schemas


def find_command(root: click.Command, path: str) -> click.Command:
    command = root
    for part in path.split():
        if not isinstance(command, click.Group) or part not in command.commands:
            raise LookupError(f"No such command: {path!r}")
        command = command.commands[part]
    return command


def _long_flag(option: click.Option) -> str:
    return max(option.opts, key=len)


def parameters(tool: Tool, command: click.Command) -> dict[str, click.Parameter]:
    """Parameters by public name: the flag without dashes (``--from`` is ``from``)."""
    named = {
        _long_flag(p).lstrip("-").replace("-", "_")
        if isinstance(p, click.Option)
        else str(p.name): p
        for p in command.params
    }
    return {name: p for name, p in named.items() if name not in tool.hide}


def _type_schema(kind: click.ParamType[Any]) -> dict[str, Any]:
    if isinstance(kind, click.Choice):
        return {"type": "string", "enum": [str(c) for c in kind.choices]}
    if isinstance(kind, click.IntRange | click.FloatRange):
        schema: dict[str, Any] = {
            "type": "integer" if isinstance(kind, click.IntRange) else "number"
        }
        if kind.min is not None:
            schema["minimum"] = kind.min
        if kind.max is not None:
            schema["maximum"] = kind.max
        return schema
    simple = {"integer": "integer", "float": "number", "boolean": "boolean"}
    return {"type": simple.get(kind.name, "string")}


def _is_list(param: click.Parameter) -> bool:
    return isinstance(param, click.Option) and param.multiple


def _property(param: click.Parameter, help_text: str | None) -> dict[str, Any]:
    schema = _type_schema(param.type)
    if _is_list(param):
        schema = {"type": "array", "items": schema}
    if isinstance(param, click.Option):
        help_text = help_text or param.help
        if not param.is_flag and isinstance(param.default, str | int | float):
            schema["default"] = param.default
    if help_text:
        schema["description"] = help_text
    return schema


def input_schema(tool: Tool, command: click.Command) -> dict[str, Any]:
    params = parameters(tool, command)
    properties = {name: _property(p, tool.help.get(name)) for name, p in params.items()}
    properties["fields"] = {"type": "string", "description": FIELDS_HELP}
    schema: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required := [name for name, p in params.items() if p.required]:
        schema["required"] = required
    return schema


def tool_catalog(root: click.Command, tools: Sequence[Tool]) -> list[dict[str, Any]]:
    """The tools as plain data: what ``tools/list`` returns."""
    catalog = []
    for tool in tools:
        command = find_command(root, tool.command)
        catalog.append(
            {
                "name": tool.name,
                "description": (command.help or "").replace("\b\n", "").strip(),
                "inputSchema": input_schema(tool, command),
                "annotations": {"readOnlyHint": True, "openWorldHint": True},
            }
        )
    return catalog


# ---------------------------------------------------------------------------- arguments


def _text(name: str, value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        raise ArgumentError(f"{name}: expected a single value, got {type(value).__name__}")
    text = str(value)
    if "\0" in text:
        raise ArgumentError(f"{name}: NUL characters are not allowed")
    return text


def build_argv(tool: Tool, command: click.Command, arguments: Mapping[str, Any]) -> list[str]:
    """Translate tool arguments into CLI arguments.

    Options are always written ``--flag=value`` and positional arguments follow ``--``, so a
    value that starts with a dash can never be read as another option.
    """
    given = {k: v for k, v in arguments.items() if v is not None}
    params = parameters(tool, command)
    if unknown := sorted(set(given) - {*params, "fields"}):
        raise ArgumentError(f"Unknown parameters: {', '.join(unknown)}")
    if missing := [name for name, p in params.items() if p.required and name not in given]:
        raise ArgumentError(f"Missing required parameters: {', '.join(missing)}")

    argv = ["--format=json"]
    if "fields" in given:
        argv.append(f"--fields={_text('fields', given['fields'])}")
    argv += tool.command.split()
    positional: list[str] = []
    for name, param in params.items():
        if name not in given:
            continue
        value = given[name]
        if not isinstance(param, click.Option):
            positional.append(_text(name, value))
        elif param.is_flag:
            if not isinstance(value, bool):
                raise ArgumentError(f"{name}: expected true or false")
            if value:
                argv.append(_long_flag(param))
        else:
            values = value if _is_list(param) and isinstance(value, list) else [value]
            argv += [f"{_long_flag(param)}={_text(name, v)}" for v in values]
    if positional:
        argv += ["--", *positional]
    return argv


# ---------------------------------------------------------------------------- execution


def _failure(reason: str, message: str, hint: str | None = None) -> Outcome:
    error = {"reason": reason, "message": message}
    if hint:
        error["hint"] = hint
    return Outcome([json.dumps({"error": error}, ensure_ascii=False)], True)


async def run_cli(argv: Sequence[str], *, env: Mapping[str, str], timeout: float) -> Outcome:
    import anyio

    # -P keeps the working directory (often somebody else's repository) out of sys.path.
    command = [sys.executable, "-P", "-m", "tper_cli", *argv]
    try:
        with anyio.fail_after(timeout):
            done = await anyio.run_process(
                command,
                input=b"",  # never let a command read the protocol stream
                check=False,
                env={**env, "PYTHONUTF8": "1"},
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
    except TimeoutError:
        return _failure(
            "timeout",
            f"No answer within {timeout:g} seconds",
            "Try again, or start the server with a higher `tper mcp --timeout`.",
        )
    except (OSError, ValueError) as exc:
        return _failure("internal", f"Could not run tper: {exc}")
    streams = (done.stdout, done.stderr)
    texts = [t for s in streams if (t := s.decode("utf-8", "replace").strip())]
    return Outcome(texts or ["(no output)"], done.returncode != 0)


class Dispatcher:
    """Runs tool calls, at most ``parallel`` together and ``per_minute`` in any minute."""

    def __init__(
        self,
        root: click.Command,
        tools: Sequence[Tool],
        *,
        env: Mapping[str, str],
        timeout: float,
        parallel: int = 1,
        per_minute: int | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        import anyio

        self.root = root
        self.tools = {t.name: t for t in tools}
        self.catalog = tool_catalog(root, tools)
        # No tool sends anything to TPER; read-only mode makes sure of it. The secrets that
        # protect the HTTP server are of no use to the commands.
        kept = {k: v for k, v in env.items() if not k.startswith("TPER_MCP_")}
        self.env = {**kept, "TPER_READ_ONLY": "1"}
        self.timeout = timeout
        self.per_minute = per_minute
        self.clock = clock
        self._recent: deque[float] = deque()
        self._slots = anyio.CapacityLimiter(parallel)

    def _over_limit(self) -> bool:
        """Count a call. The limit is for everybody: claude.ai hides who is calling."""
        if self.per_minute is None:
            return False
        now = self.clock()
        while self._recent and now - self._recent[0] >= 60:
            self._recent.popleft()
        if len(self._recent) >= self.per_minute:
            return True
        self._recent.append(now)
        return False

    async def call(self, name: str, arguments: Mapping[str, Any]) -> Outcome:
        tool = self.tools.get(name)
        if tool is None:
            return _failure("unknownTool", f"Unknown tool: {name}")
        try:
            argv = build_argv(tool, find_command(self.root, tool.command), arguments)
        except ArgumentError as exc:
            return _failure("invalidArgument", str(exc))
        if self._over_limit():
            return _failure(
                "rateLimited",
                f"This server accepts {self.per_minute} calls a minute",
                "Wait a minute before trying again. Do not retry in a loop.",
            )
        async with self._slots:
            return await run_cli(argv, env=self.env, timeout=self.timeout)


# ------------------------------------------------------------------------------ server


def build_server(dispatcher: Dispatcher, *, version: str, instructions: str) -> Server[Any]:
    from mcp import types
    from mcp.server.lowlevel import Server

    listing = [types.Tool.model_validate(entry) for entry in dispatcher.catalog]

    async def list_tools(_ctx: Any, _params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=listing)

    async def call_tool(_ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        outcome = await dispatcher.call(params.name, params.arguments or {})
        content: list[Any] = [types.TextContent(type="text", text=t) for t in outcome.texts]
        return types.CallToolResult(content=content, is_error=outcome.is_error)

    return Server(
        "tper",
        version=version,
        instructions=instructions,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )


def serve(server: Server[Any]) -> None:
    """Serve over stdin/stdout until the client disconnects."""
    import anyio
    from mcp.server.stdio import stdio_server

    async def main() -> None:
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())

    anyio.run(main)
