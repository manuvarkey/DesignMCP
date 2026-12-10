"""Verify that a client can start the registered stdio server."""

import asyncio

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .registration import server_command


async def count_available_tools() -> int:
    """Start a temporary MCP session and return its advertised tool count."""
    command, arguments = server_command()
    parameters = StdioServerParameters(command=command, args=arguments)
    async with asyncio.timeout(15):
        async with (
            stdio_client(parameters) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            return len((await session.list_tools()).tools)
