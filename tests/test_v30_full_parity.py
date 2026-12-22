"""Full v3.0 parity tests: MCP tools, 248-action catalog, C# /action-names parity, and perception doors."""

from __future__ import annotations

import asyncio
import json
import subprocess
import time
from pathlib import Path

import pytest
import trimesh
from PIL import Image, ImageDraw

from sw_cad_ai.bridge.dotnet_bridge import DotNetSolidWorksBridge
from sw_cad_ai.bridge.sw_catalog import (
    ALL_WORKBENCHES,
    SOLIDWORKS_ACTION_CATALOG,
    discover_solidworks_actions,
)
from sw_cad_ai.mcp_server.server import create_server


NEW_V30_MCP_TOOLS = {
    "get_geometry_catalog",
    "measure_pairwise_clearances",
    "test_dof_wiggle",
    "swap_mate_entity_live",
    "capture_motion_sweep",
    "annotate_contact_sheet",
    "annotate_som_overlay",
    "compare_visual_diff",
    "compare_side_by_side",
    "render_dfam_heatmap",
    "analyze_mesh_clearance",
}


def test_mcp_exposes_51_tools_and_v30_doors() -> None:
    mcp = create_server()
    tools = asyncio.run(mcp.list_tools())
    by_name = {t.name: t for t in tools}
    assert len(by_name) == 54
    assert NEW_V30_MCP_TOOLS.issubset(by_name)

    # Updated DPI/SoM parameters exposed on existing UIA/GUI tools
    pmp_props = by_name["get_active_pmp_state"].input_schema.get("properties", {})
    assert "hwnd" in pmp_props
    uia_props = by_name["uia_action"].input_schema.get("properties", {})
    assert {"som_id", "hwnd"}.issubset(uia_props)
    cap_props = by_name["gui_capture_window"].input_schema.get("properties", {})
    assert {"include_som", "max_elements", "filter_text"}.issubset(cap_props)


def test_catalog_248_unique_across_14_workbenches() -> None:
    names = [act.name for act in SOLIDWORKS_ACTION_CATALOG]
    assert len(names) == 248
    assert len(names) == len(set(names))
    assert len(ALL_WORKBENCHES) == 14
    assert {act.workbench for act in SOLIDWORKS_ACTION_CATALOG} == set(ALL_WORKBENCHES)
    for wb in ALL_WORKBENCHES:
        res = discover_solidworks_actions(workbench=wb, limit=5)
        assert res.matches, f"Workbench '{wb}' has no actions"


def test_offline_perception_mcp_tools(tmp_path: Path) -> None:
    mcp = create_server()

    img_a = tmp_path / "before.png"
    img_b = tmp_path / "after.png"
    im_a = Image.new("RGB", (320, 240), (50, 60, 70))
    im_a.save(img_a)
    im_b = im_a.copy()
    ImageDraw.Draw(im_b).rectangle((80, 60, 140, 120), fill=(220, 220, 220))
    im_b.save(img_b)

    # Companion .meta.json for annotate_som_overlay
    meta_path = Path(f"{img_b}.meta.json")
    meta_path.write_text(
        json.dumps(
            {
                "elements": [
                    {"som_id": 1, "name": "OK", "control_type": "Button", "client_rect": [40, 50, 90, 30]},
                ]
            }
        ),
        encoding="utf-8",
    )

    def _call(tool_name: str, args: dict) -> dict:
        result = asyncio.run(mcp.call_tool(tool_name, args))
        assert not result.is_error, f"Tool {tool_name} failed: {result.content}"
        return json.loads(result.content[0].text)

    sheet_out = tmp_path / "sheet.png"
    sheet_res = _call(
        "annotate_contact_sheet",
        {
            "panels": [{"path": str(img_a), "label": "Before"}, {"path": str(img_b), "label": "After"}],
            "output_path": str(sheet_out),
            "cols": 2,
            "title": "Sweep QA",
        },
    )
    assert sheet_res["status"] == "ok"
    assert sheet_out.is_file()

    som_out = tmp_path / "som.png"
    som_res = _call(
        "annotate_som_overlay",
        {"image_path": str(img_b), "output_path": str(som_out)},
    )
    assert som_res["status"] == "ok"
    assert som_res["annotated_count"] == 1
    assert som_out.is_file()

    diff_out = tmp_path / "diff.png"
    diff_res = _call(
        "compare_visual_diff",
        {"before_path": str(img_a), "after_path": str(img_b), "output_path": str(diff_out)},
    )
    assert diff_res["status"] == "ok"
    assert diff_res["changed_pixel_count"] > 0
    assert diff_out.is_file()

    sbs_out = tmp_path / "sbs.png"
    sbs_res = _call(
        "compare_side_by_side",
        {"left_path": str(img_a), "right_path": str(img_b), "output_path": str(sbs_out)},
    )
    assert sbs_res["status"] == "ok"
    assert sbs_out.is_file()

    # Mesh clearance + DfAM heatmap with cleanup_inputs=True
    mesh_a = tmp_path / "box_a.stl"
    mesh_b = tmp_path / "box_b.stl"
    trimesh.creation.box(extents=(20, 20, 10)).export(mesh_a)
    box_b = trimesh.creation.box(extents=(20, 20, 10))
    box_b.apply_translation((0, 0, 12.0))  # 2.0 mm gap
    box_b.export(mesh_b)

    clr_res = _call(
        "analyze_mesh_clearance",
        {"mesh_a_path": str(mesh_a), "mesh_b_path": str(mesh_b), "target_clearance_mm": 0.5},
    )
    assert clr_res["status"] == "ok"
    assert clr_res["has_collision"] is False
    assert clr_res["min_signed_distance_mm"] == pytest.approx(2.0, abs=0.15)

    hm_out = tmp_path / "heatmap.png"
    hm_res = _call(
        "render_dfam_heatmap",
        {
            "mesh_path": str(mesh_a),
            "secondary_mesh_path": str(mesh_b),
            "output_path": str(hm_out),
            "mode": "overhang",
            "cleanup_inputs": True,
        },
    )
    assert hm_res["status"] == "ok"
    assert hm_out.is_file()
    assert not mesh_a.exists()
    assert not mesh_b.exists()


