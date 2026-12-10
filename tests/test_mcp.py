"""Exercise MCP discovery and calls through the advertised stdio command."""

import asyncio
import json
import subprocess
import sys
import tomllib

import pytest

pytest.importorskip("mcp")

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from design_suite.core.registry import get_tool, list_tools
from design_suite.mcp.__main__ import config_text
from design_suite.mcp.registration import local_command, server_command


@pytest.mark.parametrize("client_name", ["codex", "claude-code"])
def test_stdio_client_workflow(tmp_path, client_name):
    config = subprocess.check_output(
        [sys.executable, "-P", "-m", "design_suite.mcp", "config", client_name],
        cwd=tmp_path, encoding="utf-8",
    )
    if client_name == "codex":
        entry = tomllib.loads(config)["mcp_servers"]["design-mcp"]
    else:
        entry = json.loads(config)["mcpServers"]["design-mcp"]
        assert entry["type"] == "stdio"
    assert entry["command"] == sys.executable
    assert entry["args"] == ["-P", "-m", "design_suite.mcp", "serve"]

    async def workflow():
        parameters = StdioServerParameters(command=entry["command"], args=entry["args"], cwd=tmp_path)
        async with (
            stdio_client(parameters) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            assert (await session.initialize()).serverInfo.name == "design-mcp"
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            assert tools.keys() == {*list_tools(), "get_design_example", "render_design_report"}
            for name in list_tools():
                tool = get_tool(name)
                assert tools[name].annotations.readOnlyHint
                assert tools[name].inputSchema == tool.request_schema.model_json_schema()
                assert tools[name].outputSchema == tool.response_schema.model_json_schema(mode="serialization")

                example = await session.call_tool("get_design_example", {"tool_name": name})
                assert not example.isError
                payload = example.structuredContent
                payload["refs"]["reviewer"] = "<reviewer>"
                actual = await session.call_tool(name, payload)
                assert not actual.isError, actual.content
                result = actual.structuredContent
                assert json.loads(actual.content[0].text) == result
                expected = tool.execute_item(payload).model_dump(mode="json")
                assert result["status"] == expected["status"]
                assert result["results"] is not None

                # Timestamps identify separate executions, while the input hash and results agree.
                assert {**result, "metadata": {
                    **result["metadata"], "timestamp": expected["metadata"]["timestamp"],
                }} == expected

                if name == "lumen_method":
                    assert result["status"] == "fail"
                    report = await session.call_tool(
                        "render_design_report", {"tool_name": name, "result": result},
                    )
                    assert not report.isError
                    html = report.structuredContent["html"]
                    assert "337.83" in html
                    assert "&lt;reviewer&gt;" in html
                    assert "<reviewer>" not in html
                    mismatch = await session.call_tool(
                        "render_design_report", {"tool_name": "gravity_pipe", "result": result},
                    )
                    assert mismatch.isError

            invalid = await session.call_tool("gravity_pipe", {"inputs": {"diameter": {"value": 1, "unit": "kg"}}})
            assert not invalid.isError
            assert invalid.structuredContent["status"] == "error"
            assert any(error["path"] == ["inputs", "diameter"] for error in invalid.structuredContent["errors"])
            missing = await session.call_tool("get_design_example", {"tool_name": "missing_method"})
            assert missing.isError

    asyncio.run(workflow())
    assert list(tmp_path.iterdir()) == []


def test_client_config_preserves_windows_and_unicode_paths(monkeypatch):
    command = 'C:\\Users\\Renée 🛠\\Design "Suite"\\.venv\\Scripts\\python.exe'
    monkeypatch.setattr(sys, "executable", command)
    assert tomllib.loads(config_text("codex"))["mcp_servers"]["design-mcp"]["command"] == command
    assert json.loads(config_text("claude-code"))["mcpServers"]["design-mcp"]["command"] == command


def test_windows_launcher_registers_and_checks_with_console_binary(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "executable", str(tmp_path / "DesignMCP-Launcher.exe"))
    console = str(tmp_path / "DesignMCP.exe")
    assert local_command("check") == (console, ["check"])
    assert server_command() == (console, ["serve"])


def test_appimage_registration_uses_persistent_image_path(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    appdir = tmp_path / "extracted"
    executable = appdir / "usr" / "lib" / "DesignMCP" / "DesignMCP"
    image = tmp_path / "DesignMCP.AppImage"
    monkeypatch.setenv("APPDIR", str(appdir))
    monkeypatch.setenv("APPIMAGE", str(image))
    monkeypatch.setattr(sys, "executable", str(executable))
    assert server_command() == (str(image), ["--appimage-extract-and-run", "serve"])
    assert local_command("check") == (str(executable), ["check"])
    monkeypatch.setattr(sys, "executable", str(tmp_path / "portable" / "DesignMCP"))
    assert server_command() == (sys.executable, ["serve"])
