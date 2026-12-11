"""Serve the workbench for the desktop launcher."""

from socket import socket

from uvicorn import Config, Server

from .app import app

HOST = "127.0.0.1"


class _WorkbenchServer(Server):
    async def startup(self, sockets: list[socket] | None = None) -> None:
        await super().startup(sockets=sockets)
        if self.started:
            # Tell the launcher where to open the browser after the server is listening.
            print(self.servers[0].sockets[0].getsockname()[1], flush=True)


def serve_workbench() -> int:
    """Listen on an available loopback port and report it to the launcher."""
    server = _WorkbenchServer(Config(
        app, host=HOST, port=0, workers=1, loop="asyncio", http="h11", ws="none",
        access_log=False, proxy_headers=False,
    ))
    server.run()
    return 0 if server.started else 1
