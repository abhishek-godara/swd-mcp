"""Surface: Model Context Protocol (MCP) server exposing sw-cad-ai tools."""

from sw_cad_ai.mcp_server.server import create_server, main

__all__ = [
    "create_server",
    "main",
]
