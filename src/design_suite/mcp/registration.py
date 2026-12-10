"""Shared process command and configuration for local MCP clients."""

import json
import os
import sys
from pathlib import Path

from . import SERVER_NAME

CLIENTS = {
    "codex": ("Codex", "Merge the table into ~/.codex/config.toml or your project's .codex/config.toml."),
    "claude-code": ("Claude Code", "Merge the design-mcp entry into mcpServers in your project's .mcp.json."),
    "generic": ("Other client", "Add a local stdio server. Enter the command and arguments in separate fields."),
}


def local_command(action: str) -> tuple[str, list[str]]:
    """Return the local executable for a source or bundled command."""
    if not getattr(sys, "frozen", False):
        return sys.executable, ["-P", "-X", "utf8", "-m", "design_suite.mcp", action]
    executable = Path(sys.executable)
    if sys.platform == "win32":
        executable = executable.with_name("DesignMCP.exe")
    return str(executable), [action]


def server_command() -> tuple[str, list[str]]:
    """Return a stdio command that remains valid after the launcher closes."""
    if not getattr(sys, "frozen", False):
        return sys.executable, ["-P", "-m", "design_suite.mcp", "serve"]
    if sys.platform.startswith("linux"):
        image = os.environ.get("APPIMAGE")
        directory = os.environ.get("APPDIR")
        if image and directory and Path(sys.executable).is_relative_to(directory):
            return image, ["--appimage-extract-and-run", "serve"]
    return local_command("serve")


def config_text(client: str) -> str:
    """Generate registration text for the selected client."""
    command, arguments = server_command()
    if client == "codex":
        # JSON string escapes are also TOML escapes when Unicode is emitted directly.
        quoted_command = json.dumps(command, ensure_ascii=False).replace(chr(127), r"\u007f")
        return f"[mcp_servers.{SERVER_NAME}]\ncommand = {quoted_command}\nargs = {json.dumps(arguments)}"
    if client == "generic":
        return (
            f"Server name: {SERVER_NAME}\nTransport: stdio\n"
            f"Command: {command}\nArguments: {json.dumps(arguments)}"
        )
    if client == "claude-code":
        entry = {"type": "stdio", "command": command, "args": arguments}
        return json.dumps({"mcpServers": {SERVER_NAME: entry}}, indent=2)
    raise ValueError(f"Unknown MCP client {client!r}")
