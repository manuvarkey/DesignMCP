"""Launch the stdio server or print its client configuration."""

import argparse
import json
import sys

from . import SERVER_NAME

SERVER_ARGS = ["-P", "-m", "design_suite.mcp", "serve"]


def config_text(client: str) -> str:
    """Generate a registration using the current environment's interpreter."""
    if client == "codex":
        # JSON string escapes are also TOML escapes when Unicode is emitted directly.
        command = json.dumps(sys.executable, ensure_ascii=False).replace(chr(127), r"\u007f")
        return f"[mcp_servers.{SERVER_NAME}]\ncommand = {command}\nargs = {json.dumps(SERVER_ARGS)}"
    entry = {"type": "stdio", "command": sys.executable, "args": SERVER_ARGS}
    return json.dumps({"mcpServers": {SERVER_NAME: entry}}, indent=2)


def main(argv: list[str] | None = None) -> int:
    """Run design-mcp with the selected subcommand."""
    parser = argparse.ArgumentParser(prog=SERVER_NAME, description=__doc__)
    commands = parser.add_subparsers(dest="action")
    commands.add_parser("serve", help="start the MCP server over stdio")
    config = commands.add_parser("config", help="print copyable client configuration")
    config.add_argument("client", choices=["codex", "claude-code"])
    options = parser.parse_args(argv)
    if options.action == "config":
        print(config_text(options.client))
        return 0

    try:
        from .server import serve
    except ModuleNotFoundError as exc:
        if exc.name != "mcp":
            raise
        parser.exit(2, "MCP dependencies are missing. Install with: python -m pip install -e '.[mcp]'\n")

    serve()
    return 0


if __name__ == "__main__":
    sys.exit(main())
