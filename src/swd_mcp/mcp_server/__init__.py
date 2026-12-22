"""Surface: Model Context Protocol (MCP) server exposing swd-mcp tools."""

from swd_mcp.mcp_server.server import create_server, main

__all__ = [
    "create_server",
    "main",
]
