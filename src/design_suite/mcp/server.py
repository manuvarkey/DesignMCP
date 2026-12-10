"""Publish the calculator registry and the reports over local MCP stdio."""

import asyncio
import json
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, ToolAnnotations
from pydantic import Field, JsonValue

from design_suite.core.registry import example_path, get_tool, list_tools
from design_suite.core.schemas import DesignModel
from design_suite.reporting.html_renderer import HTMLReportRenderer

from . import SERVER_NAME

server = Server(
    SERVER_NAME,
    instructions=(
        "Use tools/list to inspect a calculator before supplying inputs. "
        "Include a value and explicit unit for each quantity. "
        "Use get_design_example for a starting request. "
        "Review the returned status, checks, warnings and errors. "
        "Use render_design_report with the completed result when an HTML report is needed."
    ),
)
LOCAL_CALCULATION = ToolAnnotations(readOnlyHint=True, openWorldHint=False)


class CalculatorSelection(DesignModel):
    tool_name: str = Field(description="Name of a registered Design Suite calculator.")


class ReportRequest(CalculatorSelection):
    result: dict[str, JsonValue] = Field(description="Complete result envelope returned by the calculator.")


class HtmlReport(DesignModel):
    html: str


def tool_definitions() -> list[Tool]:
    """Describe the calculators and utility tools exposed over MCP."""
    tools = []
    names = list_tools()
    for name in names:
        calculator = get_tool(name)
        summary = (calculator.__doc__ or name).strip().splitlines()[0]
        tools.append(Tool(
            name=name,
            description=f"{summary} {calculator.standard_code}.",
            inputSchema=calculator.request_schema.model_json_schema(),
            outputSchema=calculator.response_schema.model_json_schema(mode="serialization"),
            annotations=LOCAL_CALCULATION,
        ))

    example_schema = CalculatorSelection.model_json_schema()
    example_schema["properties"]["tool_name"]["enum"] = names
    report_schema = ReportRequest.model_json_schema()
    report_schema["properties"]["tool_name"]["enum"] = names
    tools.extend([
        Tool(
            name="get_design_example",
            description="Return a bundled request to use as the arguments for a calculator.",
            inputSchema=example_schema,
            annotations=LOCAL_CALCULATION,
        ),
        Tool(
            name="render_design_report",
            description="Return a standalone HTML report from a completed calculation result.",
            inputSchema=report_schema,
            outputSchema=HtmlReport.model_json_schema(),
            annotations=LOCAL_CALCULATION,
        ),
    ])
    return tools


@server.list_tools()
async def available_tools() -> list[Tool]:
    """Advertise the current tool schemas."""
    return tool_definitions()


def _call(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "get_design_example":
        selection = CalculatorSelection.model_validate(arguments)
        path = example_path(get_tool(selection.tool_name))
        if not path.is_file():
            raise ValueError(f"No example is available for {selection.tool_name!r}")
        return json.loads(path.read_text(encoding="utf-8"))
    if name == "render_design_report":
        request = ReportRequest.model_validate(arguments)
        calculator = get_tool(request.tool_name)
        result = calculator.response_schema.model_validate(request.result)
        if result.metadata.tool_name != calculator.tool_name:
            raise ValueError("The result metadata must identify the requested calculator")
        html = HTMLReportRenderer(calculator.report_package).render(result)
        return HtmlReport(html=html).model_dump(mode="json")
    return get_tool(name).execute_item(arguments).model_dump(mode="json")


@server.call_tool(validate_input=False)
async def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Delegate validation and calculation to the same models as the CLI."""
    return await asyncio.to_thread(_call, name, arguments)


async def _serve() -> None:
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def serve() -> None:
    """Run the MCP server until the stdio client disconnects."""
    asyncio.run(_serve())
