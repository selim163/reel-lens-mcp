"""What a call brings along: moments the way a clock shows them, and arguments the tool doesn't have or can't read.

The answers name every moment as 0:03, so that is what comes back. The tools' schema asks for seconds and stays as it
is, because some apps check a call against it before they send it.
"""

from __future__ import annotations

import json
import re
from typing import Annotated, Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent
from pydantic import BeforeValidator, ValidationError
from pydantic_core import PydanticCustomError

from .times import seconds_from

NAMES_SHOWN = 5
VALUE_SHOWN = 60


def _moment(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    seconds = seconds_from(value)
    if seconds is not None:
        return seconds
    try:
        return float(value)  # 1e2 as before; the tool itself turns nan and inf down
    except ValueError:
        raise PydanticCustomError("moment", "give seconds, e.g. 63.5, or a time such as 1:03.5") from None


def _moments(value: Any) -> Any:
    """A list of moments also from a single one, or from several in one text."""
    if isinstance(value, str):
        return [part for part in re.split(r"[,;]", value.strip().strip("[]")) if part.strip()]
    return [value] if isinstance(value, int | float) else value


Moment = Annotated[float, BeforeValidator(_moment)]
Moments = Annotated[list[Moment], BeforeValidator(_moments)]


class Server(MCPServer):
    """An MCPServer that says what it ignored. The SDK drops an argument a tool doesn't have without a word, and the AI
    then takes the whole video for the part it asked for."""

    async def call_tool(self, name: str, arguments: dict[str, Any], context: Context | None = None) -> Any:
        takes = next((list(tool.input_schema.get("properties", {})) for tool in await self.list_tools() if tool.name == name), None)
        unknown = [given for given in arguments if takes is not None and given not in takes]
        try:
            result = await super().call_tool(name, arguments, context)
        except ToolError as exc:
            if isinstance(exc.__cause__, ValidationError):  # stays the cause: the SDK then logs the fields' names only
                raise ToolError(_unreadable(name, exc.__cause__, unknown, takes or [])) from exc.__cause__
            raise
        if unknown and isinstance(result, CallToolResult):
            note = f"Note: {_not_there(name, unknown)} and ignored {'it' if len(unknown) == 1 else 'them'}. {_takes(takes or [])}"
            first = result.content[0] if result.content else None
            if isinstance(first, TextContent):
                first.text = f"{note}\n{first.text}"
            else:
                result.content.insert(0, TextContent(type="text", text=note))
        return result


def _shown(value: Any) -> str:
    text = json.dumps(value, default=str)  # ASCII, so that nothing in it breaks the answer
    return text if len(text) <= VALUE_SHOWN else text[: VALUE_SHOWN - 1] + "…"


def _not_there(tool: str, unknown: list[str]) -> str:
    more = f" and {len(unknown) - NAMES_SHOWN} more" if len(unknown) > NAMES_SHOWN else ""
    return f"{tool} has no argument{'s' if len(unknown) > 1 else ''} {', '.join(map(_shown, unknown[:NAMES_SHOWN]))}{more}"


def _takes(names: list[str]) -> str:
    return f"It takes {', '.join(names) or 'no arguments'}."


def _unreadable(tool: str, exc: ValidationError, unknown: list[str], takes: list[str]) -> str:
    """The SDK's message for arguments it can't read, without its class names, links and Python types."""
    said = []
    for error in exc.errors(include_url=False)[:NAMES_SHOWN]:
        name, *inside = error["loc"]
        item = f", item {inside[0] + 1}" if inside and isinstance(inside[0], int) else ""
        if error["type"] == "missing":
            said.append(f"{name} is missing.")
        else:
            said.append(f"{name}{item}: {error['msg']}; got {_shown(error['input'])}.")
    if unknown:
        said.append(f"{_not_there(tool, unknown)}.")
    return f"{tool} could not be called: {' '.join(said)} {_takes(takes)}"
