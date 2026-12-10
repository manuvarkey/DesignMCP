"""Verify that a client can start the registered stdio server."""

import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .registration import server_command


async def count_available_tools() -> int:
    """Start a temporary MCP session and return its advertised tool count."""
    command, arguments = server_command()
    env = {"PYINSTALLER_RESET_ENVIRONMENT": "1"} if getattr(sys, "frozen", False) else None
    parameters = StdioServerParameters(command=command, args=arguments, env=env)
    async with asyncio.timeout(45):
        async with (
            stdio_client(parameters) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            return len((await session.list_tools()).tools)