def test_live_dotnet_sidecar_action_parity_commands_and_fail_closed() -> None:
    exe = Path("dotnet/SwCadAi.DotNetBridge/bin/Release/net8.0-windows/SwCadAi.DotNetBridge.exe")
    if not exe.exists():
        pytest.skip(f"Compiled .NET sidecar not found at {exe}")

    port_url = "http://127.0.0.1:18789/"
    proc = subprocess.Popen(
        [str(exe), port_url],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        bridge = DotNetSolidWorksBridge(base_url=port_url.rstrip("/"), timeout_sec=3.0)
        health: dict = {}
        for _ in range(30):
            health = bridge.health()
            if health.get("status") == "ok":
                break
            time.sleep(0.15)
        assert health.get("status") == "ok", f"Sidecar did not become healthy: {health}"

        # 100% parity between C# GET /action-names and Python SOLIDWORKS_ACTION_CATALOG
        action_info = bridge.get_dotnet_action_names()
        assert action_info.get("status") == "ok"
        assert action_info.get("geometry_truth_count") == 5
        assert action_info.get("domains_cad_count") == 104
        assert action_info.get("addins_count") == 34
        csharp_names = set(action_info.get("action_names") or [])
        assert len(csharp_names) == 143
        catalog_names = {a.name for a in SOLIDWORKS_ACTION_CATALOG}
        missing_in_catalog = sorted(csharp_names - catalog_names)
        assert not missing_in_catalog, f"C# actions missing from sw_catalog.py: {missing_in_catalog}"

        # Reflected swCommands_e count > 3000
        cmds = bridge.discover_sw_commands(query="extrude", limit=15)
        assert cmds.get("status") == "ok"
        assert cmds.get("total_reflected_commands", 0) > 3000, f"Unexpected command count: {cmds}"

        # Fail-closed checks for all new endpoints when SW is not running
        if not health.get("sldworks_running"):
            for name, res in [
                ("geometry_catalog", bridge.get_geometry_catalog()),
                ("pairwise_clearances", bridge.measure_pairwise_clearances()),
                ("dof_wiggle", bridge.test_dof_wiggle("Dummy-1")),
                ("swap_mate_entity_live", bridge.swap_mate_entity_live("Mate1", 0, "A-1", "Face1")),
                ("capture_motion_sweep", bridge.capture_motion_sweep("Angle1", 0.0, 10.0, steps=3)),
            ]:
                assert res.get("status") in {"blocked", "unavailable", "disconnected"}, f"{name} did not fail closed: {res}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
