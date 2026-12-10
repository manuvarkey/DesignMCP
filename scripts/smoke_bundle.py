"""Check registration and calculator assets in a standalone distribution."""

import argparse
import asyncio
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import tomllib

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def verify_registration(entry: dict, directory: str) -> None:
    parameters = StdioServerParameters(command=entry["command"], args=entry["args"], cwd=directory)
    async with asyncio.timeout(60):
        async with (
            stdio_client(parameters) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            tools = {tool.name for tool in (await session.list_tools()).tools}
            assert tools == {
                "gravity_pipe", "lift_traffic", "lightning_risk", "lumen_method", "pump_head",
                "room_acoustics", "room_cooling_load", "ups_battery",
                "get_design_example", "render_design_report",
            }, tools
            for name in sorted(tools - {"get_design_example", "render_design_report"}):
                example = await session.call_tool("get_design_example", {"tool_name": name})
                assert not example.isError, example.content
                response = await session.call_tool(name, example.structuredContent)
                assert not response.isError, response.content
                assert response.structuredContent["results"] is not None, response.structuredContent
                report = await session.call_tool(
                    "render_design_report", {"tool_name": name, "result": response.structuredContent}
                )
                assert not report.isError, report.content
                assert "<!doctype html>" in report.structuredContent["html"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--appimage", action="store_true")
    args = parser.parse_args()
    executable = args.executable.resolve()
    launch = [str(executable)]
    if args.appimage:
        launch.append("--appimage-extract-and-run")
    with TemporaryDirectory(prefix="design smoke ") as directory:
        configuration = subprocess.check_output(
            [*launch, "config", "codex"], cwd=directory, encoding="utf-8", timeout=60
        )
        entry = tomllib.loads(configuration)["mcp_servers"]["design-mcp"]
        assert Path(entry["command"]).resolve() == executable, entry
        assert entry["args"] == launch[1:] + ["serve"], entry
        asyncio.run(verify_registration(entry, directory))
    print(f"Verified {executable.name}: registration, 8 calculators, bundled examples and reports.")


if __name__ == "__main__":
    main()
