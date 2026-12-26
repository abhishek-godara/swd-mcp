"""Offline tests for SWD_TOOLSET / --profile ('core', 'read-only', 'full') tool surface reduction."""

from __future__ import annotations

import asyncio
import json

from swd_mcp.mcp_server.server import _CORE_TOOLS, _READ_ONLY_TOOLS, create_server


def _list_tools(toolset: str) -> list:
    srv = create_server(toolset=toolset)
    return asyncio.run(srv.list_tools())


def test_core_profile_exposes_exact_14_tools_and_cuts_schema_tokens() -> None:
    full_tools = _list_tools("all")
    core_tools = _list_tools("core")

    full_names = {t.name for t in full_tools}
    core_names = {t.name for t in core_tools}

    assert len(full_tools) == 54
    assert core_names == _CORE_TOOLS
    assert len(core_names) == 14
    assert core_names.issubset(full_names)
    assert "execute_solidworks_action" in core_names
    assert "execute_solidworks_batch" in core_names
    assert "run_sw_python" not in core_names

    full_bytes = len(json.dumps([t.model_dump() for t in full_tools]))
    core_bytes = len(json.dumps([t.model_dump() for t in core_tools]))
    assert core_bytes < full_bytes * 0.4


def test_read_only_profile_alias_excludes_destructive_tools() -> None:
    ro_tools = _list_tools("read-only")
    ro_names = {t.name for t in ro_tools}
    assert ro_names.issubset(_READ_ONLY_TOOLS)
    assert "execute_solidworks_action" not in ro_names
    assert "run_sw_python" not in ro_names
