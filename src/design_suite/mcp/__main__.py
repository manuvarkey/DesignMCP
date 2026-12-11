"""Launch the desktop app or workbench, serve MCP, or print configuration."""

import argparse
import asyncio
import sys

from . import SERVER_NAME
from .registration import CLIENTS, config_text


def main(argv: list[str] | None = None) -> int:
    """Run design-mcp with the selected subcommand."""
    parser = argparse.ArgumentParser(prog=SERVER_NAME, description=__doc__)
    commands = parser.add_subparsers(dest="action")
    commands.add_parser("serve", help="start the MCP server over stdio")
    commands.add_parser("gui", help="open the desktop launcher")
    commands.add_parser("workbench", help="start the local workbench for the launcher")
    commands.add_parser("check", help="test a temporary stdio connection")
    config = commands.add_parser("config", help="print copyable client configuration")
    config.add_argument("client", choices=CLIENTS)
    options = parser.parse_args(argv)
    if options.action in ("config", "check") and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if options.action == "config":
        print(config_text(options.client))
        return 0
    if options.action == "gui":
        try:
            from .gui import open_launcher
        except ModuleNotFoundError as exc:
            if exc.name not in ("PySide6", "mcp"):
                raise
            parser.exit(2, "Install the launcher with: python -m pip install -e '.[gui]'\n")
        return open_launcher()
    if options.action == "workbench":
        try:
            from design_suite.ui.desktop import serve_workbench
        except ModuleNotFoundError as exc:
            if exc.name not in ("fastapi", "uvicorn"):
                raise
            parser.exit(2, "Install the workbench with: python -m pip install -e '.[gui]'\n")
        return serve_workbench()

    try:
        if options.action == "check":
            from .probe import count_available_tools
        else:
            from .server import serve
    except ModuleNotFoundError as exc:
        if exc.name != "mcp":
            raise
        parser.exit(2, "MCP dependencies are missing. Install with: python -m pip install -e '.[mcp]'\n")

    if options.action == "check":
        try:
            count = asyncio.run(count_available_tools())
        except ExceptionGroup as exc:
            parser.exit(1, f"Could not connect to the MCP server. {exc.exceptions[0]}\n")
        except TimeoutError:
            parser.exit(1, "The MCP server did not respond within the test timeout.\n")
        except Exception as exc:
            parser.exit(1, f"Could not connect to the MCP server. {exc}\n")
        print(f"Connected · {count} MCP tools")
    else:
        serve()
    return 0


if __name__ == "__main__":
    sys.exit(main())
