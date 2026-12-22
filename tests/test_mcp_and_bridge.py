"""End-to-end tests for the fail-closed SolidWorks bridge and 5 MCP tools."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from sw_cad_ai.bridge import BridgeStatus, SolidWorksBridge
from sw_cad_ai.bridge.solidworks_bridge import _default_connect_com
from sw_cad_ai.mcp_server import create_server
from sw_cad_ai.solvers import PE_DISCLAIMER_BANNER


def _call_mcp_tool(server, name: str, arguments: dict) -> dict:
    result = asyncio.run(server.call_tool(name, arguments))
    assert not result.is_error, f"Tool {name} returned error: {result.content}"
    text = result.content[0].text
    return json.loads(text)


def test_solidworks_bridge_fail_closed_when_not_running_or_no_doc() -> None:
    # 1. Not running -> unavailable, never fake 0 errors
    bridge_off = SolidWorksBridge(process_checker=lambda: False)
    res_off = bridge_off.inspect_active_document()
    assert res_off.status == BridgeStatus.UNAVAILABLE
    assert res_off.sldworks_running is False
    assert res_off.connected is False
    assert res_off.whats_wrong_count is None

    # 2. Running, COM raises -> unavailable
    def broken_com():
        raise RuntimeError("COM RPC server unavailable")

    bridge_com_err = SolidWorksBridge(
        process_checker=lambda: True,
        com_connector=broken_com,
    )
    res_com_err = bridge_com_err.inspect_active_document()
    assert res_com_err.status == BridgeStatus.UNAVAILABLE
    assert res_com_err.sldworks_running is True
    assert res_com_err.connected is False
    assert res_com_err.whats_wrong_count is None

    # 3. Running & connected, but ActiveDoc is None -> blocked
    bridge_no_doc = SolidWorksBridge(
        process_checker=lambda: True,
        com_connector=lambda: SimpleNamespace(ActiveDoc=None),
    )
    res_no_doc = bridge_no_doc.inspect_active_document()
    assert res_no_doc.status == BridgeStatus.BLOCKED
    assert res_no_doc.connected is True
    assert res_no_doc.whats_wrong_count is None

    # 4. Connected & doc open, but GetWhatsWrong fails -> blocked (NEVER fake 0!)
    class BrokenExt:
        def GetWhatsWrong(self):
            raise RuntimeError("GetWhatsWrong COM failure")

    doc_broken_ww = SimpleNamespace(
        GetTitle=lambda: "Bracket.SLDPRT",
        GetPathName=lambda: r"D:\CAD\Bracket.SLDPRT",
        GetType=lambda: 1,
        LengthUnit=0,
        ConfigurationManager=SimpleNamespace(
            ActiveConfiguration=SimpleNamespace(Name="Default")
        ),
        Extension=BrokenExt(),
    )
    bridge_ww_fail = SolidWorksBridge(
        process_checker=lambda: True,
        com_connector=lambda: SimpleNamespace(ActiveDoc=doc_broken_ww),
    )
    res_ww_fail = bridge_ww_fail.inspect_active_document()
    assert res_ww_fail.status == BridgeStatus.BLOCKED
    assert res_ww_fail.whats_wrong_count is None


def test_solidworks_bridge_inspect_and_step_export_preserves_preferences(tmp_path: Path) -> None:
    pref_store = {203: 203}  # initial swStepAP preference = AP203

    class FakeExt:
        def GetWhatsWrong(self):
            return (
                [SimpleNamespace(Name="Fillet3")],
                [12],
                [True],
            )

        def SaveAs3(self, path_str, version, options, export_data, adv_options):
            Path(path_str).write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="utf-8")
            return (True, 0, 0)

    class FakeSwApp:
        def __init__(self) -> None:
            self.ActiveDoc = SimpleNamespace(
                GetTitle=lambda: "Assembly1.SLDASM",
                GetPathName=lambda: r"D:\CAD\Assembly1.SLDASM",
                GetType=lambda: 2,
                LengthUnit=0,
                ConfigurationManager=SimpleNamespace(
                    ActiveConfiguration=SimpleNamespace(Name="Machined")
                ),
                Extension=FakeExt(),
            )

        def GetUserPreferenceIntegerValue(self, key: int) -> int:
            return pref_store[key]

        def SetUserPreferenceIntegerValue(self, key: int, val: int) -> None:
            pref_store[key] = val

    bridge = SolidWorksBridge(
        process_checker=lambda: True,
        com_connector=FakeSwApp,
    )
    insp = bridge.inspect_active_document()
    assert insp.status == BridgeStatus.OK
    assert insp.title == "Assembly1.SLDASM"
    assert insp.doc_type == "ASSEMBLY"
    assert insp.configuration == "Machined"
    assert insp.units == "mm"
    assert insp.whats_wrong_count == 1
    assert insp.whats_wrong_items[0].feature_name == "Fillet3"
    assert insp.whats_wrong_items[0].error_code == 12
    assert insp.whats_wrong_items[0].is_warning is True

    out_step = tmp_path / "exported_from_sw.step"
    exp = bridge.export_active_to_step(out_step, step_ap=214)
    assert exp.status == BridgeStatus.OK
    assert Path(exp.output_path).exists()
    # Global preference must be restored after export
    assert pref_store[203] == 203


def test_mcp_server_exposes_16_tools_and_runs_end_to_end(tmp_path: Path) -> None:
    server = create_server()
    tools = asyncio.run(server.list_tools())
    tool_names = {t.name for t in tools}
    assert tool_names == {
        "clarify_design_intent",
        "check_fit_and_dfm",
        "audit_step_file",
        "generate_sample_step",
        "inspect_solidworks_active",
        "get_sw_health_and_memory",
        "list_sw_dialogs",
        "respond_sw_dialog",
        "inspect_assembly_mates",
        "discover_sw_commands",
        "run_sw_command",
        "get_active_pmp_state",
        "uia_action",
        "gui_click_grounded",
        "gui_drag_grounded",
        "gui_send_keys",
        "gui_capture_window",
        "snapshot_assembly",
        "assembly_diff",
        "run_sw_python",
        "inspect_assembly_tree",
        "inspect_component_features",
        "inspect_sketch_status",
        "capture_mate_focus",
        "capture_labeled_overview",
        "list_installed_addins",
        "audit_kinematics_and_access",
        "ingest_knowledge_folder",
        "consult_design_guide",
        "finalize_design_plan",
        "adjust_design_equations",
        "plan_assembly_blueprint",
        "inspect_assembly_context",
        "plan_assembly_change",
        "discover_solidworks_actions",
        "execute_solidworks_action",
        "execute_solidworks_batch",
        "capture_solidworks_visual",
        "consult_engineering_brain",
        "cache_engineering_knowledge",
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
        "record_session_feedback",
        "get_session_telemetry",
        "export_feedback_bundle",
    }

    # 1. clarify_design_intent
    clarify_res = _call_mcp_tool(
        server,
        "clarify_design_intent",
        {
            "intent_payload": {
                "part_name": "bearing_housing",
                "material": "6061-T6",
                "material_confirmed": False,
                "target_process": "cnc_3axis",
                "process_confirmed": False,
                "requirements": [
                    {
                        "id": "REQ-1",
                        "kind": "DEMAND",
                        "statement": "Housing SHALL hold a 608 bearing in an H7 bore.",
                        "confirmed": False,
                    }
                ],
                "parameters": {"bore_mm": 22.0},
            }
        },
    )
    assert clarify_res["ready_for_generation"] is False
    assert "REQ-1" in clarify_res["unconfirmed_demands"]
    assert "bore_mm" in clarify_res["unconfirmed_critical_parameters"]
    assert len(clarify_res["clarifying_questions"]) >= 3

    # 2. check_fit_and_dfm (includes Type III anodize trap + PE banner)
    fit_dfm_res = _call_mcp_tool(
        server,
        "check_fit_and_dfm",
        {
            "nominal_mm": 20.0,
            "hole_fit": "H7",
            "shaft_fit": "g6",
            "coating_type": "type_iii_hardcoat_anodize",
            "coating_thickness_um": 25.0,
            "coated_member": "hole",
            "material_category": "metal",
            "internal_corner_radius_mm": 4.0,
            "tool_diameter_mm": 6.0,
            "min_wall_thickness_mm": 3.0,
            "hole_diameter_mm": 6.6,
            "hole_depth_mm": 12.0,
            "fastener_nominal_mm": 6.0,
        },
    )
    assert fit_dfm_res["banner"] == PE_DISCLAIMER_BANNER
    assert fit_dfm_res["passed"] is False  # anodize breaks H7/g6 fit
    assert fit_dfm_res["outputs"]["iso286_fit"]["coating_fit_trap_detected"] is True
    assert fit_dfm_res["outputs"]["cnc_dfm"]["passed"] is True
    assert fit_dfm_res["outputs"]["standards_lookup"]["iso273_medium_clearance_mm"] == 6.6

    # 3 & 4. generate_sample_step + audit_step_file (clean vs flawed)
    clean_path = tmp_path / "clean.step"
    gen_clean = _call_mcp_tool(
        server,
        "generate_sample_step",
        {"output_path": str(clean_path), "variant": "clean"},
    )
    assert gen_clean["variant"] == "clean"
    assert gen_clean["size_bytes"] > 0

    audit_clean = _call_mcp_tool(
        server,
        "audit_step_file",
        {"step_path": str(clean_path)},
    )
    assert audit_clean["passed"] is True
    assert audit_clean["red_count"] == 0

    flawed_path = tmp_path / "flawed.step"
    _call_mcp_tool(
        server,
        "generate_sample_step",
        {"output_path": str(flawed_path), "variant": "flawed"},
    )
    audit_flawed = _call_mcp_tool(
        server,
        "audit_step_file",
        {"step_path": str(flawed_path)},
    )
    assert audit_flawed["passed"] is False
    assert audit_flawed["red_count"] >= 4

    # 5. inspect_solidworks_active (fail-closed in test environment where SW isn't open)
    sw_res = _call_mcp_tool(server, "inspect_solidworks_active", {})
    assert sw_res["status"] in {"ok", "unavailable", "blocked"}
    if sw_res["status"] != "ok":
        assert sw_res["whats_wrong_count"] is None


def test_default_connect_com_rot_fallback_and_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    import pythoncom
    import pywintypes
    import win32com.client

    dispatch_calls: list[str] = []
    get_active_calls: list[str] = []

    monkeypatch.setattr(pythoncom, "CoInitialize", lambda: None)

    # 1. Process NOT running -> refuses GetActiveObject / Dispatch completely
    def unexpected_call(prog_id: str):
        raise AssertionError(f"Should not call COM when SLDWORKS.exe is not running: {prog_id}")

    monkeypatch.setattr(win32com.client, "GetActiveObject", unexpected_call)
    monkeypatch.setattr(win32com.client, "Dispatch", unexpected_call)
    with pytest.raises(RuntimeError, match="not running"):
        _default_connect_com(process_checker=lambda: False)

    # 2. Running + GetActiveObject raises COM ROT error (-2147221021) -> strictly refuses Dispatch
    def rot_miss(prog_id: str):
        get_active_calls.append(prog_id)
        raise pywintypes.com_error(-2147221021, "Operation unavailable", None, None)

    monkeypatch.setattr(win32com.client, "GetActiveObject", rot_miss)
    monkeypatch.setattr(win32com.client, "Dispatch", unexpected_call)

    bridge = SolidWorksBridge(process_checker=lambda: True)
    insp_unavail = bridge.inspect_active_document()
    assert insp_unavail.status == BridgeStatus.UNAVAILABLE
    assert insp_unavail.connected is False
    assert "refusing Dispatch" in insp_unavail.message
    assert get_active_calls == ["SldWorks.Application"]
    assert dispatch_calls == []

    # 3. GetActiveObject remains strictly fail-closed on missing ActiveDoc or GetWhatsWrong failure
    monkeypatch.setattr(
        win32com.client,
        "GetActiveObject",
        lambda _prog_id: SimpleNamespace(ActiveDoc=None),
    )
    blocked_no_doc = bridge.inspect_active_document()
    assert blocked_no_doc.status == BridgeStatus.BLOCKED
    assert blocked_no_doc.connected is True
    assert blocked_no_doc.whats_wrong_count is None

    class BrokenExt:
        def GetWhatsWrong(self):
            raise RuntimeError("GetWhatsWrong failed")

    monkeypatch.setattr(
        win32com.client,
        "GetActiveObject",
        lambda _prog_id: SimpleNamespace(
            ActiveDoc=SimpleNamespace(
                GetTitle=lambda: "Bad.SLDPRT",
                GetPathName=lambda: "",
                GetType=lambda: 1,
                LengthUnit=0,
                ConfigurationManager=SimpleNamespace(
                    ActiveConfiguration=SimpleNamespace(Name="Default")
                ),
                Extension=BrokenExt(),
            )
        ),
    )
    blocked_ww = bridge.inspect_active_document()
    assert blocked_ww.status == BridgeStatus.BLOCKED
    assert blocked_ww.whats_wrong_count is None

    # 4. Non-ROT COM error must NOT fall back to Dispatch
    dispatch_calls_non_rot: list[str] = []

    def access_denied(_prog_id: str):
        raise pywintypes.com_error(-2147024891, "Access is denied", None, None)

    monkeypatch.setattr(win32com.client, "GetActiveObject", access_denied)
    monkeypatch.setattr(
        win32com.client,
        "Dispatch",
        lambda prog_id: dispatch_calls_non_rot.append(prog_id),
    )
    unavail = bridge.inspect_active_document()
    assert unavail.status == BridgeStatus.UNAVAILABLE
    assert unavail.connected is False
    assert unavail.whats_wrong_count is None
    assert dispatch_calls_non_rot == []


def test_call_or_attr_does_not_invoke_pywin32_com_dispatch_objects() -> None:
    from sw_cad_ai.bridge.solidworks_bridge import _call_or_attr

    class FakeCDispatch:
        def __init__(self, **attrs) -> None:
            self.__dict__["_oleobj_"] = object()
            for k, v in attrs.items():
                setattr(self, k, v)

        def __call__(self, *args, **kwargs):
            raise RuntimeError("(-2147352573, 'Member not found.', None, None)")

    fake_ext = FakeCDispatch(GetWhatsWrong=lambda: ([], [], []))
    fake_cfg = FakeCDispatch(Name="Default")
    fake_cfg_mgr = FakeCDispatch(ActiveConfiguration=fake_cfg)
    fake_doc = FakeCDispatch(
        GetTitle=lambda: "Part1",
        GetPathName=lambda: "",
        GetType=lambda: 1,
        LengthUnit=0,
        ConfigurationManager=fake_cfg_mgr,
        Extension=fake_ext,
    )
    fake_app = FakeCDispatch(ActiveDoc=fake_doc)

    assert _call_or_attr(fake_app, "ActiveDoc") is fake_doc
    assert _call_or_attr(fake_doc, "Extension") is fake_ext
    assert _call_or_attr(fake_doc, "GetTitle") == "Part1"

    # Drop _oleobj_ on fake_ext only so _read_whats_wrong uses the non-VARIANT mock branch
    fake_doc.Extension = SimpleNamespace(GetWhatsWrong=lambda: ([], [], []))
    bridge = SolidWorksBridge(
        process_checker=lambda: True,
        com_connector=lambda: fake_app,
    )
    insp = bridge.inspect_active_document()
    assert insp.status == BridgeStatus.OK
    assert insp.title == "Part1"
    assert insp.doc_type == "PART"
    assert insp.whats_wrong_count == 0
